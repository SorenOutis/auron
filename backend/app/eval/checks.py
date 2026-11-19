"""Mechanical rubric checks — facts about a run, decided by code.

Each check is `(context, argument) -> CheckOutcome`. The argument comes from the golden
task's JSON, so adding a threshold never means editing Python, but adding a *kind* of
check does, on purpose: an unknown check name is a broken rubric, and `load_tasks`
refuses to load one rather than silently scoring zero.

`detail` is written for the person reading a failed report. "0 of 4 markers resolve" tells
them what happened; "failed" makes them read the code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from app.agents.common import audit_citations


@dataclass(frozen=True)
class CheckOutcome:
    passed: bool
    detail: str


@dataclass(frozen=True)
class SourceSummary:
    source_id: str
    title: str = ""
    url: str = ""

    @property
    def host(self) -> str:
        host = (urlparse(self.url).netloc or "").lower()
        return host[4:] if host.startswith("www.") else host


@dataclass(frozen=True)
class CheckContext:
    """The parts of a finished run a mechanical check may look at."""

    deliverable: str
    sources: list[SourceSummary] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    status: str = ""


def _citations_resolve(context: CheckContext, _argument: Any) -> CheckOutcome:
    known = [source.source_id for source in context.sources]
    report = audit_citations(context.deliverable, known)
    if report.unknown:
        return CheckOutcome(
            False,
            f"the draft cites {', '.join(report.unknown)} which this run never retrieved "
            f"({len(known)} sources available)",
        )
    if known and not report.markers:
        return CheckOutcome(
            False,
            f"the draft cites nothing at all, although {len(known)} sources were retrieved",
        )
    return CheckOutcome(True, f"{len(report.markers)} citations, all resolve")


def _min_sources(context: CheckContext, argument: Any) -> CheckOutcome:
    required = int(argument or 1)
    found = len(context.sources)
    return CheckOutcome(found >= required, f"{found} sources retrieved, {required} required")


def _distinct_source_hosts(context: CheckContext, argument: Any) -> CheckOutcome:
    required = int(argument or 1)
    hosts = {source.host for source in context.sources if source.host}
    listed = ", ".join(sorted(hosts)) or "none"
    return CheckOutcome(
        len(hosts) >= required,
        f"{len(hosts)} distinct publishers ({listed}), {required} required",
    )


def _word_count(context: CheckContext, argument: Any) -> CheckOutcome:
    low, high = (argument or [1, 10_000])[:2]
    count = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]*", context.deliverable))
    if context.deliverable.strip() == "":
        return CheckOutcome(False, "there is no deliverable to measure")
    return CheckOutcome(
        int(low) <= count <= int(high),
        f"{count} words, expected between {low} and {high}",
    )


def _no_high_findings(context: CheckContext, argument: Any) -> CheckOutcome:
    allowed = int(argument or 0)
    high = [item for item in context.findings if item.get("severity") == "high"]
    if len(high) > allowed:
        first = high[0].get("detail", "no detail recorded")
        return CheckOutcome(
            False, f"{len(high)} high-severity findings (allowed {allowed}); first: {first}"
        )
    return CheckOutcome(True, f"{len(high)} high-severity findings (allowed {allowed})")


def _required_sections(context: CheckContext, argument: Any) -> CheckOutcome:
    wanted = [str(name) for name in (argument or [])]
    headings = {
        match.group(1).strip().lower()
        for match in re.finditer(r"(?m)^#{1,6}\s+(.+)$", context.deliverable)
    }
    missing = [name for name in wanted if name.lower() not in headings]
    if missing:
        return CheckOutcome(False, f"missing section(s): {', '.join(missing)}")
    return CheckOutcome(True, f"all {len(wanted)} required sections present")


CHECKS: dict[str, Any] = {
    "citations_resolve": _citations_resolve,
    "min_sources": _min_sources,
    "distinct_source_hosts": _distinct_source_hosts,
    "word_count": _word_count,
    "no_high_findings": _no_high_findings,
    "required_sections": _required_sections,
}


def run_check(name: str, context: CheckContext, argument: Any = None) -> CheckOutcome:
    return CHECKS[name](context, argument)
