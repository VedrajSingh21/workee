"""
Unit tests for Discovery Engine data models.
"""

from task_factory.analyzers.models import SourceLocation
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


def test_discovery_models_to_dict():
    loc = SourceLocation("src/click/core.py", 10, 20, 0, 10)
    sig = DiscoverySignal(
        signal_id="SIG_1",
        signal_type="EXTENSION_POINT",
        source_symbol="click.Option",
        target_class_or_function="click.core.Option",
        source_location=loc,
        supporting_facts=["Fact 1"],
        analyzer_provenance="analyzer v1.0",
    )
    sig_d = sig.to_dict()
    assert sig_d["signal_id"] == "SIG_1"
    assert sig_d["source_location"]["file_path"] == "src/click/core.py"

    ev = SourceEvidence("AST_DEF", "src/click/core.py", "L10-L20", "Test evidence")
    ev_d = ev.to_dict()
    assert ev_d["evidence_type"] == "AST_DEF"

    score = ScoreBreakdown(25, 20, 20, 15, 10, 10, "Perfect score")
    assert score.total_score == 100
    score_d = score.to_dict()
    assert score_d["total_score"] == 100

    opp = FeatureOpportunity(
        opportunity_id="OPP_1",
        title="Dependent Options",
        capability_category="OPTION_VALIDATION",
        target_api="click.Option",
        status=OpportunityStatus.ACCEPTED,
        novelty_verdict=NoveltyVerdict.CLEARLY_ABSENT,
        score=score,
        expected_user_behavior="requires=['other']",
        why_valuable="Coupled flags",
        source_evidence=[ev],
        test_evidence=[],
        rejection_reasons=[],
    )
    opp_d = opp.to_dict()
    assert opp_d["status"] == "ACCEPTED"
    assert opp_d["novelty_verdict"] == "CLEARLY_ABSENT"

    report = DiscoveryReport(
        schema_version="1.0",
        discovery_engine_version="0.1.0",
        discovery_timestamp_utc="2026-11-28T16:00:00Z",
        repository_id="click",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        total_signals_extracted=1,
        total_hypotheses_evaluated=1,
        counts_by_status={"ACCEPTED": 1},
        opportunities=[opp],
    )
    rep_d = report.to_dict()
    assert rep_d["repository_id"] == "click"
    assert rep_d["counts_by_status"]["ACCEPTED"] == 1
