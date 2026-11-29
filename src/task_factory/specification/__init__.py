"""
Phase 5D Task Specification Generator package.
"""

from task_factory.specification.generator import (
    SPECIFICATION_ENGINE_VERSION,
    SPECIFICATION_REPORT_SCHEMA_VERSION,
    TaskSpecificationEngine,
)
from task_factory.specification.models import (
    AcceptanceCriterion,
    DistinctnessClassification,
    EdgeCase,
    EvidenceProvenance,
    Priority,
    Requirement,
    RequirementType,
    RiskReview,
    ScopeBoundary,
    SpecificationStatus,
    TaskDistinctness,
    TaskSpecification,
    TaskSpecificationReport,
)
from task_factory.specification.serialization import (
    serialize_task_specification_report,
    write_task_specification_report_atomic,
)

__all__ = [
    "AcceptanceCriterion",
    "DistinctnessClassification",
    "EdgeCase",
    "EvidenceProvenance",
    "Priority",
    "Requirement",
    "RequirementType",
    "RiskReview",
    "ScopeBoundary",
    "SpecificationStatus",
    "TaskDistinctness",
    "TaskSpecification",
    "TaskSpecificationEngine",
    "TaskSpecificationReport",
    "SPECIFICATION_ENGINE_VERSION",
    "SPECIFICATION_REPORT_SCHEMA_VERSION",
    "serialize_task_specification_report",
    "write_task_specification_report_atomic",
]
