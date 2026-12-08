"""The judge: one rubric item, one model call.

Three constraints keep this from becoming the thing the eval suite is supposed to catch.

1. **The judge only scores; it does not write.** It returns `RubricVerdict`, a bounded
   integer and a sentence. It cannot add items, change weights, or explain a failure as a
   pass.
2. **It never sees the rubric as a whole.** One item per call, so a good draft cannot
   raise the average by association, and a bad one cannot sink every item at once.
3. **A judge error is a zero, not a retry loop.** If the model returns nonsense the item
   scores zero with the reason attached; a suite that hangs on a flaky verdict is a suite
   nobody runs.

The judge is the same model that produced the draft. That is a real limitation, so it is
written into every report rather than hidden: this measures whether the output satisfies a
stated criterion, not whether the criterion is right.
"""

from __future__ import annotations

from app.agents.common import AgentError, complete_structured
from app.eval.scoring import RubricVerdict
from app.eval.tasks import GoldenTask, RubricItem
from app.providers.base import ModelProvider, ProviderError
from app.providers.resolver import ProviderResolver

SYSTEM = (
    "You are grading one rubric item for a research deliverable. "
    "Score 0, 1, or 2. Be strict: 2 means the criterion is fully met, 1 means it is "
    "partly met or met with a real weakness, 0 means it is not met. "
    "Judge only the criterion you are given. Do not reward length, formatting, or "
    "confidence. If the deliverable does not address the criterion at all, score 0."
)

#: The judgement has to fit in a few hundred tokens: a judge that writes an essay costs
#: more than the run it is grading and drifts into rewriting the draft.
JUDGE_MAX_TOKENS = 400
DELIVERABLE_LIMIT = 6000


class ModelJudge:
    def __init__(self, provider: ModelProvider) -> None:
        self.provider = provider
        self.calls = 0

    async def aclose(self) -> None:
        """Release the provider client owned by this judge."""
        await self.provider.aclose()

    async def verdict(
        self,
        task: GoldenTask,
        item: RubricItem,
        deliverable: str,
        source_titles: list[str] | None = None,
    ) -> RubricVerdict:
        self.calls += 1
        body = deliverable.strip() or "(the run produced no deliverable)"
        sources = "\n".join(f"- {title}" for title in (source_titles or [])) or "- (none)"
        prompt = (
            f"Task given to the writer:\n{task.objective}\n\n"
            f"Rubric item ({item.id}):\n{item.description}\n\n"
            f"Sources the run retrieved:\n{sources}\n\n"
            f"Deliverable:\n{body[:DELIVERABLE_LIMIT]}\n\n"
            "Return a score from 0 to 2 and one sentence of reason."
        )
        try:
            # The same structured-completion path the agents use, with no fallback and no
            # retries: a judge verdict is not worth a second vendor's tokens, and a
            # verdict that arrived via a different model would be unlabelled.
            result = await complete_structured(
                ProviderResolver(primary=self.provider, max_retries=0),
                [
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": prompt},
                ],
                RubricVerdict,
                max_tokens=JUDGE_MAX_TOKENS,
            )
        except (ProviderError, AgentError) as exc:
            return RubricVerdict(score=0, reason=f"judge call failed: {_describe(exc)}")

        parsed = result.output
        if isinstance(parsed, RubricVerdict):
            return parsed
        # `complete_structured` validates against the schema, so this is a contract break
        # rather than a model mistake; say so instead of scoring silently.
        return RubricVerdict(score=0, reason="judge returned no usable verdict")


def _describe(exc: Exception) -> str:
    detail = getattr(exc, "detail", None) or getattr(exc, "message", None) or str(exc)
    return str(detail)[:200]


__all__ = ["JUDGE_MAX_TOKENS", "ModelJudge"]
