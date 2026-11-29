"""
Unit tests for deterministic serialization and atomic storage.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from task_factory.analyzers.models import (
    AnalysisResult,
    RepositoryInventory,
)
from task_factory.analyzers.serialization import (
    _assert_no_absolute_paths,
    serialize_analysis_result,
    write_analysis_result_atomic,
)
from task_factory.errors import TaskFactoryError


@pytest.fixture
def sample_analysis_result():
    repo = RepositoryInventory(
        repository_id="click",
        canonical_repo_url="https://github.com/pallets/click.git",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        language="Python",
        python_version_support=">=3.7",
        source_directories=["src/click"],
        test_directories=["tests"],
        test_configuration={"framework": "pytest"},
    )
    return AnalysisResult(
        schema_version="1.0",
        analyzer_name="click_analyzer",
        analyzer_version="0.1.0",
        analysis_timestamp_utc="2026-11-28T22:00:00Z",
        repository=repo,
        modules=[],
        public_api_symbols=["click.Command", "click.Option"],
        extension_points=[],
        warnings=[],
        errors=[],
        summary={"total_modules": 0},
    )


def test_deterministic_serialization(sample_analysis_result: AnalysisResult):
    """Serialization outputs identical, stably-sorted JSON across multiple invocations."""
    json1 = serialize_analysis_result(sample_analysis_result)
    json2 = serialize_analysis_result(sample_analysis_result)

    assert json1 == json2
    assert json1.endswith("\n")
    # Verify sorted keys: analyzer_name appears before repository
    idx_analyzer = json1.index('"analyzer_name"')
    idx_repo = json1.index('"repository"')
    assert idx_analyzer < idx_repo


def test_prohibited_absolute_path_detected():
    """Asserts that absolute paths in path attributes raise TaskFactoryError."""
    # Prohibited path in file_path
    bad_data = {
        "file_path": "C:\\Users\\admin\\repo\\src\\click\\core.py",
        "name": "core",
    }
    with pytest.raises(TaskFactoryError) as exc_info:
        _assert_no_absolute_paths(bad_data)
    assert "Prohibited absolute host path detected" in str(exc_info.value)

    # Valid relative path passes
    good_data = {
        "file_path": "src/click/core.py",
        "name": "core",
    }
    _assert_no_absolute_paths(good_data)


def test_atomic_file_write_success(tmp_path: Path, sample_analysis_result: AnalysisResult):
    """Atomic write creates the target file cleanly without leftover temporary files."""
    target_file = tmp_path / "output" / "analysis.json"
    write_analysis_result_atomic(target_file, sample_analysis_result)

    assert target_file.is_file()
    # Check no .tmp files remain
    tmp_files = list(target_file.parent.glob(".tmp_*"))
    assert len(tmp_files) == 0


def test_atomic_file_write_cleanup_on_error(tmp_path: Path, sample_analysis_result: AnalysisResult):
    """Atomic write removes temporary files if os.replace encounters an exception."""
    target_file = tmp_path / "output" / "analysis.json"

    with patch("os.replace", side_effect=OSError("Disk write error")):
        with pytest.raises(TaskFactoryError) as exc_info:
            write_analysis_result_atomic(target_file, sample_analysis_result)
        assert "Failed to atomically write analysis file" in str(exc_info.value)

    # Ensure no leftover temporary files in target directory
    tmp_files = list(tmp_path.glob("**/.tmp_*"))
    assert len(tmp_files) == 0
