"""
Unit tests for deterministic serialization and atomic file writing.
"""

from pathlib import Path
import pytest

from task_factory.errors import TaskFactoryError
from task_factory.specification.click_adapter import ClickSpecificationBuilder
from task_factory.specification.models import TaskSpecificationReport
from task_factory.specification.serialization import (
    serialize_task_specification_report,
    write_task_specification_report_atomic,
)

CLICK_COMMIT = "934813e4d421071a1b3db3973c02fe2721359a6e"


@pytest.fixture
def sample_report():
    builder = ClickSpecificationBuilder()
    spec = builder.build_specification({"opportunity_id": "HYP_OPTION_DEPENDENT"}, CLICK_COMMIT)
    return TaskSpecificationReport(
        report_schema_version="1.0",
        specification_engine_version="0.1.0",
        repository_id="click",
        commit_sha=CLICK_COMMIT,
        total_opportunities_evaluated=1,
        specifications_generated_count=1,
        specifications=[spec],
        distinctness_summary={"DISTINCT": 1},
        rejected_or_blocked_opportunities=[],
        review_summary={"total_specifications": 1},
    )


def test_deterministic_serialization(sample_report):
    s1 = serialize_task_specification_report(sample_report)
    s2 = serialize_task_specification_report(sample_report)
    assert s1 == s2
    assert "schema_version" in s1
    assert "task-click-" in s1


def test_prohibited_absolute_path_detected(sample_report):
    # Artificially inject a host path into problem statement
    corrupt_spec = ClickSpecificationBuilder().build_specification({"opportunity_id": "HYP_OPTION_DEPENDENT"}, CLICK_COMMIT)
    corrupt_data = corrupt_spec.to_dict()
    corrupt_data["problem_statement"] = "Leak C:/Users/someone/workspace on host"
    corrupt_report = TaskSpecificationReport.from_dict({
        **sample_report.to_dict(),
        "specifications": [corrupt_data],
    })

    with pytest.raises(TaskFactoryError, match="Prohibited absolute host path detected"):
        serialize_task_specification_report(corrupt_report)


def test_atomic_file_write_success(sample_report, tmp_path):
    dest = tmp_path / "task_specs.json"
    written = write_task_specification_report_atomic(dest, sample_report)
    assert written.is_file()
    assert dest.is_file()
    assert "task-click-" in dest.read_text(encoding="utf-8")


def test_atomic_file_write_overwrite_protection(sample_report, tmp_path):
    dest = tmp_path / "task_specs.json"
    write_task_specification_report_atomic(dest, sample_report)

    with pytest.raises(TaskFactoryError, match="already exists"):
        write_task_specification_report_atomic(dest, sample_report, overwrite=False)

    # With overwrite=True, succeeds
    write_task_specification_report_atomic(dest, sample_report, overwrite=True)
