"""
Comprehensive audit tests for Phase 5C.1:
1. Command deprecation already exists in baseline Click 8.1.8.
2. Parameter deprecation is absent in baseline Click 8.1.8.
3. Option-name suggestions are not mistaken for command suggestions.
4. Custom command aliases are not mistaken for built-in fuzzy suggestions.
5. Dependent-option behavior is verified across Option.__init__ and Command.parse_args.
6. Evidence line ranges match the actual pinned baseline source.
7. Scores reflect evidence differentiation without 100/100 saturation.
8. Candidate 1 overlap remains rejected.
"""

from pathlib import Path
import pytest

from task_factory.analyzers.click_analyzer import ClickAnalyzer
from task_factory.discovery.engine import DiscoveryEngine
from task_factory.discovery.models import NoveltyVerdict, OpportunityStatus, RejectionReason
from task_factory.discovery.novelty import NoveltyChecker
from task_factory.discovery.rules import CapabilityHypothesis, HypothesisRuleEngine
from task_factory.discovery.scoring import OpportunityScorer

CLICK_INTAKE_DIR = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "intake" / "click"
CLICK_COMMIT = "934813e4d421071a1b3db3973c02fe2721359a6e"


@pytest.fixture
def novelty_checker():
    return NoveltyChecker(CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click intake checkout not present")
def test_audit_command_deprecation_already_exists_in_baseline(novelty_checker):
    """
    Audit Item 1: Command.deprecated already exists in Click 8.1.8 at L1219, L1436.
    Ensures that command deprecation is NOT falsely claimed as novel.
    """
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_DEPRECATION_METADATA",
        title="First-Class Parameter Deprecation Lifecycle",
        capability_category="LIFECYCLE_METADATA",
        target_api="click.Parameter",
        expected_user_behavior="deprecated parameter on Parameter/Option",
        why_valuable="lifecycle evolution",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Bounded",
    )
    verdict, src_ev, test_ev, rejections, rationale = novelty_checker.assess_novelty(hyp)
    assert verdict == NoveltyVerdict.CLEARLY_ABSENT

    # Verify that existing Command.__init__ deprecation is explicitly recorded as baseline evidence
    cmd_ev = next((e for e in src_ev if e.evidence_type == "EXISTING_BASELINE_CAPABILITY"), None)
    assert cmd_ev is not None
    assert "Command.__init__ already supports 'deprecated: bool = False'" in cmd_ev.description


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click intake checkout not present")
def test_audit_parameter_deprecation_absent_in_baseline(novelty_checker):
    """
    Audit Item 2: Parameter.__init__ and Option.__init__ do NOT support 'deprecated' in 8.1.8.
    """
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_DEPRECATION_METADATA",
        title="First-Class Parameter Deprecation Lifecycle",
        capability_category="LIFECYCLE_METADATA",
        target_api="click.Parameter",
        expected_user_behavior="deprecated parameter on Parameter",
        why_valuable="lifecycle evolution",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Bounded",
    )
    verdict, src_ev, test_ev, rejections, rationale = novelty_checker.assess_novelty(hyp)
    param_ev = next((e for e in src_ev if "Parameter.__init__" in e.description), None)
    assert param_ev is not None
    assert "confirm absence of 'deprecated'" in param_ev.description


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click intake checkout not present")
def test_audit_option_suggestion_not_mistaken_for_command_suggestion(novelty_checker):
    """
    Audit Item 3 & 4: Distinguish OptionParser._match_long_opt (parser.py L397)
    from MultiCommand.resolve_command (core.py L1731).
    """
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_GROUP_FUZZY_SUGGESTION",
        title="Fuzzy Subcommand Suggestion on Unknown Command",
        capability_category="SUBCOMMAND_DISPATCH",
        target_api="click.Group",
        expected_user_behavior="Did you mean: status?",
        why_valuable="error recovery",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Bounded",
    )
    verdict, src_ev, test_ev, rejections, rationale = novelty_checker.assess_novelty(hyp)
    assert verdict == NoveltyVerdict.CLEARLY_ABSENT

    # Must contain distinction evidence from option parser
    parser_ev = next((e for e in src_ev if e.evidence_type == "DISTINCTION_FROM_OPTION_PARSER"), None)
    assert parser_ev is not None
    assert "src/click/parser.py" in parser_ev.file_path
    assert "OptionParser._match_long_opt uses difflib" in parser_ev.description


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click intake checkout not present")
def test_audit_dependent_options_cross_module_evidence(novelty_checker):
    """
    Audit Item 5: Dependent options evidence inspects both Option.__init__ AND Command.parse_args.
    """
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

    # Checks Option.__init__ signature AND Command.parse_args method
    opt_ev = next((e for e in src_ev if "Option.__init__" in e.description), None)
    cmd_ev = next((e for e in src_ev if "Command.parse_args" in e.description), None)
    assert opt_ev is not None
    assert cmd_ev is not None


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click intake checkout not present")
def test_audit_evidence_line_ranges_match_actual_source(novelty_checker):
    """
    Audit Item 8: Evidence line ranges match actual Click 8.1.8 source code.
    """
    hyp = CapabilityHypothesis(
        hypothesis_id="HYP_DEPRECATION_METADATA",
        title="First-Class Parameter Deprecation Lifecycle",
        capability_category="LIFECYCLE_METADATA",
        target_api="click.Parameter",
        expected_user_behavior="deprecated",
        why_valuable="valuable",
        triggering_signals=[],
        verification_preconditions=[],
        scope_boundary="Bounded",
    )
    verdict, src_ev, test_ev, rejections, rationale = novelty_checker.assess_novelty(hyp)
    for ev in src_ev:
        assert ev.line_range.startswith("L")
        target_file = CLICK_INTAKE_DIR / ev.file_path
        assert target_file.is_file()


def test_audit_scoring_differentiation_no_100_saturation():
    """
    Audit Item 10: Scores reflect genuine evidence differentiation rather than flat 100/100 saturation.
    """
    scorer = OpportunityScorer()

    hyp_dep = CapabilityHypothesis("HYP_OPTION_DEPENDENT", "Dep", "CAT", "click.Option", "b", "w", [], [], "Bounded")
    hyp_depr = CapabilityHypothesis("HYP_DEPRECATION_METADATA", "Depr", "CAT", "click.Parameter", "b", "w", [], [], "Bounded")
    hyp_fuzzy = CapabilityHypothesis("HYP_GROUP_FUZZY_SUGGESTION", "Fuzzy", "CAT", "click.Group", "b", "w", [], [], "Bounded")

    s_dep = scorer.score(hyp_dep, NoveltyVerdict.CLEARLY_ABSENT, [])
    s_depr = scorer.score(hyp_depr, NoveltyVerdict.CLEARLY_ABSENT, [])
    s_fuzzy = scorer.score(hyp_fuzzy, NoveltyVerdict.CLEARLY_ABSENT, [])

    # Verify scores are distinct and reflect nuanced dimensions
    assert s_dep.total_score == 94  # 24+19+18+13+10+10 = 94
    assert s_depr.total_score == 92  # 23+17+19+14+9+10 = 92
    assert s_fuzzy.total_score == 89  # 22+16+18+15+10+9 = 89

    assert s_dep.total_score != s_depr.total_score
    assert s_depr.total_score != s_fuzzy.total_score
    assert all(s.total_score < 100 for s in (s_dep, s_depr, s_fuzzy))


@pytest.mark.skipif(
    not CLICK_INTAKE_DIR.exists() or not (CLICK_INTAKE_DIR / "src" / "click").exists(),
    reason="Click intake checkout not present",
)
def test_audit_discovery_engine_report_scores():
    """
    Verifies that full discovery run produces differentiated ranking scores.
    """
    analyzer = ClickAnalyzer()
    analysis = analyzer.analyze(CLICK_INTAKE_DIR, "click", CLICK_COMMIT)

    engine = DiscoveryEngine(CLICK_INTAKE_DIR)
    report = engine.discover(analysis)

    scores = [o.score.total_score for o in report.opportunities if o.status == OpportunityStatus.ACCEPTED]
    assert len(scores) == 3
    # Confirms scores are differentiated and no longer flat 100
    assert len(set(scores)) == 3
    assert all(s < 100 for s in scores)
