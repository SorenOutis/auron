"""Stored evaluation reports (plan Phase 6).

A report is stored whole rather than as per-task rows: it is a measurement taken at a
moment, and its value is that it can be compared to the next one without re-deriving what
the scoring code believed that day. Normalising it into tables would make this quarter's
report change meaning when next quarter's scoring changes.

`results_json` keeps every rubric item, including the ones that passed, because the useful
question later is usually "did this task ever fail this item" rather than "what was the
mean".
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class EvalReport(Base):
    __tablename__ = "eval_reports"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    suite: Mapped[str] = mapped_column(String(120), nullable=False, default="golden-v1")
    model_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    provider_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    aggregate_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    results_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    notes_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (Index("ix_eval_reports_user_created", "user_id", "created_at"),)
