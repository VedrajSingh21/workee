"""
Data models and schemas for Phase 5D Task Specification Generator.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class SpecificationStatus(str, Enum):
    """Conservative status lifecycle for generated blueprints."""
    DRAFT = "DRAFT"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    BLOCKED = "BLOCKED"


class RequirementType(str, Enum):
    """Taxonomy of specification requirements."""
    FUNCTIONAL = "FUNCTIONAL"
    INTERFACE = "INTERFACE"
    BEHAVIORAL = "BEHAVIORAL"
    COMPATIBILITY = "COMPATIBILITY"
    ERROR_HANDLING = "ERROR_HANDLING"


class Priority(str, Enum):
    """Requirement priority levels."""
    P0_CORE = "P0_CORE"
    P1_IMPORTANT = "P1_IMPORTANT"
    P2_COMPREHENSIVE = "P2_COMPREHENSIVE"


class DistinctnessClassification(str, Enum):
    """Classification of specification distinctness against baseline and existing tasks."""
    DISTINCT = "DISTINCT"
    POTENTIAL_OVERLAP = "POTENTIAL_OVERLAP"
    DUPLICATE = "DUPLICATE"
    TRIVIAL = "TRIVIAL"
    NEEDS_MANUAL_REVIEW = "NEEDS_MANUAL_REVIEW"


@dataclass(frozen=True)
class Requirement:
    requirement_id: str
    description: str
    requirement_type: str
    priority: str
    observable_outcome: str
    evidence_reference: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Requirement:
        return cls(**data)


@dataclass(frozen=True)
class AcceptanceCriterion:
    criterion_id: str
    description: str
    traceable_requirement_ids: list[str]
    observable_behavior: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AcceptanceCriterion:
        return cls(**data)


@dataclass(frozen=True)
class EdgeCase:
    edge_case_id: str
    category: str
    description: str
    expected_handling: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EdgeCase:
        return cls(**data)


@dataclass(frozen=True)
class ScopeBoundary:
    in_scope: list[str]
    explicit_non_goals: list[str]
    relevant_modules: list[str]
    extension_points: list[str]
    compatibility_requirements: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ScopeBoundary:
        return cls(**data)


@dataclass(frozen=True)
class EvidenceProvenance:
    baseline_commit: str
    source_opportunity_id: str
    source_evidence: list[dict[str, Any]]
    test_evidence: list[dict[str, Any]]
    novelty_evidence: str
    evidence_limitations: list[str]
    confidence_notes: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EvidenceProvenance:
        return cls(**data)


@dataclass(frozen=True)
class RiskReview:
    technical_risk: str
    scope_risk: str
    compatibility_risk: str
    specification_uncertainty: str
    review_flags: list[str]
    unresolved_questions: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RiskReview:
        return cls(**data)


@dataclass(frozen=True)
class TaskDistinctness:
    classification: str
    distinguishable_from: list[str]
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskDistinctness:
        return cls(**data)


@dataclass(frozen=True)
class TaskSpecification:
    schema_version: str
    task_id: str
    source_opportunity_id: str
    repository: str
    base_commit: str
    title: str
    status: str
    summary: str
    problem_statement: str
    current_limitation: str
    expected_behavior: str
    requirements: list[Requirement]
    acceptance_criteria: list[AcceptanceCriterion]
    edge_cases: list[EdgeCase]
    scope_boundary: ScopeBoundary
    evidence: EvidenceProvenance
    risk_review: RiskReview
    distinctness: TaskDistinctness

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "task_id": self.task_id,
            "source_opportunity_id": self.source_opportunity_id,
            "repository": self.repository,
            "base_commit": self.base_commit,
            "title": self.title,
            "status": self.status,
            "summary": self.summary,
            "problem_statement": self.problem_statement,
            "current_limitation": self.current_limitation,
            "expected_behavior": self.expected_behavior,
            "requirements": [r.to_dict() for r in self.requirements],
            "acceptance_criteria": [ac.to_dict() for ac in self.acceptance_criteria],
            "edge_cases": [ec.to_dict() for ec in self.edge_cases],
            "scope_boundary": self.scope_boundary.to_dict(),
            "evidence": self.evidence.to_dict(),
            "risk_review": self.risk_review.to_dict(),
            "distinctness": self.distinctness.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskSpecification:
        return cls(
            schema_version=data["schema_version"],
            task_id=data["task_id"],
            source_opportunity_id=data["source_opportunity_id"],
            repository=data["repository"],
            base_commit=data["base_commit"],
            title=data["title"],
            status=data["status"],
            summary=data["summary"],
            problem_statement=data["problem_statement"],
            current_limitation=data["current_limitation"],
            expected_behavior=data["expected_behavior"],
            requirements=[Requirement.from_dict(r) for r in data["requirements"]],
            acceptance_criteria=[AcceptanceCriterion.from_dict(ac) for ac in data["acceptance_criteria"]],
            edge_cases=[EdgeCase.from_dict(ec) for ec in data["edge_cases"]],
            scope_boundary=ScopeBoundary.from_dict(data["scope_boundary"]),
            evidence=EvidenceProvenance.from_dict(data["evidence"]),
            risk_review=RiskReview.from_dict(data["risk_review"]),
            distinctness=TaskDistinctness.from_dict(data["distinctness"]),
        )


@dataclass(frozen=True)
class TaskSpecificationReport:
    report_schema_version: str
    specification_engine_version: str
    repository_id: str
    commit_sha: str
    total_opportunities_evaluated: int
    specifications_generated_count: int
    specifications: list[TaskSpecification]
    distinctness_summary: dict[str, int]
    rejected_or_blocked_opportunities: list[dict[str, Any]]
    review_summary: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_schema_version": self.report_schema_version,
            "specification_engine_version": self.specification_engine_version,
            "repository_id": self.repository_id,
            "commit_sha": self.commit_sha,
            "total_opportunities_evaluated": self.total_opportunities_evaluated,
            "specifications_generated_count": self.specifications_generated_count,
            "specifications": [spec.to_dict() for spec in self.specifications],
            "distinctness_summary": self.distinctness_summary,
            "rejected_or_blocked_opportunities": self.rejected_or_blocked_opportunities,
            "review_summary": self.review_summary,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TaskSpecificationReport:
        return cls(
            report_schema_version=data["report_schema_version"],
            specification_engine_version=data["specification_engine_version"],
            repository_id=data["repository_id"],
            commit_sha=data["commit_sha"],
            total_opportunities_evaluated=data["total_opportunities_evaluated"],
            specifications_generated_count=data["specifications_generated_count"],
            specifications=[TaskSpecification.from_dict(s) for s in data["specifications"]],
            distinctness_summary=data["distinctness_summary"],
            rejected_or_blocked_opportunities=data["rejected_or_blocked_opportunities"],
            review_summary=data["review_summary"],
        )
