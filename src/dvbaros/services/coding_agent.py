"""Provider-independent coding-agent contract with a zero-side-effect dry run."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from dvbaros.redaction import SafeMessageError


@dataclass(frozen=True, slots=True)
class RepositoryReference:
    full_name: str
    branch: str
    base_branch: str


@dataclass(frozen=True, slots=True)
class PullRequestMetadata:
    repository: RepositoryReference
    title: str
    base_branch: str
    head_branch: str
    dry_run: bool


@dataclass(frozen=True, slots=True)
class CodingWorkAssignment:
    task_id: str
    repository: RepositoryReference
    instruction: str
    allowed_paths: tuple[str, ...]
    max_files: int = 10


@dataclass(frozen=True, slots=True)
class PlannedOperation:
    kind: str
    target: str
    description: str


@dataclass(frozen=True, slots=True)
class CodingAgentResult:
    assignment: CodingWorkAssignment
    operations: tuple[PlannedOperation, ...]
    pull_request: PullRequestMetadata
    dry_run: bool
    side_effects: tuple[str, ...]


class CodingAgentError(SafeMessageError):
    """Base class for coding-agent adapter failures."""


class CodingAgentAdapter(Protocol):
    """Replaceable adapter contract. Live adapters are not implemented."""

    def plan(self, assignment: CodingWorkAssignment) -> CodingAgentResult: ...


class DryRunCodingAgentAdapter:
    """Plan a bounded change without touching a repository or remote."""

    def __init__(self, *, max_operations: int = 3) -> None:
        if max_operations < 1:
            raise ValueError("max_operations must be positive")
        self._max_operations = max_operations

    def plan(self, assignment: CodingWorkAssignment) -> CodingAgentResult:
        if assignment.max_files < 1:
            raise CodingAgentError("max_files must be positive")
        if not assignment.allowed_paths:
            raise CodingAgentError("allowed_paths must not be empty")
        repository = assignment.repository
        operations = (
            PlannedOperation(
                kind="inspect",
                target=repository.full_name,
                description="read-only repository inspection",
            ),
            PlannedOperation(
                kind="branch",
                target=repository.branch,
                description=f"would branch from {repository.base_branch}",
            ),
            PlannedOperation(
                kind="pull_request",
                target=f"{repository.full_name}#{repository.branch}",
                description="would open a review-only pull request",
            ),
        )[: self._max_operations]
        result = CodingAgentResult(
            assignment=assignment,
            operations=operations,
            pull_request=PullRequestMetadata(
                repository=repository,
                title=f"MVP: {assignment.task_id}",
                base_branch=repository.base_branch,
                head_branch=repository.branch,
                dry_run=True,
            ),
            dry_run=True,
            side_effects=(),
        )
        if result.dry_run is False or result.side_effects:
            raise CodingAgentError("dry-run plan unexpectedly contains side effects")
        return result

    def apply(self, result: CodingAgentResult) -> None:
        """Always fail closed: this adapter never performs live operations."""
        raise CodingAgentError("dry-run adapter cannot apply changes")
