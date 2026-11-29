"""
Discovery engine orchestrator producing deterministic opportunity reports.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from task_factory.analyzers.models import AnalysisResult
from task_factory.discovery.models import (
    DiscoveryReport,
    FeatureOpportunity,
    NoveltyVerdict,
    OpportunityStatus,
    RejectionReason,
)
from task_factory.discovery.novelty import NoveltyChecker
from task_factory.discovery.rules import HypothesisRuleEngine
from task_factory.discovery.scoring import OpportunityScorer
from task_factory.discovery.signals import SignalExtractor
from task_factory.errors import TaskFactoryError

DISCOVERY_SCHEMA_VERSION = "1.0"
DISCOVERY_ENGINE_VERSION = "0.1.0"


class DiscoveryEngine:
    """
    Orchestrates AST signal extraction, capability hypothesis generation,
    baseline novelty verification, quality scoring, and deterministic opportunity reporting.
    """

    def __init__(self, checkout_dir: Path):
        self.checkout_dir = checkout_dir
        self.signal_extractor = SignalExtractor()
        self.rule_engine = HypothesisRuleEngine()
        self.novelty_checker = NoveltyChecker(checkout_dir)
        self.scorer = OpportunityScorer()

    def discover(self, analysis: AnalysisResult) -> DiscoveryReport:
        if analysis.repository.repository_id != "click":
            raise TaskFactoryError(
                f"Discovery engine for repository '{analysis.repository.repository_id}' is not yet implemented. "
                "Only 'click' (Python) is supported in Phase 5C."
            )

        # 1. Extract signals
        signals = self.signal_extractor.extract_signals(analysis)

        # 2. Generate hypotheses
        hypotheses = self.rule_engine.generate_hypotheses(signals)

        # 3. Assess novelty, evidence, distinctness, and acceptance for each hypothesis
        opportunities: list[FeatureOpportunity] = []
        counts: dict[str, int] = {
            OpportunityStatus.ACCEPTED.value: 0,
            OpportunityStatus.REJECTED.value: 0,
            OpportunityStatus.UNCERTAIN.value: 0,
            OpportunityStatus.REQUIRES_MANUAL_REVIEW.value: 0,
        }

        for hyp in hypotheses:
            verdict, src_ev, test_ev, rejections, detailed_rationale = self.novelty_checker.assess_novelty(hyp)
            score = self.scorer.score(hyp, verdict, rejections)

            # Determine acceptance status
            if rejections:
                status = OpportunityStatus.REJECTED
            elif verdict == NoveltyVerdict.CLEARLY_ABSENT:
                status = OpportunityStatus.ACCEPTED
            elif verdict == NoveltyVerdict.UNCERTAIN:
                status = OpportunityStatus.UNCERTAIN
            else:
                status = OpportunityStatus.REQUIRES_MANUAL_REVIEW

            counts[status.value] += 1

            opp = FeatureOpportunity(
                opportunity_id=hyp.hypothesis_id,
                title=hyp.title,
                capability_category=hyp.capability_category,
                target_api=hyp.target_api,
                status=status,
                novelty_verdict=verdict,
                score=score,
                expected_user_behavior=hyp.expected_user_behavior,
                why_valuable=hyp.why_valuable,
                source_evidence=src_ev,
                test_evidence=test_ev,
                rejection_reasons=rejections,
                detailed_rejection_rationale=detailed_rationale,
                distinguishable_from=["click_mutually_exclusive_options (Candidate 1)"],
                verification_preconditions=hyp.verification_preconditions,
            )
            opportunities.append(opp)

        # Deterministic sorting: ACCEPTED first (highest score descending), then REJECTED/UNCERTAIN by opportunity_id
        opportunities.sort(
            key=lambda o: (
                0 if o.status == OpportunityStatus.ACCEPTED else 1,
                -o.score.total_score,
                o.opportunity_id,
            )
        )

        return DiscoveryReport(
            schema_version=DISCOVERY_SCHEMA_VERSION,
            discovery_engine_version=DISCOVERY_ENGINE_VERSION,
            discovery_timestamp_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            repository_id=analysis.repository.repository_id,
            commit_sha=analysis.repository.commit_sha,
            total_signals_extracted=len(signals),
            total_hypotheses_evaluated=len(hypotheses),
            counts_by_status=counts,
            opportunities=opportunities,
        )
