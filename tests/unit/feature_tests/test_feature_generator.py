"""Unit tests for Click test adapter and test generator."""

import pytest
from pathlib import Path
from task_factory.feature_tests.click_adapter import ClickTestAdapter
from task_factory.feature_tests.generator import FeatureTestGenerator
from task_factory.specification.models import TaskSpecification

SPECS_FILE = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "task_specs" / "click" / "934813e4d421071a1b3db3973c02fe2721359a6e" / "task_specs.json"


def _make_dummy_spec(task_id: str) -> TaskSpecification:
    return TaskSpecification(
        schema_version="1.0",
        task_id=task_id,
        title="Sample Title",
        source_opportunity_id="HYP_SAMPLE",
        repository="click",
        base_commit="934813e4d421071a1b3db3973c02fe2721359a6e",
        summary="Sample Summary",
        problem_statement="Problem Statement",
        current_limitation="Limitation",
        expected_behavior="Expected Behavior",
        scope_boundary={"in_scope": [], "relevant_modules": [], "extension_points": [], "compatibility_requirements": [], "explicit_non_goals": []},
        requirements=[],
        acceptance_criteria=[],
        edge_cases=[],
        risk_review={"scope_risk": "", "technical_risk": "", "compatibility_risk": "", "specification_uncertainty": "", "unresolved_questions": [], "review_flags": []},
        evidence={"source_opportunity_id": "", "baseline_commit": "", "source_evidence": [], "test_evidence": [], "novelty_evidence": "", "confidence_notes": "", "evidence_limitations": []},
        distinctness={"classification": "DISTINCT", "distinguishable_from": [], "rationale": ""},
        status="DRAFT",
    )


def test_click_adapter_builds_all_three_suites():
    adapter = ClickTestAdapter()
    for task_id in [
        "task-click-option-dependent-0fb4e7ef9861",
        "task-click-deprecation-metadata-99fd28ca682c",
        "task-click-group-fuzzy-suggestion-df0b6a0a85a1",
    ]:
        spec = _make_dummy_spec(task_id)
        suite = adapter.build_test_suite(spec)
        assert suite.task_id == spec.task_id
        assert suite.repository == "click"
        assert len(suite.cases) > 0
        assert suite.checksum_sha256
        assert len(suite.test_module_content) > 100


def test_feature_test_generator_dispatch():
    generator = FeatureTestGenerator(workspace_root=Path.cwd())
    spec = _make_dummy_spec("task-click-option-dependent-0fb4e7ef9861")
    suite = generator.generate_suite_for_specification(spec)
    assert suite.task_id == spec.task_id
    assert len(suite.cases) == 12
