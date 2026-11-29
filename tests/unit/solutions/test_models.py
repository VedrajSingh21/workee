"""
Unit tests for reference solution data models.
"""

from task_factory.solutions.models import (
    PatchApplicationResult,
    PatchApplicationStatus,
    SolutionMetadata,
    SolutionReport,
    SolutionStatus,
    SolutionValidationResult,
)


def test_patch_application_result_to_dict():
    res = PatchApplicationResult(
        status=PatchApplicationStatus.APPLIED_CLEANLY.value,
        target_commit="934813e4d421071a1b3db3973c02fe2721359a6e",
        applied_cleanly=True,
        exit_code=0,
        stdout="applied cleanly",
        stderr="",
        modified_files_actual=["src/click/core.py"],
    )
    d = res.to_dict()
    assert d["status"] == "APPLIED_CLEANLY"
    assert d["applied_cleanly"] is True
    assert d["exit_code"] == 0
    assert d["modified_files_actual"] == ["src/click/core.py"]


def test_solution_metadata_to_dict():
    meta = SolutionMetadata(
        task_id="task-click-test-1234",
        source_opportunity_id="HYP_TEST",
        repository="click",
        base_commit="934813e4d421071a1b3db3973c02fe2721359a6e",
        specification_fingerprint="1234",
        adapter_name="click_solution_adapter",
        adapter_version="0.1.0",
        generator_version="0.1.0",
        status=SolutionStatus.VALIDATED.value,
        title="Test Title",
        summary="Test Summary",
        modified_files_expected=["src/click/core.py"],
        modified_files_actual=["src/click/core.py"],
        patch_checksum_sha256="a" * 64,
        patch_size_bytes=100,
        patch_line_count=10,
        review_flags=["TEST_FLAG"],
        unresolved_decisions=["DECISION_1"],
    )
    d = meta.to_dict()
    assert d["task_id"] == "task-click-test-1234"
    assert d["status"] == "VALIDATED"
    assert d["review_flags"] == ["TEST_FLAG"]


def test_solution_report_to_dict():
    report = SolutionReport(
        report_schema_version="1.0",
        engine_version="0.1.0",
        repository_id="click",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        total_specifications_evaluated=1,
        solutions_generated_count=1,
        solutions_validated_count=1,
        solutions=[],
        validation_results=[],
        summary={"total": 1},
    )
    d = report.to_dict()
    assert d["report_schema_version"] == "1.0"
    assert d["repository_id"] == "click"
    assert d["solutions_validated_count"] == 1
