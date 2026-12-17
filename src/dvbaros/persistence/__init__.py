"""Local SQLite persistence behind repository boundaries."""

from dvbaros.persistence.database import Database, SCHEMA_VERSION
from dvbaros.persistence.errors import (
    DuplicateRecordError,
    RecordNotFoundError,
    SchemaVersionError,
)
from dvbaros.persistence.repositories import (
    ApprovalDecisionRepository,
    ApprovalRequestRepository,
    AuditEventRepository,
    TaskRepository,
)

__all__ = [
    "ApprovalDecisionRepository",
    "ApprovalRequestRepository",
    "AuditEventRepository",
    "Database",
    "DuplicateRecordError",
    "RecordNotFoundError",
    "SCHEMA_VERSION",
    "SchemaVersionError",
    "TaskRepository",
]
