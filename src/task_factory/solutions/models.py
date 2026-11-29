"""
Data models and schemas for reference solution generation and validation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class SolutionStatus(str, Enum):
    DRAFT = "DRAFT"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    FAILED = "FAILED"


class PatchApplicationStatus(str, Enum):
    APPLIED_CLEANLY = "APPLIED_CLEANLY"
    REJECTED = "REJECTED"
    CONFLICT = "CONFLICT"
    NOT_APPLIED = "NOT_APPLIED"


@dataclass(frozen=True)
class PatchApplicationResult:
    """Outcome of attempting to apply a patch against an isolated checkout."""
    status: str
    target_commit: str
    applied_cleanly: bool
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    modified_files_actual: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SolutionMetadata:
    """Comprehensive metadata for a generated reference solution."""
    task_id: str
    source_opportunity_id: str
    repository: str
    base_commit: str
    specification_fingerprint: str
    adapter_name: str
    adapter_version: str
    generator_version: str
    status: str
    title: str
    summary: str
    modified_files_expected: list[str]
    modified_files_actual: list[str]
    patch_checksum_sha256: str
    patch_size_bytes: int
    patch_line_count: int
    review_flags: list[str] = field(default_factory=list)
    unresolved_decisions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SolutionValidationResult:
    """Validation report detailing patch integrity and isolated application."""
    task_id: str
    valid: bool
    validation_status: str
    patch_application: PatchApplicationResult
    checksum_verified: bool
    allowed_files_verified: bool
    whitespace_verified: bool
    validation_errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SolutionReport:
    """Top-level report summarizing all solutions generated and validated in a run."""
    report_schema_version: str
    engine_version: str
    repository_id: str
    commit_sha: str
    total_specifications_evaluated: int
    solutions_generated_count: int
    solutions_validated_count: int
    solutions: list[SolutionMetadata] = field(default_factory=list)
    validation_results: list[SolutionValidationResult] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_schema_version": self.report_schema_version,
            "engine_version": self.engine_version,
            "repository_id": self.repository_id,
            "commit_sha": self.commit_sha,
            "total_specifications_evaluated": self.total_specifications_evaluated,
            "solutions_generated_count": self.solutions_generated_count,
            "solutions_validated_count": self.solutions_validated_count,
            "solutions": [s.to_dict() for s in self.solutions],
            "validation_results": [v.to_dict() for v in self.validation_results],
            "summary": self.summary,
        }
