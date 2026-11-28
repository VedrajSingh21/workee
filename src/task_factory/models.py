"""
Data models and validation for Coding Task Factory.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from task_factory.errors import InvalidCommitShaError

HEX_40_PATTERN = re.compile(r"^[0-9a-fA-F]{40}$")


def validate_commit_sha(commit_sha: str) -> str:
    """
    Validates that commit_sha is a strict 40-character hexadecimal Git commit SHA.

    Rejects:
    - Non-string types
    - Empty strings
    - Strings with leading, trailing, or internal whitespace
    - Abbreviated SHAs (< 40 characters)
    - Branch names or tags
    - Non-hexadecimal characters

    Returns normalized lowercase 40-character hexadecimal string.
    """
    if not isinstance(commit_sha, str):
        raise InvalidCommitShaError(f"Commit SHA must be a string, got {type(commit_sha).__name__}")

    # Explicitly reject any whitespace
    if commit_sha != commit_sha.strip() or any(c.isspace() for c in commit_sha):
        raise InvalidCommitShaError("Commit SHA must not contain leading, trailing, or internal whitespace.")

    if not commit_sha:
        raise InvalidCommitShaError("Commit SHA cannot be empty.")

    if len(commit_sha) != 40:
        raise InvalidCommitShaError(
            f"Commit SHA must be exactly 40 hexadecimal characters, got {len(commit_sha)} characters: {commit_sha!r}"
        )

    if not HEX_40_PATTERN.match(commit_sha):
        raise InvalidCommitShaError(
            f"Commit SHA contains invalid non-hexadecimal characters: {commit_sha!r}"
        )

    return commit_sha.lower()


@dataclass(frozen=True)
class RepositoryDefinition:
    """Metadata specification for an approved target repository."""

    id: str
    owner: str
    name: str
    repo_url: str
    language: str
    test_ecosystem: str

    @property
    def owner_name(self) -> str:
        return f"{self.owner}/{self.name}"


@dataclass(frozen=True)
class ProvenanceRecord:
    """Immutable provenance record for a verified repository intake."""

    schema_version: str
    repository_id: str
    canonical_repo_url: str
    repository_owner_name: str
    requested_commit_sha: str
    resolved_commit_sha: str
    checkout_path: str
    detached_head: bool
    intake_timestamp_utc: str
    git_version: str
    intake_status: str

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    @classmethod
    def from_dict(cls, data: dict) -> ProvenanceRecord:
        """Parses a dictionary into a validated ProvenanceRecord."""
        required_fields = {
            "schema_version",
            "repository_id",
            "canonical_repo_url",
            "repository_owner_name",
            "requested_commit_sha",
            "resolved_commit_sha",
            "checkout_path",
            "detached_head",
            "intake_timestamp_utc",
            "git_version",
            "intake_status",
        }
        missing = required_fields - set(data.keys())
        if missing:
            raise ValueError(f"Missing required provenance fields: {sorted(missing)}")
        return cls(
            schema_version=str(data["schema_version"]),
            repository_id=str(data["repository_id"]),
            canonical_repo_url=str(data["canonical_repo_url"]),
            repository_owner_name=str(data["repository_owner_name"]),
            requested_commit_sha=str(data["requested_commit_sha"]),
            resolved_commit_sha=str(data["resolved_commit_sha"]),
            checkout_path=str(data["checkout_path"]),
            detached_head=bool(data["detached_head"]),
            intake_timestamp_utc=str(data["intake_timestamp_utc"]),
            git_version=str(data["git_version"]),
            intake_status=str(data["intake_status"]),
        )


@dataclass(frozen=True)
class IntakeResult:
    """Typed result of a repository intake operation."""

    success: bool
    repository: RepositoryDefinition
    commit_sha: str
    checkout_dir: Path
    provenance: ProvenanceRecord
    provenance_file: Path
