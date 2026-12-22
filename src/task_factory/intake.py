"""
Repository Intake Service for Coding Task Factory.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from task_factory.registry import RepositoryDefinition

from task_factory.errors import (
    CommitShaMismatchError,
    ProvenanceError,
    UnsafeCheckoutError,
    WorkspaceCollisionError,
)
from task_factory.git import (
    checkout_commit_detached,
    clone_repository,
    fetch_origin,
    get_git_version,
    get_head_commit_sha,
    get_origin_url,
    is_detached_head,
    is_valid_git_repository,
    is_working_tree_clean,
)
from task_factory.models import (
    IntakeResult,
    ProvenanceRecord,
    validate_commit_sha,
)
from task_factory.registry import get_approved_repository

DEFAULT_PROVENANCE_SCHEMA = "1.0"


def _normalize_repo_url(url: str) -> str:
    """Normalizes git URL for safe equivalence comparison."""
    norm = url.strip().rstrip("/")
    if norm.endswith(".git"):
        norm = norm[:-4]
    return norm.lower()


class RepositoryIntakeService:
    """
    Orchestrates the safe, reproducible intake of an approved Git repository
    at an exact immutable commit.
    """

    def __init__(self, base_workspace_dir: Path | None = None, repo_root: Path | None = None):
        """
        Args:
            base_workspace_dir: Directory where repository checkouts are placed.
                                Defaults to `<repo_root>/workspace/intake`.
            repo_root: Root directory of the Coding Task Factory project.
        """
        if repo_root is None:
            # Resolved relative to this file: src/task_factory/intake.py -> root
            self.repo_root = Path(__file__).resolve().parent.parent.parent
        else:
            self.repo_root = repo_root.resolve()

        if base_workspace_dir is None:
            self.base_workspace_dir = self.repo_root / "workspace" / "intake"
        else:
            self.base_workspace_dir = base_workspace_dir.resolve()

    def intake(
        self,
        repo_id: str,
        commit_sha: str,
        timeout: float = 300.0,
    ) -> IntakeResult:
        """
        Executes repository intake for the specified approved repository and commit SHA.

        Steps:
        1. Validate repository ID against approved registry.
        2. Validate commit SHA is strict 40-character hex.
        3. Determine target checkout directory.
        4. Clone or fetch and checkout exact commit in detached HEAD.
        5. Verify resolved HEAD matches requested SHA.
        6. Atomically record immutable provenance.
        7. Return typed IntakeResult.
        """
        repo_def = get_approved_repository(repo_id)
        validated_sha = validate_commit_sha(commit_sha)

        checkout_dir = self.base_workspace_dir / repo_def.id
        self._validate_path_safety(checkout_dir)

        if checkout_dir.exists():
            if not is_valid_git_repository(checkout_dir):
                raise WorkspaceCollisionError(
                    f"Target checkout directory exists but is not a valid Git repository: {checkout_dir}. "
                    "Refusing to overwrite or delete existing non-repository directory."
                )

            # Verify the existing checkout belongs to the same approved repository
            existing_origin = get_origin_url(checkout_dir)
            if _normalize_repo_url(existing_origin) != _normalize_repo_url(repo_def.repo_url):
                raise WorkspaceCollisionError(
                    f"Target directory {checkout_dir} contains an unrelated repository "
                    f"(origin: {existing_origin!r}, expected: {repo_def.repo_url!r})."
                )

            # Check working tree cleanliness before reusing or switching commits
            if not is_working_tree_clean(checkout_dir):
                raise UnsafeCheckoutError(
                    f"Target directory {checkout_dir} contains uncommitted modifications or untracked files. "
                    "Refusing to modify or reuse a dirty checkout."
                )

            current_sha = get_head_commit_sha(checkout_dir)
            detached = is_detached_head(checkout_dir)

            if current_sha == validated_sha and detached:
                # Existing checkout is already at the exact requested commit in detached HEAD
                pass
            else:
                # Fetch updates and checkout the target commit
                fetch_origin(checkout_dir, timeout=timeout)
                checkout_commit_detached(checkout_dir, validated_sha, timeout=timeout)
        else:
            # Fresh checkout
            clone_repository(repo_def.repo_url, checkout_dir, timeout=timeout)
            checkout_commit_detached(checkout_dir, validated_sha, timeout=timeout)

        # Independent verification of checkout
        resolved_sha = get_head_commit_sha(checkout_dir)
        if resolved_sha != validated_sha:
            raise CommitShaMismatchError(
                f"Resolved HEAD SHA {resolved_sha!r} does not match requested SHA {validated_sha!r}."
            )

        detached_status = is_detached_head(checkout_dir)
        if not detached_status:
            raise CommitShaMismatchError(
                f"Checkout at {checkout_dir} is not in a detached HEAD state."
            )

        # Compute safe workspace-relative checkout path without host personal paths
        try:
            rel_checkout_path = checkout_dir.relative_to(self.repo_root).as_posix()
        except ValueError:
            # Fallback to path relative to base_workspace_dir
            rel_checkout_path = f"workspace/intake/{repo_def.id}"

        provenance_file = checkout_dir / "provenance.json"
        if provenance_file.exists():
            provenance = self._verify_and_load_existing_provenance(
                provenance_file=provenance_file,
                repo_def=repo_def,
                validated_sha=validated_sha,
                resolved_sha=resolved_sha,
                rel_checkout_path=rel_checkout_path,
                detached_status=detached_status,
            )
        else:
            git_ver = get_git_version()
            intake_time_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

            provenance = ProvenanceRecord(
                schema_version=DEFAULT_PROVENANCE_SCHEMA,
                repository_id=repo_def.id,
                canonical_repo_url=repo_def.repo_url,
                repository_owner_name=repo_def.owner_name,
                requested_commit_sha=validated_sha,
                resolved_commit_sha=resolved_sha,
                checkout_path=rel_checkout_path,
                detached_head=detached_status,
                intake_timestamp_utc=intake_time_utc,
                git_version=git_ver,
                intake_status="SUCCESS",
            )
            self._write_provenance_atomic(provenance_file, provenance)

        return IntakeResult(
            success=True,
            repository=repo_def,
            commit_sha=resolved_sha,
            checkout_dir=checkout_dir,
            provenance=provenance,
            provenance_file=provenance_file,
        )

    def validate_checkout_provenance(
        self,
        repo_id: str,
        commit_sha: str,
        checkout_dir: Path | None = None,
    ) -> ProvenanceRecord:
        """
        Comprehensive provenance and checkout validator for consuming services (like analyzers).

        Validates:
        1. Repository ID against approved registry.
        2. Strict 40-character hexadecimal commit SHA.
        3. Path containment and strict absence of symlinks.
        4. Valid Git repository in clean detached HEAD state at exact commit SHA.
        5. Origin URL matches canonical repository definition.
        6. Working tree cleanliness.
        7. Full provenance JSON validation (schema, repo_id, URL, commits, detached HEAD, status).
        """
        repo_def = get_approved_repository(repo_id)
        validated_sha = validate_commit_sha(commit_sha)

        if checkout_dir is None:
            checkout_dir = self.base_workspace_dir / repo_def.id

        self._validate_path_safety(checkout_dir)

        if not checkout_dir.is_dir():
            raise WorkspaceCollisionError(
                f"Checkout directory does not exist: {checkout_dir}. "
                f"Please run 'task-factory intake --repo {repo_def.id} --commit {validated_sha}' first."
            )

        if not is_valid_git_repository(checkout_dir):
            raise WorkspaceCollisionError(
                f"Target checkout directory exists but is not a valid Git repository: {checkout_dir}."
            )

        existing_origin = get_origin_url(checkout_dir)
        if _normalize_repo_url(existing_origin) != _normalize_repo_url(repo_def.repo_url):
            raise WorkspaceCollisionError(
                f"Target directory {checkout_dir} contains an unrelated repository "
                f"(origin: {existing_origin!r}, expected: {repo_def.repo_url!r})."
            )

        if not is_working_tree_clean(checkout_dir):
            raise UnsafeCheckoutError(
                f"Target directory {checkout_dir} contains uncommitted modifications or untracked files. "
                "Refusing to analyze a dirty checkout."
            )

        current_sha = get_head_commit_sha(checkout_dir)
        if current_sha != validated_sha:
            raise CommitShaMismatchError(
                f"Checkout HEAD SHA {current_sha!r} does not match requested SHA {validated_sha!r}."
            )

        detached_status = is_detached_head(checkout_dir)
        if not detached_status:
            raise CommitShaMismatchError(
                f"Checkout at {checkout_dir} is not in a detached HEAD state."
            )

        try:
            rel_checkout_path = checkout_dir.relative_to(self.repo_root).as_posix()
        except ValueError:
            rel_checkout_path = f"workspace/intake/{repo_def.id}"

        provenance_file = checkout_dir / "provenance.json"
        if not provenance_file.is_file():
            raise ProvenanceError(
                f"Provenance file missing at {provenance_file}. Repository must be taken in through Repository Intake Engine."
            )

        return self._verify_and_load_existing_provenance(
            provenance_file=provenance_file,
            repo_def=repo_def,
            validated_sha=validated_sha,
            resolved_sha=current_sha,
            rel_checkout_path=rel_checkout_path,
            detached_status=detached_status,
        )

    def _validate_path_safety(self, checkout_dir: Path) -> None:
        """
        Validates that checkout_dir and all its parent directories are safe,
        strictly contained within the designated workspace, and free of symlinks.

        Rejects before any Git or file write operations:
        - Workspace root is a symlink.
        - Intermediate directory is a symlink.
        - Final checkout directory is a symlink.
        - Resolved path escapes the designated workspace directory.
        """
        # 1. Base workspace directory cannot be a symlink
        if self.base_workspace_dir.is_symlink():
            raise WorkspaceCollisionError(
                f"Base workspace directory {self.base_workspace_dir} is a symbolic link. "
                "Symlinked workspace directories are strictly prohibited."
            )

        # 2. Final checkout directory cannot be a symlink
        if checkout_dir.is_symlink():
            raise WorkspaceCollisionError(
                f"Checkout directory {checkout_dir} is a symbolic link. "
                "Symlinked checkout paths are strictly prohibited."
            )

        # 3. Path containment: both logical and resolved paths must remain inside base_workspace_dir
        try:
            resolved_checkout = checkout_dir.resolve()
            resolved_base = self.base_workspace_dir.resolve()
            resolved_checkout.relative_to(resolved_base)
            if checkout_dir.is_absolute() and self.base_workspace_dir.is_absolute():
                checkout_dir.relative_to(self.base_workspace_dir)
        except ValueError as exc:
            raise WorkspaceCollisionError(
                f"Checkout path {checkout_dir} escapes base workspace directory {self.base_workspace_dir}."
            ) from exc

        # 4. Check all intermediate directories between base_workspace_dir and checkout_dir
        curr = checkout_dir.parent
        while curr != curr.parent and curr != self.base_workspace_dir:
            if curr.is_symlink():
                raise WorkspaceCollisionError(
                    f"Intermediate directory {curr} is a symbolic link. "
                    "Symlinked parent/intermediate paths are strictly prohibited."
                )
            curr = curr.parent

        # 5. Check intermediate directories from base_workspace_dir up to repo_root
        if self.base_workspace_dir != self.repo_root:
            curr_parent = self.base_workspace_dir.parent
            while curr_parent != curr_parent.parent:
                if curr_parent.is_symlink():
                    raise WorkspaceCollisionError(
                        f"Directory {curr_parent} in workspace hierarchy is a symbolic link. "
                        "Symlinked workspace paths are strictly prohibited."
                    )
                if curr_parent == self.repo_root:
                    break
                curr_parent = curr_parent.parent

    def _verify_and_load_existing_provenance(
        self,
        provenance_file: Path,
        repo_def: RepositoryDefinition,
        validated_sha: str,
        resolved_sha: str,
        rel_checkout_path: str,
        detached_status: bool,
    ) -> ProvenanceRecord:
        """
        Verifies that an existing provenance file is valid JSON, has all required fields,
        and matches the expected checkout identity. Refuses to overwrite user modifications.
        """
        try:
            raw_text = provenance_file.read_text(encoding="utf-8")
        except OSError as exc:
            raise ProvenanceError(f"Cannot read existing provenance file at {provenance_file}: {exc}") from exc

        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ProvenanceError(
                f"Existing provenance file at {provenance_file} is malformed JSON: {exc}. Refusing to overwrite."
            ) from exc

        if not isinstance(data, dict):
            raise ProvenanceError(
                f"Existing provenance file at {provenance_file} does not contain a JSON object. Refusing to overwrite."
            )

        # Verify identity fields match expected checkout parameters
        mismatches = []
        if data.get("schema_version") != DEFAULT_PROVENANCE_SCHEMA:
            mismatches.append(f"schema_version (expected {DEFAULT_PROVENANCE_SCHEMA!r}, got {data.get('schema_version')!r})")
        if data.get("repository_id") != repo_def.id:
            mismatches.append(f"repository_id (expected {repo_def.id!r}, got {data.get('repository_id')!r})")
        if data.get("canonical_repo_url") != repo_def.repo_url:
            mismatches.append(f"canonical_repo_url (expected {repo_def.repo_url!r}, got {data.get('canonical_repo_url')!r})")
        if data.get("requested_commit_sha") != validated_sha:
            mismatches.append(f"requested_commit_sha (expected {validated_sha!r}, got {data.get('requested_commit_sha')!r})")
        if data.get("resolved_commit_sha") != resolved_sha:
            mismatches.append(f"resolved_commit_sha (expected {resolved_sha!r}, got {data.get('resolved_commit_sha')!r})")
        if data.get("detached_head") != detached_status:
            mismatches.append(f"detached_head (expected {detached_status!r}, got {data.get('detached_head')!r})")
        if data.get("intake_status") != "SUCCESS":
            mismatches.append(f"intake_status (expected 'SUCCESS', got {data.get('intake_status')!r})")
        if data.get("checkout_path") != rel_checkout_path:
            mismatches.append(f"checkout_path (expected {rel_checkout_path!r}, got {data.get('checkout_path')!r})")

        if mismatches:
            raise ProvenanceError(
                f"Existing provenance file at {provenance_file} does not match expected checkout identity "
                f"({', '.join(mismatches)}). Refusing to overwrite user-modified or mismatched provenance."
            )

        try:
            return ProvenanceRecord.from_dict(data)
        except (ValueError, TypeError, KeyError) as exc:
            raise ProvenanceError(
                f"Existing provenance file at {provenance_file} has invalid structure: {exc}. Refusing to overwrite."
            ) from exc

    def _write_provenance_atomic(self, target_file: Path, provenance: ProvenanceRecord) -> None:
        """Writes provenance JSON atomically to prevent partial writes."""
        target_dir = target_file.parent
        target_dir.mkdir(parents=True, exist_ok=True)
        tmp_file = target_dir / f".tmp_{target_file.name}_{os.getpid()}"
        try:
            tmp_file.write_text(provenance.to_json(indent=2) + "\n", encoding="utf-8")
            os.replace(tmp_file, target_file)
        except Exception as exc:
            if tmp_file.exists():
                try:
                    tmp_file.unlink()
                except OSError:
                    pass
            raise ProvenanceError(f"Failed to atomically write provenance file: {exc}") from exc
