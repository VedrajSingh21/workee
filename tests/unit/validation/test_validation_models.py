"""
Unit tests for validation orchestration models and state serialization.
"""

from task_factory.validation.models import (
    FailureClassification,
    GateResult,
    GateState,
    TaskPackageManifest,
    TaskValidationResult,
    ValidationReport,
)


def test_gate_result_serialization():
    res = GateResult(
        gate_id="G1",
        gate_name="NOP Validation",
        state=GateState.PASS,
        is_mandatory=True,
        execution_command="pytest tests/test_feature.py",
        start_time_utc="2026-11-29T00:00:00Z",
        end_time_utc="2026-11-29T00:00:01Z",
        duration_seconds=1.234,
        exit_code=1,
        failure_classification=FailureClassification.NONE,
        failure_message=None,
        metrics={"tests_failed": 2},
        stdout_summary="2 failed as expected",
        stderr_summary="",
        details={"key": "val"},
    )
    d = res.to_dict()
    assert d["gate_id"] == "G1"
    assert d["state"] == "PASS"
    assert d["is_mandatory"] is True
    assert d["duration_seconds"] == 1.234

    restored = GateResult.from_dict(d)
    assert restored.gate_id == "G1"
    assert restored.state == GateState.PASS
    assert restored.metrics["tests_failed"] == 2


def test_task_package_manifest_serialization():
    manifest = TaskPackageManifest(
        task_id="click_option_dependent",
        task_dir="tasks/click_option_dependent",
        task_name="click/option-dependent",
        schema_version="1.4",
        base_commit="934813e4d421071a1b3db3973c02fe2721359a6e",
        package_hash="abcdef123456",
        patch_hash="patch123456",
        test_hash="test123456",
        instruction_word_count=484,
        test_count=12,
    )
    d = manifest.to_dict()
    assert d["task_id"] == "click_option_dependent"
    assert d["test_count"] == 12

    restored = TaskPackageManifest.from_dict(d)
    assert restored.task_name == "click/option-dependent"
    assert restored.instruction_word_count == 484


def test_task_validation_result_and_report_serialization():
    manifest = TaskPackageManifest(
        task_id="click_test",
        task_dir="tasks/click_test",
        task_name="click/test",
        schema_version="1.4",
        base_commit="934813e4d421071a1b3db3973c02fe2721359a6e",
        package_hash="pkg123",
        patch_hash="pat123",
        test_hash="tst123",
        instruction_word_count=100,
        test_count=5,
    )
    gate_res = GateResult(
        gate_id="G0",
        gate_name="Baseline Integrity",
        state=GateState.PASS,
        is_mandatory=True,
        execution_command="verify",
        start_time_utc="2026-11-29T00:00:00Z",
        end_time_utc="2026-11-29T00:00:01Z",
        duration_seconds=0.5,
    )
    task_res = TaskValidationResult(
        task_manifest=manifest,
        overall_state=GateState.PASS,
        gate_results={"G0": gate_res},
        passed_mandatory_gates=["G0"],
        failed_mandatory_gates=[],
        blocked_gates=[],
        skipped_gates=[],
    )
    report = ValidationReport(
        report_id="val_123",
        timestamp_utc="2026-11-29T00:00:00Z",
        engine_version="1.0.0",
        harbor_version="0.25.0",
        environment={"python": "3.12"},
        task_results=[task_res],
        summary={"total": 1, "passed": 1, "failed": 0},
    )

    d = report.to_dict()
    assert d["report_id"] == "val_123"
    assert d["task_results"][0]["overall_state"] == "PASS"

    restored = ValidationReport.from_dict(d)
    assert restored.report_id == "val_123"
    assert len(restored.task_results) == 1
    assert restored.task_results[0].task_manifest.task_id == "click_test"
