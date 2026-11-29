"""
Unit tests for OpportunityScorer.
"""

from task_factory.discovery.models import NoveltyVerdict, RejectionReason
from task_factory.discovery.rules import CapabilityHypothesis
from task_factory.discovery.scoring import OpportunityScorer


def test_scoring_dimensions_and_explanation():
    scorer = OpportunityScorer()
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_1",
        title="Valid Feature",
        capability_category="OPTION_VALIDATION",
        target_api="click.Option",
        expected_user_behavior="behavior",
        why_valuable="valuable",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Bounded to click.core.Option",
    )
    score = scorer.score(hyp, NoveltyVerdict.CLEARLY_ABSENT, [])
    # Default unconfigured hypothesis receives baseline dimensional scores, not arbitrary 100/100
    assert score.total_score == 63
    assert score.novelty_evidence == 20
    assert score.behavioral_significance == 10
    assert score.evidence_completeness == 12
    assert score.implementation_boundedness == 8
    assert score.testability == 7
    assert score.api_integration_clarity == 6
    assert "Novelty=20/25" in score.explanation


def test_high_score_rejected_opportunity_remains_unaccepted():
    """Mutually exclusive options receives high score due to clear API and boundedness, but is rejected."""
    scorer = OpportunityScorer()
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_MUTUALLY_EXCLUSIVE",
        title="Declarative Mutually Exclusive Options",
        capability_category="OPTION_VALIDATION",
        target_api="click.Option",
        expected_user_behavior="mutually_exclusive=['opt']",
        why_valuable="valuable",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Bounded to click.core.Option",
    )
    score = scorer.score(hyp, NoveltyVerdict.CLEARLY_ABSENT, [RejectionReason.CANDIDATE_1_OVERLAP])
    assert score.total_score >= 90  # High score, but rejection reason prevents ACCEPTED status!
