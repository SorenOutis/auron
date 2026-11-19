"""`python -m app.eval.cli` — run the golden set and store the report.

Usage, from `backend/`:

    uv run python -m app.eval.cli --label baseline
    uv run python -m app.eval.cli --label after-writer-fix --no-judge
    uv run python -m app.eval.cli --task evidence-gap --dry-run

It runs against whatever provider the account has configured, which means it needs a real
endpoint and a real search key: this is the one part of Auron's test surface that spends
money, and it is a deliberate, manual act rather than something CI does on every push.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from sqlalchemy import select

from app.core.settings import get_settings
from app.db.models import User
from app.db.session import dispose_engine, get_sessionmaker
from app.eval.runner import run_suite
from app.eval.scoring import render_markdown
from app.eval.tasks import load_tasks
from app.services.evals import store_report


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.eval.cli", description=__doc__)
    parser.add_argument("--label", default="manual", help="name this run for later comparison")
    parser.add_argument(
        "--email", default="admin@auron.local", help="whose provider configuration to use"
    )
    parser.add_argument(
        "--task", action="append", help="run only these task ids (repeatable)", default=None
    )
    parser.add_argument(
        "--no-judge",
        action="store_true",
        help="skip the judged rubric items; cheap, but the score is not comparable",
    )
    parser.add_argument("--store", dest="store", action="store_true", default=True)
    parser.add_argument("--no-store", dest="store", action="store_false")
    parser.add_argument("--json", dest="json_path", help="also write the report as JSON here")
    parser.add_argument("--md", dest="md_path", help="write a markdown report here")
    parser.add_argument(
        "--dry-run", action="store_true", help="print the plan and exit without running"
    )
    return parser


async def _user(maker, email: str) -> User:
    async with maker() as session:
        user = (
            await session.execute(select(User).where(User.email == email.strip().lower()))
        ).scalar_one_or_none()
        if user is None:
            raise SystemExit(f"no account with email {email!r}")
        return user


async def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    maker = get_sessionmaker()

    tasks = load_tasks()
    if args.task:
        wanted = set(args.task)
        tasks = [task for task in tasks if task.id in wanted]
        if not tasks:
            raise SystemExit(f"no golden task matches {sorted(wanted)}")

    mechanical = sum(len(task.mechanical_items) for task in tasks)
    judged = sum(len(task.judged_items) for task in tasks)
    print(
        f"golden set: {len(tasks)} task(s), {mechanical} mechanical items, "
        f"{judged} judged items"
    )
    for task in tasks:
        print(f"  - {task.id}: {task.title}")

    if args.dry_run:
        print("dry run: nothing executed, nothing stored")
        await dispose_engine()
        return 0

    user = await _user(maker, args.email)

    def progress(result) -> None:
        mark = "ok" if result.passed_expectations else "!!"
        print(
            f"[{mark}] {result.task_id:<24} {result.status:<24} "
            f"score={result.score:5.1f} tokens={result.tokens_in}/{result.tokens_out} "
            f"findings={result.findings['high']}h/{result.findings['medium']}m"
            + (" FALLBACK" if result.fallback_used else "")
        )
        for item in result.failed_items:
            print(f"       failed {item.id} ({item.kind}): {item.detail[:120]}")

    report = await run_suite(
        label=args.label,
        maker=maker,
        user=user,
        settings=settings,
        tasks=tasks,
        use_judge=not args.no_judge,
        on_task=progress,
    )

    # Attribution comes from the run records, not from what the account is configured
    # with: a gateway is free to route `auto/*` somewhere else, and the report should say
    # which model actually answered.
    models = sorted({result.model_name for result in report.results if result.model_name})
    report.model_name = ", ".join(models) if models else None
    provider_types = sorted(
        {result.provider_type for result in report.results if result.provider_type}
    )
    report.provider_type = ", ".join(provider_types) if provider_types else None

    aggregate = report.aggregate()
    print(
        f"\nmean score {aggregate.get('mean_score')} | "
        f"tasks meeting expectations {aggregate.get('tasks_meeting_expectations')}"
        f"/{aggregate.get('tasks')} | "
        f"mechanical pass {aggregate.get('mechanical_pass_rate')}% | "
        f"tokens {aggregate.get('total_tokens_in')}/{aggregate.get('total_tokens_out')}"
    )

    # Written through the loop's thread pool so a slow disk cannot stall the event loop
    # the provider calls were scheduled on (`ruff` ASYNC230).
    if args.md_path:
        await asyncio.to_thread(_write_text, args.md_path, render_markdown(report))
        print(f"markdown written to {args.md_path}")
    if args.json_path:
        await asyncio.to_thread(
            _write_text, args.json_path, json.dumps(report.as_dict(), indent=2)
        )
        print(f"json written to {args.json_path}")

    if args.store:
        async with maker() as session:
            row = await store_report(session, user.id, report)
            print(f"stored as report {row.id}")

    await dispose_engine()
    return 0 if aggregate.get("tasks_meeting_expectations") == aggregate.get("tasks") else 1


def _write_text(path: str, body: str) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(body)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
