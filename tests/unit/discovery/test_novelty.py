"""
Unit tests for NoveltyChecker and distinctness rules.
"""

from pathlib import Path
import pytest

from task_factory.discovery.models import NoveltyVerdict, RejectionReason
from task_factory.discovery.novelty import NoveltyChecker
from task_factory.discovery.rules import CapabilityHypothesis

CLICK_INTAKE_DIR = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "intake" / "click"


@pytest.fixture
def novelty_checker():
    return NoveltyChecker(CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click intake checkout not present")
def test_candidate_1_overlap_rejection(novelty_checker):
    """Mutually exclusive options hypothesis is rejected with CANDIDATE_1_OVERLAP."""
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_MUTUALLY_EXCLUSIVE",
        title="Declarative Mutually Exclusive Options",
        capability_category="OPTION_VALIDATION",
        target_api="click.Option",
        expected_user_behavior="mutually_exclusive=['opt']",
        why_valuable="conflict handling",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Overlaps with Candidate 1",
    )
    verdict, src_ev, test_ev, rejections, rationale = novelty_checker.assess_novelty(hyp)
    assert RejectionReason.CANDIDATE_1_OVERLAP in rejections
    assert "click_mutually_exclusive_options" in rationale


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click intake checkout not present")
def test_already_implemented_feature_rejection(novelty_checker):
    """Negatable flag syntax is rejected as ALREADY_IMPLEMENTED because Click supports slash notation."""
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_OPTION_NEGATABLE",
        title="Dual-State Negatable Flags with Suffix Support",
        capability_category="OPTION_DECLARATION",
        target_api="click.Option",
        expected_user_behavior="--with-x/--without-x",
        why_valuable="flags",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Bounded",
    )
    verdict, src_ev, test_ev, rejections, rationale = novelty_checker.assess_novelty(hyp)
    assert verdict == NoveltyVerdict.PARTIALLY_IMPLEMENTED
    assert RejectionReason.ALREADY_IMPLEMENTED in rejections
    assert "slash" in rationale


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click intake checkout not present")
def test_unbounded_scope_rejection(novelty_checker):
    """Full async runtime rewrite is rejected with UNBOUNDED_IMPLEMENTATION."""
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_UNBOUNDED_ASYNC_RUNTIME",
        title="Full Coroutine Event Loop Integration for All Callbacks",
        capability_category="RUNTIME_ARCHITECTURE",
        target_api="click.Command",
        expected_user_behavior="async def callbacks",
        why_valuable="async",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Unbounded",
    )
    verdict, src_ev, test_ev, rejections, rationale = novelty_checker.assess_novelty(hyp)
    assert verdict == NoveltyVerdict.UNCERTAIN
    assert RejectionReason.UNBOUNDED_IMPLEMENTATION in rejections
    assert RejectionReason.OUT_OF_SCOPE in rejections


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click intake checkout not present")
def test_non_substantive_cosmetic_rejection(novelty_checker):
    """Trivial alias keyword argument is rejected as NOT_SUBSTANTIVE."""
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_COSMETIC_COMMAND_ALIASES",
        title="Single-Letter Shorthand Alias Kwarg in @click.command",
        capability_category="COSMETIC_DECORATOR",
        target_api="click.command",
        expected_user_behavior="alias='c'",
        why_valuable="shorthand",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Trivial",
    )
    verdict, src_ev, test_ev, rejections, rationale = novelty_checker.assess_novelty(hyp)
    assert RejectionReason.NOT_SUBSTANTIVE in rejections


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click intake checkout not present")
def test_clearly_absent_substantive_opportunity(novelty_checker):
    """Dependent options hypothesis is verified as CLEARLY_ABSENT from baseline with zero rejections."""
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_OPTION_DEPENDENT",
        title="Declarative Dependent Options (requires)",
        capability_category="OPTION_VALIDATION",
        target_api="click.Option",
        expected_user_behavior="requires=['opt']",
        why_valuable="dependencies",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Bounded",
    )
    verdict, src_ev, test_ev, rejections, rationale = novelty_checker.assess_novelty(hyp)
    assert verdict == NoveltyVerdict.CLEARLY_ABSENT
    assert len(rejections) == 0
    assert len(src_ev) > 0
    assert "Option.__init__ parameters" in src_ev[0].description
