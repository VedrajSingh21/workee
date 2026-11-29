"""
Domain models for Feature Opportunity Discovery Engine.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from task_factory.analyzers.models import SourceLocation


class OpportunityStatus(str, Enum):
    """Evaluation status of an opportunity."""

    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    UNCERTAIN = "UNCERTAIN"
    REQUIRES_MANUAL_REVIEW = "REQUIRES_MANUAL_REVIEW"


class RejectionReason(str, Enum):
    """Explicit rationale for rejection or non-acceptance."""

    ALREADY_IMPLEMENTED = "ALREADY_IMPLEMENTED"
    DUPLICATE_CAPABILITY = "DUPLICATE_CAPABILITY"
    INSUFFICIENT_SOURCE_EVIDENCE = "INSUFFICIENT_SOURCE_EVIDENCE"
    INSUFFICIENT_NOVELTY_EVIDENCE = "INSUFFICIENT_NOVELTY_EVIDENCE"
    NOT_SUBSTANTIVE = "NOT_SUBSTANTIVE"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"
    UNBOUNDED_IMPLEMENTATION = "UNBOUNDED_IMPLEMENTATION"
    CANDIDATE_1_OVERLAP = "CANDIDATE_1_OVERLAP"


class NoveltyVerdict(str, Enum):
    """Verdict of baseline codebase novelty check."""

    CLEARLY_ABSENT = "CLEARLY_ABSENT"
    ALREADY_IMPLEMENTED = "ALREADY_IMPLEMENTED"
    PARTIALLY_IMPLEMENTED = "PARTIALLY_IMPLEMENTED"
    UNCERTAIN = "UNCERTAIN"


@dataclass(frozen=True)
class DiscoverySignal:
    """An architectural capability signal extracted deterministically from AST structures."""

    signal_id: str
    signal_type: str  # EXTENSION_SURFACE, PARAMETER_DECLARATION, CALLBACK_HOOK, etc.
    source_symbol: str
    target_class_or_function: str
    source_location: SourceLocation
    supporting_facts: list[str]
    analyzer_provenance: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal_id": self.signal_id,
            "signal_type": self.signal_type,
            "source_symbol": self.source_symbol,
            "target_class_or_function": self.target_class_or_function,
            "source_location": self.source_location.to_dict(),
            "supporting_facts": list(self.supporting_facts),
            "analyzer_provenance": self.analyzer_provenance,
        }


@dataclass(frozen=True)
class SourceEvidence:
    """Concrete source or test citation supporting an opportunity or novelty verdict."""

    evidence_type: str  # SOURCE_DEF, TEST_SUITE, PARAMETER_LIST, MISSING_AST_PARAM, etc.
    file_path: str
    line_range: str  # e.g. "L2515-L2631"
    description: str
    raw_excerpt: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ScoreBreakdown:
    """
    Transparent 0-100 scoring model across 6 dimensions.
    Acts as a ranking aid, NOT a probability of correctness.
    """

    novelty_evidence: int  # 0-25
    behavioral_significance: int  # 0-20
    evidence_completeness: int  # 0-20
    implementation_boundedness: int  # 0-15
    testability: int  # 0-10
    api_integration_clarity: int  # 0-10
    explanation: str

    @property
    def total_score(self) -> int:
        return (
            self.novelty_evidence
            + self.behavioral_significance
            + self.evidence_completeness
            + self.implementation_boundedness
            + self.testability
            + self.api_integration_clarity
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_score": self.total_score,
            "novelty_evidence": self.novelty_evidence,
            "behavioral_significance": self.behavioral_significance,
            "evidence_completeness": self.evidence_completeness,
            "implementation_boundedness": self.implementation_boundedness,
            "testability": self.testability,
            "api_integration_clarity": self.api_integration_clarity,
            "explanation": self.explanation,
        }


@dataclass(frozen=True)
class FeatureOpportunity:
    """Structured feature development capability candidate."""

    opportunity_id: str
    title: str
    capability_category: str
    target_api: str
    status: OpportunityStatus
    novelty_verdict: NoveltyVerdict
    score: ScoreBreakdown
    expected_user_behavior: str
    why_valuable: str
    source_evidence: list[SourceEvidence]
    test_evidence: list[SourceEvidence]
    rejection_reasons: list[RejectionReason] = field(default_factory=list)
    detailed_rejection_rationale: str | None = None
    distinguishable_from: list[str] = field(default_factory=list)
    verification_preconditions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "opportunity_id": self.opportunity_id,
            "title": self.title,
            "capability_category": self.capability_category,
            "target_api": self.target_api,
            "status": self.status.value,
            "novelty_verdict": self.novelty_verdict.value,
            "score": self.score.to_dict(),
            "expected_user_behavior": self.expected_user_behavior,
            "why_valuable": self.why_valuable,
            "source_evidence": [e.to_dict() for e in self.source_evidence],
            "test_evidence": [e.to_dict() for e in self.test_evidence],
            "rejection_reasons": [r.value for r in self.rejection_reasons],
            "detailed_rejection_rationale": self.detailed_rejection_rationale,
            "distinguishable_from": list(self.distinguishable_from),
            "verification_preconditions": list(self.verification_preconditions),
        }


@dataclass(frozen=True)
class DiscoveryReport:
    """Complete, deterministic serializable deliverable of the Discovery Engine."""

    schema_version: str
    discovery_engine_version: str
    discovery_timestamp_utc: str
    repository_id: str
    commit_sha: str
    total_signals_extracted: int
    total_hypotheses_evaluated: int
    counts_by_status: dict[str, int]
    opportunities: list[FeatureOpportunity]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "discovery_engine_version": self.discovery_engine_version,
            "discovery_timestamp_utc": self.discovery_timestamp_utc,
            "repository_id": self.repository_id,
            "commit_sha": self.commit_sha,
            "total_signals_extracted": self.total_signals_extracted,
            "total_hypotheses_evaluated": self.total_hypotheses_evaluated,
            "counts_by_status": dict(self.counts_by_status),
            "opportunities": [o.to_dict() for o in self.opportunities],
        }
