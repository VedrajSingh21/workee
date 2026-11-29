"""
Unit tests for solution serialization and atomic bundle emission.
"""

import json
from pathlib import Path
import pytest

from task_factory.errors import SolutionError
from task_factory.solutions.models import (
    PatchApplicationResult,
    PatchApplicationStatus,
    SolutionMetadata,
    SolutionReport,
    SolutionStatus,
    SolutionValidationResult,
)
from task_factory.solutions.serialization import (
    serialize_json_deterministic,
    write_file_atomic,
    write_solution_bundle_atomic,
    write_solution_report_atomic,
)


def test_serialize_json_deterministic_sorted():
    data = {"z": 1, "a": 2, "m": 3}
    serialized = serialize_json_deterministic(data)
    assert serialized.endswith("\n")
    lines = serialized.splitlines()
    assert '"a": 2' in lines[1]
    assert '"m": 3' in lines[2]
    assert '"z": 1' in lines[3]


def test_serialize_json_prohibited_host_path():
    data = {"path": "C:\\Users\\admin\\secret.txt"}
    with pytest.raises(SolutionError, match="prohibited host-specific absolute paths"):
        serialize_json_deterministic(data)


def test_write_file_atomic(tmp_path):
    target = tmp_path / "subdir" / "test.txt"
    write_file_atomic(target, "hello world\n")
    assert target.is_file()
    assert target.read_text(encoding="utf-8") == "hello world\n"


def test_write_file_atomic_overwrite_protection(tmp_path):
    target = tmp_path / "test.txt"
    write_file_atomic(target, "first\n")
    with pytest.raises(FileExistsError):
        write_file_atomic(target, "second\n", overwrite=False)

    write_file_atomic(target, "second\n", overwrite=True)
    assert target.read_text(encoding="utf-8") == "second\n"


def test_write_solution_bundle_atomic(tmp_path):
    task_dir = tmp_path / "task-01"
    meta = SolutionMetadata(
        task_id="task-01",
        source_opportunity_id="HYP_TEST",
        repository="click",
        base_commit="934813e4d421071a1b3db3973c02fe2721359a6e",
        specification_fingerprint="01",
        adapter_name="test_adapter",
        adapter_version="0.1.0",
        generator_version="0.1.0",
        status=SolutionStatus.VALIDATED.value,
        title="Title",
        summary="Summary",
        modified_files_expected=["src/click/core.py"],
        modified_files_actual=["src/click/core.py"],
        patch_checksum_sha256="a" * 64,
        patch_size_bytes=100,
        patch_line_count=10,
    )
    val = SolutionValidationResult(
        task_id="task-01",
        valid=True,
        validation_status="VALIDATED",
        patch_application=PatchApplicationResult(
            status=PatchApplicationStatus.APPLIED_CLEANLY.value,
            target_commit="934813e4d421071a1b3db3973c02fe2721359a6e",
            applied_cleanly=True,
            exit_code=0,
            modified_files_actual=["src/click/core.py"],
        ),
        checksum_verified=True,
        allowed_files_verified=True,
        whitespace_verified=True,
    )
    diff = "diff --git a/file b/file\n@@ -1 +1 @@\n+test\n"
    write_solution_bundle_atomic(task_dir, diff, meta, val)

    assert (task_dir / "implementation.patch").is_file()
    assert (task_dir / "solution.json").is_file()
    assert (task_dir / "validation.json").is_file()
