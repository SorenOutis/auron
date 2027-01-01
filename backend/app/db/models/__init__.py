"""SQLAlchemy models."""

from app.db.models.academic import (
    AcademicWork,
    LibrarySource,
    LiteratureMatrixEntry,
    ProjectSource,
)
from app.db.models.academic_tools import DefenseSession, StatisticsAnalysis
from app.db.models.documents import DocumentChunk, DocumentVersion, ResearchDocument
from app.db.models.eval_report import EvalReport
from app.db.models.project import ResearchProject
from app.db.models.provider_config import ProviderConfig
from app.db.models.skill import Skill
from app.db.models.user import AuditEvent, AuthToken, StudentProfile, User
from app.db.models.workflow import (
    AgentEvent,
    Workflow,
    WorkflowApproval,
    WorkflowReview,
    WorkflowRun,
    WorkflowSource,
    WorkflowStep,
)

__all__ = [
    "AcademicWork",
    "AgentEvent",
    "AuditEvent",
    "AuthToken",
    "DefenseSession",
    "DocumentChunk",
    "DocumentVersion",
    "EvalReport",
    "LibrarySource",
    "LiteratureMatrixEntry",
    "ProjectSource",
    "ProviderConfig",
    "ResearchDocument",
    "ResearchProject",
    "Skill",
    "StatisticsAnalysis",
    "StudentProfile",
    "User",
    "Workflow",
    "WorkflowApproval",
    "WorkflowReview",
    "WorkflowRun",
    "WorkflowSource",
    "WorkflowStep",
]
