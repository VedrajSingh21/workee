"""Unit tests for feature test models, serialization, and validation."""

import pytest
from pathlib import Path
from task_factory.feature_tests.models import (
    ExecutionPhase,
    FeatureTestManifest,
    TaskTestValidationResult,
    TestCaseDefinition,
    TestCategory,
    TestSuiteDefinition,
)
from task_factory.feature_tests.serialization import (
    serialize_fail_to_pass,
    serialize_generation_report,
    serialize_pass_to_pass,
    serialize_test_manifest,
    serialize_validation_report,
)
from task_factory.feature_tests.validator import FeatureTestValidator
from task_factory.specification.models import (
    Priority,
    Requirement,
    RequirementType,
    TaskSpecification,
)


def test_test_case_definition_serialization():
    case = TestCaseDefinition(
        test_id="test_foo",
        requirement_ids=["REQ-1"],
        criterion_ids=["CRIT-1"],
        edge_case_ids=["EDGE-1"],
        category=TestCategory.CORE_FUNCTIONALITY,
        description="Test description",
        rationale="Test rationale",
        expected_outcome="Success",
    )
    d = case.to_dict()
    assert d["test_id"] == "test_foo"
    assert d["category"] == "CORE_FUNCTIONALITY"
    restored = TestCaseDefinition.from_dict(d)
    assert restored == case


def test_test_suite_definition():
    suite = TestSuiteDefinition(
        task_id="task-1",
        repository="click",
        base_commit="934813e4",
        test_module_filename="test_foo.py",
        test_module_content="def test_foo(): pass",
        cases=[],
        checksum_sha256="abc123",
        covered_requirements=["REQ-1"],
        covered_criteria=["CRIT-1"],
        covered_edge_cases=[],
    )
    d = suite.to_dict()
    assert d["task_id"] == "task-1"
    assert d["total_cases"] == 0


def test_feature_test_validator_detects_missing_reqs():
    validator = FeatureTestValidator()
    spec = TaskSpecification(
        schema_version="1.0",
        task_id="task-test",
        title="Test Task",
        source_opportunity_id="HYP_TEST",
        repository="click",
        base_commit="934813e4",
        summary="Summary",
        problem_statement="Problem",
        current_limitation="Limit",
        expected_behavior="Behavior",
        scope_boundary={"in_scope": [], "relevant_modules": [], "extension_points": [], "compatibility_requirements": [], "explicit_non_goals": []},
        requirements=[
            Requirement(
                requirement_id="REQ-MANDATORY",
                requirement_type=RequirementType.FUNCTIONAL,
                priority=Priority.P0_CORE,
                description="Mandatory requirement",
                observable_outcome="Outcome",
                evidence_reference="ref",
            )
        ],
        acceptance_criteria=[],
        edge_cases=[],
        risk_review={"scope_risk": "", "technical_risk": "", "compatibility_risk": "", "specification_uncertainty": "", "unresolved_questions": [], "review_flags": []},
        evidence={"source_opportunity_id": "", "baseline_commit": "", "source_evidence": [], "test_evidence": [], "novelty_evidence": "", "confidence_notes": "", "evidence_limitations": []},
        distinctness={"classification": "DISTINCT", "distinguishable_from": [], "rationale": ""},
        status="DRAFT",
    )

    suite = TestSuiteDefinition(
        task_id="task-test",
        repository="click",
        base_commit="934813e4",
        test_module_filename="test_sample.py",
        test_module_content="def test_sample(): pass",
        cases=[
            TestCaseDefinition(
                test_id="test_sample",
                requirement_ids=["REQ-OTHER"],
                criterion_ids=[],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="desc",
                rationale="rat",
                expected_outcome="outcome",
            )
        ],
        checksum_sha256="abc",
        covered_requirements=["REQ-OTHER"],
        covered_criteria=[],
        covered_edge_cases=[],
    )

    issues = validator.validate_suite(suite, spec)
    assert len(issues) == 1
    assert "Missing test coverage for mandatory requirements" in issues[0]


def test_feature_test_validator_anti_leakage():
    validator = FeatureTestValidator()
    spec = TaskSpecification(
        schema_version="1.0",
        task_id="task-test",
        title="Test Task",
        source_opportunity_id="HYP_TEST",
        repository="click",
        base_commit="934813e4",
        summary="Summary",
        problem_statement="Problem",
        current_limitation="Limit",
        expected_behavior="Behavior",
        scope_boundary={"in_scope": [], "relevant_modules": [], "extension_points": [], "compatibility_requirements": [], "explicit_non_goals": []},
        requirements=[],
        acceptance_criteria=[],
        edge_cases=[],
        risk_review={"scope_risk": "", "technical_risk": "", "compatibility_risk": "", "specification_uncertainty": "", "unresolved_questions": [], "review_flags": []},
        evidence={"source_opportunity_id": "", "baseline_commit": "", "source_evidence": [], "test_evidence": [], "novelty_evidence": "", "confidence_notes": "", "evidence_limitations": []},
        distinctness={"classification": "DISTINCT", "distinguishable_from": [], "rationale": ""},
        status="DRAFT",
    )

    suite = TestSuiteDefinition(
        task_id="task-test",
        repository="click",
        base_commit="934813e4",
        test_module_filename="test_sample.py",
        test_module_content="from task_factory.solutions.click_adapter import ClickSolutionAdapter",
        cases=[
            TestCaseDefinition(
                test_id="test_sample",
                requirement_ids=["REQ-1"],
                criterion_ids=[],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="desc",
                rationale="rat",
                expected_outcome="outcome",
            )
        ],
        checksum_sha256="abc",
        covered_requirements=["REQ-1"],
        covered_criteria=[],
        covered_edge_cases=[],
    )

    issues = validator.validate_suite(suite, spec)
    assert any("Anti-leakage violation" in issue for issue in issues)
