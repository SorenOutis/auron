"""Shared stack for the workflow integration tests (plan 14.4).

A run executes in a background task on its own connection, so these tests **commit**
rather than sitting in a rolled-back transaction: the task cannot see rows that were
never committed. Cleanup deletes the account, and every table cascades from `users`.

This lives here rather than in `test_workflows_api.py` because the event, export, and
history tests need the identical stack; a second copy would drift.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.deps import get_current_user
from app.core.security import hash_password
from app.core.settings import Settings, get_settings
from app.db.models import ProviderConfig, User
from app.db.session import dispose_engine
from app.main import create_app
from app.providers.base import ModelResponse
from app.providers.fake import FakeProvider
from app.search.fake import FakeSearchProvider
from app.workflows import runtime
from app.workflows.states import TERMINAL_STATUSES

TERMINAL = {status.value for status in TERMINAL_STATUSES}

PLAN_JSON = json.dumps(
    {
        "objective_restated": "Explain nitrate levels in Riverdale's water supply.",
        "include_analysis": True,
        "include_fact_check": True,
        "include_review": True,
        "output_format": "markdown",
        "max_revision_rounds": 2,
        "notes": "Accuracy carries consequences here.",
    }
)
RESEARCH_JSON = json.dumps(
    {
        "summary": "Sources agree nitrate averages 4.1 mg/L, below the limit.",
        "findings": [
            {
                "claim": "Average nitrate was 4.1 mg/L in 2025.",
                "source_ids": ["S1"],
                "confidence": "high",
            },
            {
                "claim": "Buffer strips cut runoff by roughly a third.",
                "source_ids": ["S2"],
                "confidence": "medium",
            },
        ],
        "warnings": [],
        "status": "completed",
    }
)
WRITER_JSON = json.dumps(
    {
        "title": "Nitrate in Riverdale's water",
        "markdown": "# Nitrate in Riverdale's water\n\nAverage nitrate was 4.1 mg/L [S1]. "
        "Buffer strips reduce runoff [S2].\n",
        "warnings": [],
        "status": "completed",
    }
)

ANALYSIS_JSON = json.dumps(
    {
        "summary": "The sources agree on the level and on the main driver.",
        "themes": [
            {
                "title": "Nitrate is below the limit but not by much",
                "detail": "The measured average sits under the regulatory ceiling.",
                "source_ids": ["S1"],
            },
            {
                "title": "Runoff is the driver",
                "detail": "Buffer strips measurably reduce what reaches the river.",
                "source_ids": ["S2"],
            },
        ],
        "contradictions": [],
        "gaps": [
            {
                "description": "No source covers treatment costs",
                "why_it_matters": "A reader cannot judge what remediation would cost",
            }
        ],
        "warnings": [],
        "status": "completed",
    }
)
#: A second draft, used when a test lets the reviewer ask for a revision.
REVISED_WRITER_JSON = json.dumps(
    {
        "title": "Nitrate in Riverdale's water",
        "markdown": "# Nitrate in Riverdale's water\n\nAverage nitrate was 4.1 mg/L [S1], "
        "below the regulatory limit. Buffer strips reduce runoff by roughly a third [S2]. "
        "The available sources do not cover treatment costs.\n",
        "warnings": [],
        "status": "completed",
    }
)
FACT_CHECK_JSON = json.dumps(
    {
        "summary": "Both cited claims are supported by the sources they cite.",
        "claims": [
            {
                "claim": "Average nitrate was 4.1 mg/L",
                "verdict": "supported",
                "source_ids": ["S1"],
                "rationale": "The water report states the average.",
            },
            {
                "claim": "Buffer strips reduce runoff",
                "verdict": "supported",
                "source_ids": ["S2"],
                "rationale": "The groundwater study measured the reduction.",
            },
        ],
        "warnings": [],
    }
)
REVIEW_APPROVE_JSON = json.dumps(
    {
        "verdict": "approve",
        "summary": "The objective is met and the claims carry citations.",
        "revision_notes": [],
        "warnings": [],
        "status": "completed",
    }
)
REVISE_JSON = json.dumps(
    {
        "verdict": "revise",
        "summary": "The draft omits what the evidence does not cover.",
        "revision_notes": ["State explicitly that treatment costs are not covered."],
        "warnings": [],
        "status": "completed",
    }
)
REJECT_JSON = json.dumps(
    {
        "verdict": "reject",
        "summary": "The sources do not address the objective at all.",
        "revision_notes": [],
        "warnings": [],
        "status": "completed",
    }
)


class ScriptedProvider(FakeProvider):
    """Replies chosen by the schema the agent asked for, not by call order.

    A FIFO queue stops describing a run the moment the graph revisits a node: a revision
    consumes the writer's reply a second time and every later reply shifts by one. Keying
    on the requested schema makes the fixture say *what each agent says* instead of *when
    it says it*, which is what these tests are actually about.
    """

    def __init__(
        self,
        *,
        script: dict[str, str | list[str]] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        source = script if script is not None else DEFAULT_SCRIPT
        self.script: dict[str, list[str]] = {
            name: (list(value) if isinstance(value, list) else [value])
            for name, value in source.items()
        }
        self.used: dict[str, int] = {}

    def reply_for(self, schema_name: str | None) -> str | None:
        replies = self.script.get(schema_name or "")
        if not replies:
            return None
        index = min(self.used.get(schema_name or "", 0), len(replies) - 1)
        self.used[schema_name or ""] = index + 1
        return replies[index]

    async def complete(self, messages, *, schema=None, **kwargs) -> ModelResponse:
        reply = self.reply_for(schema.__name__ if schema else None)
        if reply is not None:
            # Feed the base class exactly one reply so its own accounting still applies.
            self.responses = [reply]
        return await super().complete(messages, schema=schema, **kwargs)


DEFAULT_SCRIPT: dict[str, str | list[str]] = {
    "Plan": PLAN_JSON,
    "ResearchOutput": RESEARCH_JSON,
    "AnalysisOutput": ANALYSIS_JSON,
    "WriterOutput": WRITER_JSON,
    "FactCheckOutput": FACT_CHECK_JSON,
    "ReviewOutput": REVIEW_APPROVE_JSON,
}


class GatedProvider(ScriptedProvider):
    """A fake provider that blocks until the test releases it.

    Needed to observe a stream *while a run is genuinely in progress*: without a gate the
    three-node run finishes before the client subscribes, so every "live" assertion would
    really be testing the replay path.
    """

    def __init__(self, *args, gate: asyncio.Event | None = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.gate = gate or asyncio.Event()
        self.entered = asyncio.Event()

    async def complete(self, *args, **kwargs) -> ModelResponse:
        self.entered.set()
        await self.gate.wait()
        return await super().complete(*args, **kwargs)


@dataclass
class Stack:
    settings: Settings
    app: FastAPI
    maker: async_sessionmaker[AsyncSession]
    user: User
    primary: ProviderConfig
    fallback: ProviderConfig | None
    engine: object
    #: Providers constructed by the injected factory, newest last. Tests that need to
    #: inspect or release a gate read this rather than reaching into the engine.
    providers: list[object] = field(default_factory=list)

    def client(self, user: User | None = None) -> AsyncClient:
        self.app.dependency_overrides[get_current_user] = lambda: user or self.user
        return AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test")


@asynccontextmanager
async def stack_lifecycle(
    provider_factory=None,
) -> AsyncIterator[Stack]:
    """Build an app, an account, two providers, and fake factories; clean up after."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async with maker() as session:
        user = User(
            id=uuid.uuid4(),
            name="Workflow Owner",
            email=f"wf-{uuid.uuid4().hex[:8]}@auron.local",
            password_hash=hash_password("unused"),
            role="admin",
            status="active",
            email_verified_at=datetime.now(UTC),
        )
        primary = ProviderConfig(
            user_id=user.id,
            provider_type="openai",
            display_name="Primary",
            base_url="https://primary.invalid/v1",
            model_name="primary-model",
            is_enabled=True,
            is_default=True,
        )
        fallback = ProviderConfig(
            user_id=user.id,
            provider_type="ollama",
            display_name="Backup",
            base_url="http://backup.invalid:11434",
            model_name="backup-model",
            is_enabled=True,
            # Only eligible because a probe verified structured output (plan 6.3).
            last_test_ok=True,
            last_test_capabilities_json={"structured_output": True},
        )
        # Flush the account first: the providers carry a plain `user_id` rather than a
        # relationship, so SQLAlchemy has no dependency edge to order the inserts by.
        session.add(user)
        await session.flush()
        session.add_all([primary, fallback])
        await session.commit()
        await session.refresh(user)
        await session.refresh(primary)
        await session.refresh(fallback)

    built: list[object] = []

    def default_factory(config: ProviderConfig, _settings: Settings) -> ScriptedProvider:
        provider = ScriptedProvider(
            config_id=config.id,
            provider_type="openai" if config.provider_type == "openai" else "ollama",
            model_name=config.model_name,
        )
        built.append(provider)
        return provider

    chosen = provider_factory or default_factory
    runtime.set_factories(
        provider=lambda config, settings_: chosen(config, settings_),
        search=lambda _s: FakeSearchProvider(),
    )

    app = create_app(settings, seed=False)
    app.dependency_overrides[get_settings] = lambda: settings

    try:
        yield Stack(
            settings=settings,
            app=app,
            maker=maker,
            user=user,
            primary=primary,
            fallback=fallback,
            engine=engine,
            providers=built,
        )
    finally:
        async with maker() as session:
            await session.execute(delete(User).where(User.id == user.id))
            await session.commit()
        runtime.reset_factories()
        # `app.db.session` caches its engine in an lru_cache, and the engine is bound to
        # the event loop that created it. Without this, the next test's background task
        # reuses connections from this test's (now closed) loop and asyncpg raises
        # "Event loop is closed" during teardown.
        await dispose_engine()
        await engine.dispose()


async def create_workflow(client: AsyncClient, **overrides) -> dict:
    payload = {
        "title": "Explain Riverdale nitrate",
        "objective": "Explain nitrate levels in Riverdale's water supply and what drives them.",
        "instructions": None,
        **overrides,
    }
    response = await client.post("/api/workflows", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


async def start_run(client: AsyncClient, workflow_id: str, key: str | None = None, **body):
    return await client.post(
        f"/api/workflows/{workflow_id}/run",
        headers={"Idempotency-Key": key or str(uuid.uuid4())},
        json=body or None,
    )


async def wait_for_terminal(
    client: AsyncClient, run_id: str, budget_s: float = 20.0
) -> dict:
    deadline = time.monotonic() + budget_s
    last: dict = {}
    while time.monotonic() < deadline:
        response = await client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in TERMINAL:
            return last
        await asyncio.sleep(0.02)
    raise AssertionError(
        f"run did not terminate in {budget_s}s; last state: {last.get('status')}"
    )


__all__ = [
    "ANALYSIS_JSON",
    "DEFAULT_SCRIPT",
    "FACT_CHECK_JSON",
    "GatedProvider",
    "PLAN_JSON",
    "REJECT_JSON",
    "REVISE_JSON",
    "REVIEW_APPROVE_JSON",
    "REVISED_WRITER_JSON",
    "RESEARCH_JSON",
    "ScriptedProvider",
    "Stack",
    "TERMINAL",
    "WRITER_JSON",
    "create_workflow",
    "stack_lifecycle",
    "start_run",
    "wait_for_terminal",
]
