"""Internal administrator routes for platform operations (not a teacher workspace)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select

from app.api.deps import AdminUser, DbSession
from app.core.errors import NotFoundError, ValidationError
from app.db.models import AuditEvent, ProviderConfig, User, Workflow, WorkflowRun
from app.schemas.auth import (
    AdminOverviewOut,
    AdminUserOut,
    AdminUserStatusUpdate,
    AuditEventOut,
)
from app.services.auth import record_audit_event

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview", response_model=AdminOverviewOut)
async def admin_overview(_: AdminUser, session: DbSession) -> AdminOverviewOut:
    total_users = int((await session.execute(select(func.count(User.id)))).scalar_one())
    active_users = int(
        (
            await session.execute(select(func.count(User.id)).where(User.status == "active"))
        ).scalar_one()
    )
    pending_users = int(
        (
            await session.execute(
                select(func.count(User.id)).where(User.status == "pending_verification")
            )
        ).scalar_one()
    )
    suspended_users = int(
        (
            await session.execute(select(func.count(User.id)).where(User.status == "suspended"))
        ).scalar_one()
    )
    total_workflows = int((await session.execute(select(func.count(Workflow.id)))).scalar_one())
    total_runs = int((await session.execute(select(func.count(WorkflowRun.id)))).scalar_one())
    total_providers = int(
        (await session.execute(select(func.count(ProviderConfig.id)))).scalar_one()
    )
    total_tokens = int(
        (
            await session.execute(select(func.coalesce(func.sum(WorkflowRun.tokens_in), 0)))
        ).scalar_one()
        + (
            await session.execute(select(func.coalesce(func.sum(WorkflowRun.tokens_out), 0)))
        ).scalar_one()
    )
    return AdminOverviewOut(
        total_users=total_users,
        active_users=active_users,
        pending_verification_users=pending_users,
        suspended_users=suspended_users,
        total_workflows=total_workflows,
        total_runs=total_runs,
        total_providers=total_providers,
        total_tokens_used=total_tokens,
    )


@router.get("/users", response_model=list[AdminUserOut])
async def list_users(
    _: AdminUser,
    session: DbSession,
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[AdminUserOut]:
    stmt = select(User).order_by(User.created_at.desc()).limit(limit)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.email.ilike(pattern), User.name.ilike(pattern)))
    users = list((await session.execute(stmt)).scalars().all())
    return [AdminUserOut.from_user(u) for u in users]


@router.patch("/users/{user_id}/status", response_model=AdminUserOut)
async def update_user_status(
    user_id: uuid.UUID,
    payload: AdminUserStatusUpdate,
    admin: AdminUser,
    session: DbSession,
) -> AdminUserOut:
    if user_id == admin.id and payload.status == "suspended":
        raise ValidationError("You cannot suspend your own administrator account.")

    target = await session.get(User, user_id)
    if target is None:
        raise NotFoundError("User not found")

    previous_status = target.status
    target.status = payload.status
    if payload.status == "suspended":
        # Immediately invalidate active session cookies for the suspended account.
        target.token_version = (target.token_version or 0) + 1

    await record_audit_event(
        session,
        actor_id=admin.id,
        action="admin.user_status_changed",
        resource_type="user",
        resource_id=str(target.id),
        metadata={
            "previous_status": previous_status,
            "new_status": payload.status,
            "reason": payload.reason or "",
        },
    )
    await session.commit()
    await session.refresh(target)
    return AdminUserOut.from_user(target)


@router.get("/audit-events", response_model=list[AuditEventOut])
async def list_audit_events(
    _: AdminUser,
    session: DbSession,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[AuditEventOut]:
    result = await session.execute(
        select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(limit)
    )
    return [AuditEventOut.model_validate(item) for item in result.scalars().all()]
