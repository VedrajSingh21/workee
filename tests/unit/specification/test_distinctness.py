"""
Unit tests for distinctness analysis and duplicate prevention.
"""

from task_factory.specification.click_adapter import ClickSpecificationBuilder
from task_factory.specification.distinctness import DistinctnessAnalyzer
from task_factory.specification.models import (
    DistinctnessClassification,
    EvidenceProvenance,
    RiskReview,
    ScopeBoundary,
    TaskDistinctness,
    TaskSpecification,
)

CLICK_COMMIT = "934813e4d421071a1b3db3973c02fe2721359a6e"

DUMMY_EVIDENCE = EvidenceProvenance(
    baseline_commit=CLICK_COMMIT,
    source_opportunity_id="HYP_TEST",
    source_evidence=[],
    test_evidence=[],
    novelty_evidence="Test",
    evidence_limitations=[],
    confidence_notes="Test",
)

DUMMY_RISK = RiskReview(
    technical_risk="Low",
    scope_risk="Low",
    compatibility_risk="Low",
    specification_uncertainty="Low",
    review_flags=[],
    unresolved_questions=[],
)


def test_candidate_1_overlap_detected():
    analyzer = DistinctnessAnalyzer()
    spec = TaskSpecification(
        schema_version="1.0",
        task_id="task-test-mutex",
        source_opportunity_id="HYP_MUTUALLY_EXCLUSIVE",
        repository="click",
        base_commit=CLICK_COMMIT,
        title="Declarative Mutually Exclusive Options",
        status="DRAFT",
        summary="Mutual exclusion conflict options",
        problem_statement="Options conflict",
        current_limitation="None",
        expected_behavior="mutually_exclusive=['other']",
        requirements=[],
        acceptance_criteria=[],
        edge_cases=[],
        scope_boundary=ScopeBoundary(
            in_scope=["click.Option mutually_exclusive"],
            explicit_non_goals=[],
            relevant_modules=["src/click/core.py"],
            extension_points=["click.Option"],
            compatibility_requirements=[],
        ),
        evidence=DUMMY_EVIDENCE,
        risk_review=DUMMY_RISK,
        distinctness=TaskDistinctness("UNKNOWN", [], ""),
    )

    result = analyzer.analyze_distinctness(spec, [])
    assert result.classification == DistinctnessClassification.DUPLICATE.value
    assert "Candidate 1" in result.rationale


def test_pairwise_duplicate_detected():
    analyzer = DistinctnessAnalyzer()
    builder = ClickSpecificationBuilder()
    opp = {
        "opportunity_id": "HYP_OPTION_DEPENDENT",
        "title": "Dependent Options",
        "expected_user_behavior": "requires=['opt']",
    }
    spec1 = builder.build_specification(opp, CLICK_COMMIT)
    spec2 = builder.build_specification(opp, CLICK_COMMIT)

    result = analyzer.analyze_distinctness(spec1, [spec1, spec2])
    assert result.classification == DistinctnessClassification.DUPLICATE.value
    assert "Duplicate task specification" in result.rationale


def test_trivial_cosmetic_task_detected():
    analyzer = DistinctnessAnalyzer()
    spec = TaskSpecification(
        schema_version="1.0",
        task_id="task-trivial-alias",
        source_opportunity_id="HYP_ALIAS",
        repository="click",
        base_commit=CLICK_COMMIT,
        title="Single-Letter Shorthand Alias Kwarg in @click.command",
        status="DRAFT",
        summary="Add alias kwarg",
        problem_statement="Need alias",
        current_limitation="None",
        expected_behavior="alias='a'",
        requirements=[],  # 0 requirements -> trivial!
        acceptance_criteria=[],
        edge_cases=[],
        scope_boundary=ScopeBoundary(
            in_scope=["alias"],
            explicit_non_goals=[],
            relevant_modules=["src/click/core.py"],
            extension_points=["click.Command"],
            compatibility_requirements=[],
        ),
        evidence=DUMMY_EVIDENCE,
        risk_review=DUMMY_RISK,
        distinctness=TaskDistinctness("UNKNOWN", [], ""),
    )

    result = analyzer.analyze_distinctness(spec, [])
    assert result.classification == DistinctnessClassification.TRIVIAL.value
    assert "trivial alias" in result.rationale


def test_verified_distinct_opportunities():
    analyzer = DistinctnessAnalyzer()
    builder = ClickSpecificationBuilder()

    opp_dep = {"opportunity_id": "HYP_OPTION_DEPENDENT"}
    opp_depr = {"opportunity_id": "HYP_DEPRECATION_METADATA"}
    opp_fuzzy = {"opportunity_id": "HYP_GROUP_FUZZY_SUGGESTION"}

    spec_dep = builder.build_specification(opp_dep, CLICK_COMMIT)
    spec_depr = builder.build_specification(opp_depr, CLICK_COMMIT)
    spec_fuzzy = builder.build_specification(opp_fuzzy, CLICK_COMMIT)

    all_specs = [spec_dep, spec_depr, spec_fuzzy]

    r_dep = analyzer.analyze_distinctness(spec_dep, all_specs)
    r_depr = analyzer.analyze_distinctness(spec_depr, all_specs)
    r_fuzzy = analyzer.analyze_distinctness(spec_fuzzy, all_specs)

    assert r_dep.classification == DistinctnessClassification.DISTINCT.value
    assert r_depr.classification == DistinctnessClassification.DISTINCT.value
    assert r_fuzzy.classification == DistinctnessClassification.DISTINCT.value
