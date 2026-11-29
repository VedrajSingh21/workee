"""
Unit tests for the QualityValidationEngine orchestration logic.
"""

from pathlib import Path

from task_factory.validation.engine import QualityValidationEngine
from task_factory.validation.models import GateState


def test_discover_benchmark_tasks_excludes_smoke_test():
    engine = QualityValidationEngine(workspace_root=Path("."))
    tasks = engine.discover_benchmark_tasks()

    # Must find the 4 benchmark tasks and exclude harbor_smoke_test
    task_ids = [t.task_id for t in tasks]
    assert "harbor_smoke_test" not in task_ids
    assert "click_option_dependent" in task_ids
    assert "click_deprecation_metadata" in task_ids
    assert "click_group_fuzzy_suggestion" in task_ids
    assert "click_mutually_exclusive_options" in task_ids
    assert len(tasks) == 4


def test_discover_benchmark_tasks_with_filter():
    engine = QualityValidationEngine(workspace_root=Path("."))
    tasks = engine.discover_benchmark_tasks(task_filter="click_option_dependent")
    assert len(tasks) == 1
    assert tasks[0].task_id == "click_option_dependent"


def test_engine_validate_all_structure():
    engine = QualityValidationEngine(workspace_root=Path("."))
    report = engine.validate_all(
        task_filter="click_deprecation_metadata",
        options={"fast_baseline": True, "skip_baseline_regression": True},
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
