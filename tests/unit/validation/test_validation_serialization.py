"""
Unit tests for deterministic serialization, file hashing, and atomic reporting.
"""

import json
from pathlib import Path

import pytest
from task_factory.validation.models import (
    GateResult,
    GateState,
    TaskPackageManifest,
    TaskValidationResult,
    ValidationReport,
)
from task_factory.validation.serialization import (
    compute_directory_hash,
    compute_file_sha256,
    serialize_json_deterministic,
    write_validation_report_atomic,
)


def test_compute_file_sha256(tmp_path: Path):
    f = tmp_path / "sample.txt"
    f.write_text("hello world", encoding="utf-8")
    h1 = compute_file_sha256(f)
    assert len(h1) == 64

    # Determinism
    h2 = compute_file_sha256(f)
    assert h1 == h2

    # Modification alters hash
    f.write_text("hello world 2", encoding="utf-8")
    assert compute_file_sha256(f) != h1


def test_compute_directory_hash(tmp_path: Path):
    d = tmp_path / "pkg"
    d.mkdir()
    (d / "b.txt").write_text("file b", encoding="utf-8")
    (d / "a.txt").write_text("file a", encoding="utf-8")

    # __pycache__ should be ignored
    pyc = d / "__pycache__"
    pyc.mkdir()
    (pyc / "foo.pyc").write_text("cached", encoding="utf-8")

    h1 = compute_directory_hash(d)
    assert len(h1) == 64

    # Add something to __pycache__ - hash should remain identical
    (pyc / "bar.pyc").write_text("cached2", encoding="utf-8")
    assert compute_directory_hash(d) == h1

    # Modify real file - hash changes
    (d / "a.txt").write_text("modified file a", encoding="utf-8")
    assert compute_directory_hash(d) != h1


def test_write_validation_report_atomic(tmp_path: Path):
    report_file = tmp_path / "reports" / "validation.json"

    manifest = TaskPackageManifest(
        task_id="t1",
        task_dir="tasks/t1",
        task_name="t1",
        schema_version="1.4",
        base_commit="commit123",
        package_hash="h1",
        patch_hash="h2",
        test_hash="h3",
        instruction_word_count=50,
        test_count=5,
    )
    report = ValidationReport(
        report_id="test_run",
        timestamp_utc="2026-11-29T00:00:00Z",
        engine_version="1.0.0",
        harbor_version="0.25.0",
        environment={},
        task_results=[],
        summary={"total": 0},
    )

    # 1. Successful atomic write
    write_validation_report_atomic(report_file, report, overwrite=True)
    assert report_file.is_file()

    # 2. Overwrite=False prevents collision
    with pytest.raises(FileExistsError):
        write_validation_report_atomic(report_file, report, overwrite=False)

    # 3. Read back content and verify
    data = json.loads(report_file.read_text(encoding="utf-8"))
    assert data["report_id"] == "test_run"
