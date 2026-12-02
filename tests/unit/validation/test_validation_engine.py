"""
Unit tests for the QualityValidationEngine orchestration logic.
"""

from pathlib import Path

from task_factory.validation.engine import QualityValidationEngine
from task_factory.validation.models import GateState


def test_discover_benchmark_tasks_excludes_smoke_test():
    engine = QualityValidationEngine(workspace_root=Path("."))
    tasks = engine.discover_benchmark_tasks()

    # Must find the 5 benchmark tasks and exclude harbor_smoke_test
    task_ids = [t.task_id for t in tasks]
    assert "harbor_smoke_test" not in task_ids
    assert "click_option_dependent" in task_ids
    assert "click_deprecation_metadata" in task_ids
    assert "click_group_fuzzy_suggestion" in task_ids
    assert "click_mutually_exclusive_options" in task_ids
    assert "click_duration_type" in task_ids
    assert len(tasks) == 5


def test_discover_benchmark_tasks_with_filter():
    engine = QualityValidationEngine(workspace_root=Path("."))
    tasks = engine.discover_benchmark_tasks(task_filter="click_option_dependent")
    assert len(tasks) == 1
    assert tasks[0].task_id == "click_option_dependent"


def test_engine_validate_all_structure():
    engine = QualityValidationEngine(workspace_root=Path("."))
    report = engine.validate_all(
        task_filter="click_deprecation_metadata",
        options={"fast_baseline": False, "skip_baseline_regression": False},
    )

    assert report.summary["total_tasks_evaluated"] == 1
    assert report.summary["passed_tasks_count"] == 1
    assert report.summary["failed_tasks_count"] == 0
    assert report.summary["overall_status"] == "ALL_PASSED"

    res = report.task_results[0]
    assert res.overall_state == GateState.PASS
    assert set(res.passed_mandatory_gates) == {"G0", "G1", "G2", "G5", "G6"}
    assert res.gate_results["G3"].state == GateState.NOT_RUN
    assert res.gate_results["G4"].state == GateState.NOT_RUN


def test_engine_fast_baseline_prevents_overall_pass():
    engine = QualityValidationEngine(workspace_root=Path("."))
    # Diagnostic fast-baseline marks G0 as SKIPPED, preventing overall PASS
    report = engine.validate_all(
        task_filter="click_deprecation_metadata",
        options={"fast_baseline": True, "skip_baseline_regression": False},
    )

    assert report.summary["total_tasks_evaluated"] == 1
    assert report.summary["passed_tasks_count"] == 0
    assert report.summary["failed_tasks_count"] == 1
    assert report.summary["overall_status"] == "VALIDATION_FAILED"

    res = report.task_results[0]
    assert res.overall_state == GateState.FAIL
    assert res.gate_results["G0"].state == GateState.SKIPPED
    assert res.gate_results["G0"].failure_classification.value == "DIAGNOSTIC_ONLY"
    assert "G0" in res.failed_mandatory_gates
    assert "G0" in res.skipped_gates


def test_engine_skipped_mandatory_gate_prevents_overall_pass():
    engine = QualityValidationEngine(workspace_root=Path("."))
    # When skip_baseline_regression is True, G0 is SKIPPED, preventing overall PASS
    report = engine.validate_all(
        task_filter="click_deprecation_metadata",
        options={"fast_baseline": True, "skip_baseline_regression": True},
    )

    assert report.summary["total_tasks_evaluated"] == 1
    assert report.summary["passed_tasks_count"] == 0
    assert report.summary["failed_tasks_count"] == 1
    assert report.summary["overall_status"] == "VALIDATION_FAILED"

    res = report.task_results[0]
    assert res.overall_state == GateState.FAIL
    assert "G0" in res.failed_mandatory_gates
    assert "G0" in res.skipped_gates


def test_engine_manifest_ast_test_counting():
    engine = QualityValidationEngine(workspace_root=Path("."))
    tasks = engine.discover_benchmark_tasks()
    task_map = {t.task_id: t for t in tasks}

    # AST top-level test counts across all 5 Click benchmark packages
    fuzzy_manifest = task_map["click_group_fuzzy_suggestion"]
    assert fuzzy_manifest.test_count == 8
    assert fuzzy_manifest.per_file_test_counts.get("test_fuzzy_suggestion.py") == 8

    # click_deprecation_metadata has 9
    dep_manifest = task_map["click_deprecation_metadata"]
    assert dep_manifest.test_count == 9
    assert dep_manifest.per_file_test_counts.get("test_deprecation_metadata.py") == 9

    # click_option_dependent has 15
    opt_manifest = task_map["click_option_dependent"]
    assert opt_manifest.test_count == 15

    # click_mutually_exclusive_options has 42
    mutex_manifest = task_map["click_mutually_exclusive_options"]
    assert mutex_manifest.test_count == 42

    # click_duration_type has 23
    dur_manifest = task_map["click_duration_type"]
    assert dur_manifest.test_count == 23
