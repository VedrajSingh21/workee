"""
Task specification generator engine orchestrating validation, generation, and distinctness auditing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from task_factory.errors import SpecificationError, SpecificationValidationError
from task_factory.intake import RepositoryIntakeService
from task_factory.specification.click_adapter import ClickSpecificationBuilder
from task_factory.specification.distinctness import DistinctnessAnalyzer
from task_factory.specification.models import (
    SpecificationStatus,
    TaskSpecification,
    TaskSpecificationReport,
)
from task_factory.specification.validator import SpecificationInputValidator

SPECIFICATION_REPORT_SCHEMA_VERSION = "1.0"
SPECIFICATION_ENGINE_VERSION = "0.1.0"


class TaskSpecificationEngine:
    """
    Consumes validated Phase 5C feature discovery reports and generates
    structured, evidence-backed, reproducible coding task specifications.
    """

    def __init__(
        self,
        checkout_dir: Path,
        intake_service: RepositoryIntakeService | None = None,
    ):
        self.checkout_dir = Path(checkout_dir).resolve()
        self.intake_service = intake_service or RepositoryIntakeService()
        self.validator = SpecificationInputValidator(intake_service=self.intake_service)
        self.distinctness_analyzer = DistinctnessAnalyzer()
        self.click_builder = ClickSpecificationBuilder()

    def generate_from_report(
        self,
        report_input: dict[str, Any] | Path | str,
        expected_repo_id: str | None = None,
        expected_commit_sha: str | None = None,
    ) -> TaskSpecificationReport:
        # Load JSON if file path provided
        if isinstance(report_input, (str, Path)):
            report_path = Path(report_input)
            if not report_path.is_file():
                raise SpecificationError(f"Discovery report file not found: {report_path}")
            try:
                report_data = json.loads(report_path.read_text(encoding="utf-8"))
            except Exception as exc:
                raise SpecificationValidationError(f"Malformed discovery report JSON: {exc}") from exc
        elif isinstance(report_input, dict):
            report_data = report_input
        else:
            raise SpecificationValidationError(f"Invalid report input type: {type(report_input).__name__}")

        # 1. Validate complete input discovery artifact, checkout directory, and provenance
        self.validator.validate_discovery_report(
            report_data=report_data,
            checkout_dir=self.checkout_dir,
            expected_repo_id=expected_repo_id,
            expected_commit_sha=expected_commit_sha,
        )

        repo_id = report_data["repository_id"]
        commit_sha = report_data["commit_sha"]
        opportunities = report_data.get("opportunities", [])

        # 2. Process opportunities
        specifications: list[TaskSpecification] = []
        rejected_or_blocked: list[dict[str, Any]] = []

        # Only accepted opportunities can become specifications
        for opp in opportunities:
            opp_id = opp.get("opportunity_id", "UNKNOWN")
            status = opp.get("status")

            if status != "ACCEPTED":
                rejected_or_blocked.append({
                    "opportunity_id": opp_id,
                    "title": opp.get("title", ""),
                    "status": status,
                    "rejection_reasons": opp.get("rejection_reasons", []),
                    "detailed_rationale": opp.get("detailed_rejection_rationale"),
                })
                continue

            # Build initial specification via repository builder
            if repo_id == "click":
                spec = self.click_builder.build_specification(opp, commit_sha)
            else:
                raise SpecificationError(f"Unsupported repository '{repo_id}' for specification generation.")

            specifications.append(spec)

        # 3. Post-generation distinctness audit across all generated specifications
        audited_specifications: list[TaskSpecification] = []
        distinctness_counts: dict[str, int] = {}

        for spec in specifications:
            distinctness = self.distinctness_analyzer.analyze_distinctness(spec, specifications)

            # If overlap or duplicate detected, mark status conservatively as BLOCKED or NEEDS_REVIEW
            effective_status = spec.status
            if distinctness.classification in ("DUPLICATE", "POTENTIAL_OVERLAP"):
                effective_status = SpecificationStatus.BLOCKED.value
            elif distinctness.classification in ("TRIVIAL", "NEEDS_MANUAL_REVIEW"):
                effective_status = SpecificationStatus.NEEDS_REVIEW.value

            audited_spec = TaskSpecification(
                schema_version=spec.schema_version,
                task_id=spec.task_id,
                source_opportunity_id=spec.source_opportunity_id,
                repository=spec.repository,
                base_commit=spec.base_commit,
                title=spec.title,
                status=effective_status,
                summary=spec.summary,
                problem_statement=spec.problem_statement,
                current_limitation=spec.current_limitation,
                expected_behavior=spec.expected_behavior,
                requirements=spec.requirements,
                acceptance_criteria=spec.acceptance_criteria,
                edge_cases=spec.edge_cases,
                scope_boundary=spec.scope_boundary,
                evidence=spec.evidence,
                risk_review=spec.risk_review,
                distinctness=distinctness,
            )
            audited_specifications.append(audited_spec)

            classification = distinctness.classification
            distinctness_counts[classification] = distinctness_counts.get(classification, 0) + 1

        review_summary = {
            "total_specifications": len(audited_specifications),
            "status_counts": {
                status.value: sum(1 for s in audited_specifications if s.status == status.value)
                for status in SpecificationStatus
            },
            "all_preliminary_blueprints": True,
            "benchmark_ready": False,
        }

        return TaskSpecificationReport(
            report_schema_version=SPECIFICATION_REPORT_SCHEMA_VERSION,
            specification_engine_version=SPECIFICATION_ENGINE_VERSION,
            repository_id=repo_id,
            commit_sha=commit_sha,
            total_opportunities_evaluated=len(opportunities),
            specifications_generated_count=len(audited_specifications),
            specifications=audited_specifications,
            distinctness_summary=distinctness_counts,
            rejected_or_blocked_opportunities=rejected_or_blocked,
            review_summary=review_summary,
        )
