"""
Discovery package exports.
"""

from task_factory.discovery.engine import DiscoveryEngine
from task_factory.discovery.models import (
    DiscoveryReport,
    DiscoverySignal,
    FeatureOpportunity,
    NoveltyVerdict,
    OpportunityStatus,
    RejectionReason,
    ScoreBreakdown,
    SourceEvidence,
)
from task_factory.discovery.novelty import NoveltyChecker
from task_factory.discovery.rules import CapabilityHypothesis, HypothesisRuleEngine
from task_factory.discovery.scoring import OpportunityScorer
from task_factory.discovery.serialization import (
    serialize_discovery_report,
    write_discovery_report_atomic,
)
from task_factory.discovery.signals import SignalExtractor

__all__ = [
    "DiscoveryEngine",
    "DiscoveryReport",
    "DiscoverySignal",
    "FeatureOpportunity",
    "NoveltyVerdict",
    "OpportunityStatus",
    "RejectionReason",
    "ScoreBreakdown",
    "SourceEvidence",
    "NoveltyChecker",
    "CapabilityHypothesis",
    "HypothesisRuleEngine",
    "OpportunityScorer",
    "SignalExtractor",
    "serialize_discovery_report",
    "write_discovery_report_atomic",
]
