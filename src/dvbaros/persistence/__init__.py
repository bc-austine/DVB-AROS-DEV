"""Local SQLite persistence behind repository boundaries."""

from dvbaros.persistence.continuity_repository import (
    CheckpointRepository,
    HandoverPackageRepository,
)
from dvbaros.persistence.contracts import PersistenceCursor, PersistenceRow, PersistenceSession, UnitOfWork
from dvbaros.persistence.database import Database, SCHEMA_VERSION
from dvbaros.persistence.experiment_transaction_composition import (
    ExperimentDomainTransaction,
    SQLiteExperimentDomainUnitOfWork,
)
from dvbaros.persistence.dataset_transaction_composition import (
    DatasetDomainTransaction,
    SQLiteDatasetDomainUnitOfWork,
)
from dvbaros.persistence.research_transaction_composition import (
    ResearchDomainTransaction,
    SQLiteResearchDomainUnitOfWork,
)
from dvbaros.persistence.transaction_composition import (
    PersistenceTransaction,
    SQLiteProjectAuditUnitOfWork,
)
from dvbaros.persistence.dependency_repository import TaskDependencyRepository
from dvbaros.persistence.ports import (
    ApprovalDecisionRepositoryPort,
    ApprovalRequestRepositoryPort,
    AuditEventRepositoryPort,
    EvidenceRepositoryPort,
    ExperimentRepositoryPort,
    DatasetRecordRepositoryPort,
    DatasetVersionRepositoryPort,
    HandoverPackageRepositoryPort,
    CheckpointRepositoryPort,
    MilestoneDependencyRepositoryPort,
    MilestoneTaskLinkRepositoryPort,
    ProjectDatasetLinkRepositoryPort,
    ProjectTaskLinkRepositoryPort,
    QuestionDatasetLinkRepositoryPort,
    QuestionTaskLinkRepositoryPort,
    ResearchMethodologyRepositoryPort,
    ResearchMilestoneRepositoryPort,
    ResearchObjectiveRepositoryPort,
    ResearchQuestionRepositoryPort,
    SpecialistRepositoryPort,
    ResearchProjectRepositoryPort,
    TaskDependencyRepositoryPort,
    TaskRepositoryPort,
)
from dvbaros.persistence.errors import (
    DuplicateRecordError,
    RecordNotFoundError,
    SchemaVersionError,
)
from dvbaros.persistence.evidence_repository import EvidenceRepository
from dvbaros.persistence.repositories import (
    ApprovalDecisionRepository,
    ApprovalRequestRepository,
    AuditEventRepository,
    TaskRepository,
)
from dvbaros.persistence.specialist_repository import SpecialistRepository

__all__ = [
    "ApprovalDecisionRepository",
    "ApprovalDecisionRepositoryPort",
    "ApprovalRequestRepository",
    "ApprovalRequestRepositoryPort",
    "AuditEventRepository",
    "AuditEventRepositoryPort",
    "CheckpointRepository",
    "Database",
    "DatasetDomainTransaction",
    "SQLiteDatasetDomainUnitOfWork",
    "DuplicateRecordError",
    "EvidenceRepository",
    "EvidenceRepositoryPort",
    "ExperimentRepositoryPort",
    "ExperimentDomainTransaction",
    "SQLiteExperimentDomainUnitOfWork",
    "DatasetRecordRepositoryPort",
    "DatasetVersionRepositoryPort",
    "HandoverPackageRepositoryPort",
    "CheckpointRepositoryPort",
    "MilestoneDependencyRepositoryPort",
    "MilestoneTaskLinkRepositoryPort",
    "ProjectDatasetLinkRepositoryPort",
    "ProjectTaskLinkRepositoryPort",
    "QuestionDatasetLinkRepositoryPort",
    "QuestionTaskLinkRepositoryPort",
    "ResearchMethodologyRepositoryPort",
    "ResearchMilestoneRepositoryPort",
    "ResearchObjectiveRepositoryPort",
    "ResearchQuestionRepositoryPort",
    "SpecialistRepositoryPort",
    "HandoverPackageRepository",
    "PersistenceCursor",
    "PersistenceRow",
    "PersistenceSession",
    "PersistenceTransaction",
    "SQLiteProjectAuditUnitOfWork",
    "ResearchDomainTransaction",
    "SQLiteResearchDomainUnitOfWork",
    "ResearchProjectRepositoryPort",
    "RecordNotFoundError",
    "SCHEMA_VERSION",
    "SchemaVersionError",
    "SpecialistRepository",
    "TaskDependencyRepository",
    "TaskDependencyRepositoryPort",
    "TaskRepository",
    "TaskRepositoryPort",
    "UnitOfWork",
]
