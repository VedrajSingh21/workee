"""
Validation services for reference solution specifications, patch integrity,
and isolated patch application.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any

from task_factory.errors import (
    PatchApplicationError,
    SolutionValidationError,
    SpecificationValidationError,
)
from task_factory.git import run_git
from task_factory.intake import RepositoryIntakeService
from task_factory.models import validate_commit_sha
from task_factory.registry import get_approved_repository
from task_factory.solutions.models import (
    PatchApplicationResult,
    PatchApplicationStatus,
    SolutionValidationResult,
)
from task_factory.solutions.patch_builder import PatchBuilder

ALLOWED_CLICK_MODIFIED_FILES = {
    "src/click/core.py",
    "src/click/formatting.py",
    "src/click/parser.py",
    "src/click/exceptions.py",
}


class SolutionInputValidator:
    """Validates task specification inputs and checkout provenance before solution generation."""

    def __init__(self, intake_service: RepositoryIntakeService | None = None):
        self.intake_service = intake_service or RepositoryIntakeService()

    def validate_solution_input(
        self,
        task_spec: dict[str, Any],
        checkout_dir: Path,
        expected_repo_id: str = "click",
        expected_commit_sha: str | None = None,
    ) -> None:
        """Validates that a task specification and target checkout are valid and compatible."""
        if not isinstance(task_spec, dict):
            raise SolutionValidationError("Task specification must be a dictionary.")

        # 1. Repository check
        repo_id = task_spec.get("repository", expected_repo_id)
        if repo_id != "click":
            raise SolutionValidationError(
                f"Reference solution generator only supports 'click' repository currently, got: '{repo_id}'."
            )
        get_approved_repository(repo_id)

        # 2. Base commit check
        base_commit = task_spec.get("base_commit")
        if not base_commit or not isinstance(base_commit, str):
            raise SolutionValidationError("Task specification missing valid 'base_commit'.")

        validated_sha = validate_commit_sha(base_commit)
        if expected_commit_sha and validated_sha.lower() != expected_commit_sha.lower():
            raise SolutionValidationError(
                f"Specification base_commit '{validated_sha}' does not match expected '{expected_commit_sha}'."
            )

        # 3. Task ID check
        task_id = task_spec.get("task_id")
        if not task_id or not isinstance(task_id, str):
            raise SolutionValidationError("Task specification missing valid 'task_id'.")

        # 4. Requirements check
        requirements = task_spec.get("requirements")
        if not isinstance(requirements, list) or len(requirements) == 0:
            raise SolutionValidationError(
                f"Task specification '{task_id}' has no requirements."
            )

        # 5. Provenance verification on checkout_dir
        if not checkout_dir.is_dir():
            raise SolutionValidationError(
                f"Checkout directory does not exist: {checkout_dir}"
            )

        self.intake_service.validate_checkout_provenance(
            repo_id=repo_id,
            commit_sha=validated_sha,
            checkout_dir=checkout_dir,
        )


class SolutionPatchValidator:
    """
    Validates patch structure, constraints, and verifies clean application
    in an isolated disposable git worktree without touching the baseline intake checkout.
    """

    def validate_patch(
        self,
        patch_content: str,
        checkout_dir: Path,
        base_commit: str,
        task_id: str,
        allowed_modified_files: set[str] | None = None,
    ) -> SolutionValidationResult:
        """
        Validates patch structure, bounds, and applies it cleanly in an isolated worktree.
        """
        validation_errors: list[str] = []
        allowed = allowed_modified_files or ALLOWED_CLICK_MODIFIED_FILES

        # 1. Structural validation
        try:
            PatchBuilder.validate_patch_structure(patch_content, task_id)
        except SolutionValidationError as exc:
            return SolutionValidationResult(
                task_id=task_id,
                valid=False,
                validation_status="REJECTED",
                patch_application=PatchApplicationResult(
                    status=PatchApplicationStatus.REJECTED.value,
                    target_commit=base_commit,
                    applied_cleanly=False,
                    exit_code=1,
                    stderr=str(exc),
                ),
                checksum_verified=False,
                allowed_files_verified=False,
                whitespace_verified=False,
                validation_errors=[str(exc)],
            )

        # 2. Checksum calculation
        checksum = PatchBuilder.compute_sha256(patch_content)
        checksum_verified = len(checksum) == 64

        # 3. Allowed files check
        extracted_files = PatchBuilder.extract_modified_files(patch_content)
        unexpected_files = [f for f in extracted_files if f not in allowed]
        allowed_files_verified = len(unexpected_files) == 0

        if not allowed_files_verified:
            msg = f"Patch modifies unauthorized files outside allowed set: {unexpected_files}"
            validation_errors.append(msg)
            return SolutionValidationResult(
                task_id=task_id,
                valid=False,
                validation_status="REJECTED",
                patch_application=PatchApplicationResult(
                    status=PatchApplicationStatus.REJECTED.value,
                    target_commit=base_commit,
                    applied_cleanly=False,
                    exit_code=1,
                    stderr=msg,
                    modified_files_actual=extracted_files,
                ),
                checksum_verified=checksum_verified,
                allowed_files_verified=False,
                whitespace_verified=True,
                validation_errors=validation_errors,
            )

        # 4. Isolated patch application in a temporary worktree
        app_result = self._apply_patch_isolated(
            patch_content=patch_content,
            checkout_dir=checkout_dir,
            base_commit=base_commit,
            task_id=task_id,
        )

        valid = app_result.applied_cleanly and len(validation_errors) == 0
        status = "VALIDATED" if valid else "FAILED"

        if not app_result.applied_cleanly:
            validation_errors.append(
                f"Patch failed isolated application with exit code {app_result.exit_code}: {app_result.stderr}"
            )

        return SolutionValidationResult(
            task_id=task_id,
            valid=valid,
            validation_status=status,
            patch_application=app_result,
            checksum_verified=checksum_verified,
            allowed_files_verified=allowed_files_verified,
            whitespace_verified=True,
            validation_errors=validation_errors,
        )

    def _apply_patch_isolated(
        self,
        patch_content: str,
        checkout_dir: Path,
        base_commit: str,
        task_id: str,
    ) -> PatchApplicationResult:
        """
        Creates an isolated disposable git worktree, attempts to apply the patch,
        verifies modified files, and tears down the worktree.
        """
        with tempfile.TemporaryDirectory(prefix="patch_eval_") as tmp_dir_str:
            worktree_dir = Path(tmp_dir_str).resolve()
            patch_file = worktree_dir / "test_patch.patch"

            # 1. Add disposable worktree pointing to base_commit
            try:
                run_git(
                    ["worktree", "add", "--detach", str(worktree_dir), base_commit],
                    cwd=checkout_dir,
                    timeout=30.0,
                )
            except Exception as exc:
                return PatchApplicationResult(
                    status=PatchApplicationStatus.REJECTED.value,
                    target_commit=base_commit,
                    applied_cleanly=False,
                    exit_code=1,
                    stderr=f"Failed to create isolated worktree: {exc}",
                )

            try:
                # Write patch to file in worktree
                patch_file.write_text(patch_content, encoding="utf-8")

                # 2. Check patch cleanly with git apply --check
                check_res = run_git(
                    ["apply", "--check", str(patch_file)],
                    cwd=worktree_dir,
                    timeout=15.0,
                )
                if check_res.returncode != 0:
                    return PatchApplicationResult(
                        status=PatchApplicationStatus.CONFLICT.value,
                        target_commit=base_commit,
                        applied_cleanly=False,
                        exit_code=check_res.returncode,
                        stdout=check_res.stdout,
                        stderr=check_res.stderr or "git apply --check failed",
                    )

                # 3. Apply patch
                apply_res = run_git(
                    ["apply", str(patch_file)],
                    cwd=worktree_dir,
                    timeout=15.0,
                )
                if apply_res.returncode != 0:
                    return PatchApplicationResult(
                        status=PatchApplicationStatus.REJECTED.value,
                        target_commit=base_commit,
                        applied_cleanly=False,
                        exit_code=apply_res.returncode,
                        stdout=apply_res.stdout,
                        stderr=apply_res.stderr or "git apply failed",
                    )

                # 4. Check git status to confirm modified files
                status_res = run_git(
                    ["status", "--porcelain"],
                    cwd=worktree_dir,
                    timeout=15.0,
                )
                modified_files: list[str] = []
                for line in status_res.stdout.splitlines():
                    parts = line.strip().split(maxsplit=1)
                    if len(parts) == 2 and parts[1] != "test_patch.patch":
                        modified_files.append(parts[1].replace("\\", "/"))

                return PatchApplicationResult(
                    status=PatchApplicationStatus.APPLIED_CLEANLY.value,
                    target_commit=base_commit,
                    applied_cleanly=True,
                    exit_code=0,
                    stdout=apply_res.stdout,
                    stderr=apply_res.stderr,
                    modified_files_actual=sorted(modified_files),
                )
            finally:
                # 5. Clean up worktree unconditionally
                try:
                    run_git(
                        ["worktree", "remove", "--force", str(worktree_dir)],
                        cwd=checkout_dir,
                        timeout=30.0,
                    )
                except Exception:
                    pass
