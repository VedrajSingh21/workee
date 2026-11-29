"""
Reference Solution Generator orchestration engine.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from task_factory.errors import (
    SolutionValidationError,
    UnsupportedSolutionRepositoryError,
)
from task_factory.intake import RepositoryIntakeService
from task_factory.solutions.click_adapter import ClickSolutionAdapter
from task_factory.solutions.models import (
    SolutionMetadata,
    SolutionReport,
    SolutionStatus,
    SolutionValidationResult,
)
from task_factory.solutions.patch_builder import PatchBuilder
from task_factory.solutions.validator import (
    SolutionInputValidator,
    SolutionPatchValidator,
)

ENGINE_VERSION = "0.1.0"
REPORT_SCHEMA_VERSION = "1.0"


class ReferenceSolutionEngine:
    """
    Orchestrates the generation, isolated application verification,
    and metadata collection for reference implementation solutions.
    """

    def __init__(
        self,
        intake_service: RepositoryIntakeService | None = None,
        input_validator: SolutionInputValidator | None = None,
        patch_validator: SolutionPatchValidator | None = None,
        click_adapter: ClickSolutionAdapter | None = None,
    ):
        self.intake_service = intake_service or RepositoryIntakeService()
        self.input_validator = input_validator or SolutionInputValidator(self.intake_service)
        self.patch_validator = patch_validator or SolutionPatchValidator()
        self.click_adapter = click_adapter or ClickSolutionAdapter()

    def generate_solutions(
        self,
        spec_report: dict[str, Any],
        checkout_dir: Path,
        expected_repo_id: str = "click",
        expected_commit_sha: str | None = None,
    ) -> tuple[SolutionReport, dict[str, str]]:
        """
        Processes all task specifications in the specification report,
        generating unified patches and validating them in isolated checkouts.

        Returns: (SolutionReport, mapping of task_id -> patch_content)
        """
        resolved_checkout = Path(checkout_dir).resolve()

        # 1. Basic report verification
        if not isinstance(spec_report, dict):
            raise SolutionValidationError("Specification report must be a dictionary.")

        repo_id = spec_report.get("repository_id", expected_repo_id)
        if repo_id != "click":
            raise UnsupportedSolutionRepositoryError(
                f"Reference solution generator only supports 'click', got: '{repo_id}'."
            )

        commit_sha = spec_report.get("commit_sha", expected_commit_sha)
        if not commit_sha:
            raise SolutionValidationError("Specification report missing 'commit_sha'.")

        specs = spec_report.get("specifications")
        if not isinstance(specs, list):
            raise SolutionValidationError("Specification report 'specifications' must be a list.")

        # 2. Iterate through specifications
        solutions: list[SolutionMetadata] = []
        validation_results: list[SolutionValidationResult] = []
        patches: dict[str, str] = {}

        for spec in specs:
            task_id = spec.get("task_id", "")
            opp_id = spec.get("source_opportunity_id", "")
            title = spec.get("title", "")
            summary = spec.get("summary", "")

            # Validate input specification against checkout
            self.input_validator.validate_solution_input(
                task_spec=spec,
                checkout_dir=resolved_checkout,
                expected_repo_id=repo_id,
                expected_commit_sha=commit_sha,
            )

            # Generate solution patch from adapter
            patch_content, expected_files, review_flags, unresolved = self.click_adapter.generate_solution(
                task_spec=spec,
                checkout_dir=resolved_checkout,
            )

            # Normalize patch
            normalized_patch = PatchBuilder.normalize_patch(patch_content)
            patch_checksum = PatchBuilder.compute_sha256(normalized_patch)
            patch_bytes = len(normalized_patch.encode("utf-8"))
            patch_lines = len(normalized_patch.splitlines())

            # Validate patch in isolated worktree
            val_result = self.patch_validator.validate_patch(
                patch_content=normalized_patch,
                checkout_dir=resolved_checkout,
                base_commit=commit_sha,
                task_id=task_id,
            )

            # Status determination
            status = (
                SolutionStatus.VALIDATED.value
                if val_result.valid
                else SolutionStatus.FAILED.value
            )
            if spec.get("status") == "NEEDS_REVIEW" or unresolved:
                status = SolutionStatus.NEEDS_REVIEW.value

            metadata = SolutionMetadata(
                task_id=task_id,
                source_opportunity_id=opp_id,
                repository=repo_id,
                base_commit=commit_sha,
                specification_fingerprint=task_id.split("-")[-1] if "-" in task_id else "",
                adapter_name=self.click_adapter.adapter_name,
                adapter_version=self.click_adapter.adapter_version,
                generator_version=ENGINE_VERSION,
                status=status,
                title=title,
                summary=summary,
                modified_files_expected=expected_files,
                modified_files_actual=val_result.patch_application.modified_files_actual,
                patch_checksum_sha256=patch_checksum,
                patch_size_bytes=patch_bytes,
                patch_line_count=patch_lines,
                review_flags=review_flags,
                unresolved_decisions=unresolved,
            )

            solutions.append(metadata)
            validation_results.append(val_result)
            patches[task_id] = normalized_patch

        report = SolutionReport(
            report_schema_version=REPORT_SCHEMA_VERSION,
            engine_version=ENGINE_VERSION,
            repository_id=repo_id,
            commit_sha=commit_sha,
            total_specifications_evaluated=len(specs),
            solutions_generated_count=len(solutions),
            solutions_validated_count=sum(1 for v in validation_results if v.valid),
            solutions=solutions,
            validation_results=validation_results,
            summary={
                "all_validated": all(v.valid for v in validation_results),
                "total": len(solutions),
                "validated": sum(1 for v in validation_results if v.valid),
                "failed": sum(1 for v in validation_results if not v.valid),
            },
        )

        return report, patches
