"""
Coding Task Factory - Reusable verification-first benchmark task factory.
"""

from task_factory.errors import (
    CommitShaMismatchError,
    GitOperationError,
    GitTimeoutError,
    InvalidCommitShaError,
    ProvenanceError,
    RepositoryNotApprovedError,
    TaskFactoryError,
    UnsafeCheckoutError,
    WorkspaceCollisionError,
)
from task_factory.intake import RepositoryIntakeService
from task_factory.models import (
    IntakeResult,
    ProvenanceRecord,
    RepositoryDefinition,
    validate_commit_sha,
)
from task_factory.registry import (
    get_approved_repository,
    is_approved_repository,
    list_approved_repositories,
)

__all__ = [
    "TaskFactoryError",
    "RepositoryNotApprovedError",
    "InvalidCommitShaError",
    "GitOperationError",
    "GitTimeoutError",
    "CommitShaMismatchError",
    "WorkspaceCollisionError",
    "UnsafeCheckoutError",
    "ProvenanceError",
    "RepositoryDefinition",
    "ProvenanceRecord",
    "IntakeResult",
    "validate_commit_sha",
    "get_approved_repository",
    "is_approved_repository",
    "list_approved_repositories",
    "RepositoryIntakeService",
]
