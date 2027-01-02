"""Defense Practice Room & Research Integrity Assistant services (Phase 8).

All feedback is framed as study/practice guidance and transparent attribution checks —
never as a definitive plagiarism detector, AI-text detector, or predicted panel grade.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError, ValidationError
from app.db.models import AcademicWork, DefenseSession, ProjectSource
from app.schemas.academic_tools import (
    DefenseAnswerRequest,
    DefenseSessionCreate,
    IntegrityFindingOut,
    IntegrityReportOut,
)
from app.search.academic import normalize_doi
from app.services.citations import format_apa7
from app.services.documents import get_document
from app.services.projects import get_project


async def run_integrity_check(
    session: AsyncSession,
    user_id: uuid.UUID,
    project_id: uuid.UUID,
    document_id: uuid.UUID | None = None,
) -> IntegrityReportOut:
    await get_project(session, user_id, project_id)
    doc_text = ""
    if document_id is not None:
        doc = await get_document(session, user_id, document_id)
        doc_text = (doc.current_content or "").lower()

    rows = await session.execute(
        select(AcademicWork)
        .join(ProjectSource, ProjectSource.work_id == AcademicWork.id)
        .where(ProjectSource.project_id == project_id)
    )
    works = list(rows.scalars().all())
    findings: list[IntegrityFindingOut] = []

    if not works:
        findings.append(
            IntegrityFindingOut(
                severity="low",
                category="sources",
                message="No scholarly sources are attached to this project yet.",
                remediation="Use Research Discovery to add verified sources to your project.",
            )
        )

    for work in works:
        _, warnings = format_apa7(work)
        if work.normalized_doi and normalize_doi(work.normalized_doi) is None:
            findings.append(
                IntegrityFindingOut(
                    severity="high",
                    category="doi_integrity",
                    message=f"Malformed DOI on “{work.title}”.",
                    remediation="Re-verify the DOI through Crossref lookup before citing.",
                    reference=work.title,
                )
            )
        if warnings:
            findings.append(
                IntegrityFindingOut(
                    severity="medium",
                    category="metadata_completeness",
                    message=(
                        f"Incomplete citation metadata for “{work.title}”: "
                        f"{', '.join(warnings)}."
                    ),
                    remediation=(
                        "Fill missing author, year, venue, or DOI from the publisher record."
                    ),
                    reference=work.title,
                )
            )
        if doc_text and work.authors_json:
            first_surname = str(work.authors_json[0]).strip().split()[-1].lower()
            if first_surname and first_surname not in doc_text:
                findings.append(
                    IntegrityFindingOut(
                        severity="low",
                        category="uncited_source",
                        message=(
                            f"Saved source “{work.title}” ({first_surname.title()}) "
                            "does not appear in the selected manuscript draft."
                        ),
                        remediation=(
                            "Cite it in the body text or remove it from the reference list."
                        ),
                        reference=work.title,
                    )
                )

    return IntegrityReportOut(
        project_id=project_id,
        document_id=document_id,
        total_project_sources=len(works),
        findings=findings,
    )


def _build_defense_questions(
    project_title: str,
    topic: str | None,
    question_count: int,
    sources: list[AcademicWork],
    has_doc: bool,
) -> list[dict[str, Any]]:
    source_label = sources[0].title if sources else "your project literature"
    doc_loc = "selected manuscript" if has_doc else f"project '{project_title}'"
    bank: list[dict[str, Any]] = [
        {
            "category": "rationale",
            "question": (
                f"What specific gap or problem motivated “{project_title}”"
                f"{f' ({topic})' if topic else ''}, and why does it matter?"
            ),
            "locator": doc_loc,
        },
        {
            "category": "literature",
            "question": (
                f"How does your study build on or differ from “{source_label}”?"
            ),
            "locator": f"Source: {source_label}",
        },
        {
            "category": "methodology",
            "question": (
                "Why is your chosen research design and sampling strategy the best fit "
                "for your research questions?"
            ),
            "locator": doc_loc,
        },
        {
            "category": "limitations",
            "question": (
                "What are the two biggest limitations or threats to validity in your study, "
                "and how did you mitigate them?"
            ),
            "locator": doc_loc,
        },
        {
            "category": "ethics",
            "question": (
                "What ethical considerations (consent, privacy, bias, or data handling) "
                "apply to your participants or dataset?"
            ),
            "locator": doc_loc,
        },
        {
            "category": "implications",
            "question": (
                "If your main findings hold, what concrete recommendation can stakeholders "
                "act on — and what should you NOT over-claim?"
            ),
            "locator": doc_loc,
        },
    ]
    return bank[:question_count]


def evaluate_defense_answer(answer: str, category: str) -> dict[str, Any]:
    words = len(answer.split())
    lowered = answer.lower()
    tips: list[str] = []
    strengths: list[str] = []

    if words >= 35:
        strengths.append("Provided a substantive explanation with enough detail to follow.")
    else:
        tips.append(
            "Expand your response with concrete rationale or an example (aim for 3–5 sentences)."
        )

    evidence_cues = (
        "because",
        "study",
        "source",
        "data",
        "sample",
        "limitation",
        "evidence",
        "method",
    )
    if any(cue in lowered for cue in evidence_cues):
        strengths.append("Connected your reasoning to evidence or methodology cues.")
    else:
        tips.append(
            "Anchor your point explicitly to a cited study, variable, or methodological choice."
        )

    return {
        "category": category,
        "word_count": words,
        "strengths": strengths or ["Direct attempt at answering the panel question."],
        "suggestions": tips
        or ["Consider adding one counter-argument or limitation to strengthen rigor."],
    }


async def create_defense_session(
    session: AsyncSession,
    user_id: uuid.UUID,
    project_id: uuid.UUID,
    payload: DefenseSessionCreate,
) -> DefenseSession:
    project = await get_project(session, user_id, project_id)
    has_doc = False
    if payload.document_id is not None:
        await get_document(session, user_id, payload.document_id)
        has_doc = True

    src_rows = await session.execute(
        select(AcademicWork)
        .join(ProjectSource, ProjectSource.work_id == AcademicWork.id)
        .where(ProjectSource.project_id == project_id)
        .limit(5)
    )
    sources = list(src_rows.scalars().all())
    questions = _build_defense_questions(
        project.title, project.topic, payload.question_count, sources, has_doc
    )

    ds = DefenseSession(
        project_id=project_id,
        user_id=user_id,
        document_id=payload.document_id,
        status="active",
        questions_json=questions,
        answers_json=[],
        summary_json=None,
    )
    session.add(ds)
    await session.commit()
    await session.refresh(ds)
    return ds


async def get_defense_session(
    session: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> DefenseSession:
    ds = await session.get(DefenseSession, session_id)
    if ds is None or ds.user_id != user_id:
        raise NotFoundError("Defense session not found")
    return ds


async def submit_defense_answer(
    session: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    payload: DefenseAnswerRequest,
) -> DefenseSession:
    ds = await get_defense_session(session, user_id, session_id)
    if payload.question_index >= len(ds.questions_json):
        raise ValidationError("Question index is out of range for this session.")
    question = ds.questions_json[payload.question_index]
    feedback = evaluate_defense_answer(payload.answer, str(question.get("category", "general")))

    answers = [
        a for a in (ds.answers_json or []) if a.get("question_index") != payload.question_index
    ]
    answers.append(
        {
            "question_index": payload.question_index,
            "answer": payload.answer.strip(),
            "feedback": feedback,
        }
    )
    answers.sort(key=lambda item: item["question_index"])
    ds.answers_json = answers
    await session.commit()
    await session.refresh(ds)
    return ds


async def finish_defense_session(
    session: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID
) -> DefenseSession:
    ds = await get_defense_session(session, user_id, session_id)
    total_q = len(ds.questions_json or [])
    answered = len(ds.answers_json or [])
    all_tips: list[str] = []
    for a in ds.answers_json or []:
        all_tips.extend((a.get("feedback") or {}).get("suggestions") or [])
    ds.status = "finished"
    ds.summary_json = {
        "questions_total": total_q,
        "questions_answered": answered,
        "completion_rate": round((answered / total_q) * 100, 1) if total_q else 0.0,
        "recommended_review": list(dict.fromkeys(all_tips))[:5],
        "disclaimer": (
            "Practice summary only — not a prediction of a real panel decision or grade."
        ),
    }
    await session.commit()
    await session.refresh(ds)
    return ds
