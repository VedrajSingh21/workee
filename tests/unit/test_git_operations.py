"""
Unit tests for isolated Git subprocess operations.
"""

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from task_factory.errors import GitOperationError, GitTimeoutError
from task_factory.git import (
    _sanitize_git_arg,
    get_git_version,
    is_detached_head,
    is_valid_git_repository,
    is_working_tree_clean,
    run_git,
)


def test_sanitize_git_arg():
    """Embedded HTTP/HTTPS credentials are masked in logs and command strings."""
    assert _sanitize_git_arg("https://user:secret123@github.com/repo.git") == "https://user:***@github.com/repo.git"
    assert _sanitize_git_arg("https://token:ghp_abc123XYZ@github.com/repo.git") == "https://token:***@github.com/repo.git"
    assert _sanitize_git_arg("https://github.com/pallets/click.git") == "https://github.com/pallets/click.git"


def test_run_git_timeout():
    """Commands exceeding the timeout raise GitTimeoutError."""
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd=["git", "fetch"], timeout=5.0)):
        with pytest.raises(GitTimeoutError) as exc_info:
            run_git(["fetch"], timeout=5.0)
        assert "timed out after 5.0s" in str(exc_info.value)


def test_run_git_nonzero_exit():
    """Commands with nonzero exit code raise GitOperationError with captured output."""
    mock_res = subprocess.CompletedProcess(
        args=["git", "checkout", "nonexistent"],
        returncode=1,
        stdout="",
        stderr="error: pathspec 'nonexistent' did not match any file(s) known to git",
    )
    with patch("subprocess.run", return_value=mock_res):
        with pytest.raises(GitOperationError) as exc_info:
            run_git(["checkout", "nonexistent"])
        assert exc_info.value.returncode == 1
        assert "pathspec 'nonexistent' did not match" in exc_info.value.stderr


def test_get_git_version():
    """get_git_version returns the real or mocked Git version string."""
    mock_res = subprocess.CompletedProcess(
        args=["git", "--version"],
        returncode=0,
        stdout="git version 2.43.0\n",
        stderr="",
    )
    with patch("subprocess.run", return_value=mock_res):
        ver = get_git_version()
        assert ver == "git version 2.43.0"


def test_is_valid_git_repository(tmp_path: Path):
    """is_valid_git_repository returns False for non-directory or directory without .git."""
    non_existent = tmp_path / "not_here"
    assert not is_valid_git_repository(non_existent)

    regular_dir = tmp_path / "regular"
    regular_dir.mkdir()
    assert not is_valid_git_repository(regular_dir)

    # With .git present and mocked git check
    git_dir = tmp_path / "git_repo"
    git_dir.mkdir()
    (git_dir / ".git").mkdir()

    mock_res = subprocess.CompletedProcess(
        args=["git", "rev-parse", "--is-inside-work-tree"],
        returncode=0,
        stdout="true\n",
        stderr="",
    )
    with patch("subprocess.run", return_value=mock_res):
        assert is_valid_git_repository(git_dir)


def test_is_detached_head(tmp_path: Path):
    """is_detached_head returns True when symbolic-ref exits nonzero (detached)."""
    # Nonzero exit means symbolic-ref failed -> detached HEAD
    mock_detached = subprocess.CompletedProcess(
        args=["git", "symbolic-ref", "-q", "HEAD"],
        returncode=1,
        stdout="",
        stderr="",
    )
    with patch("subprocess.run", return_value=mock_detached):
        assert is_detached_head(tmp_path)

    # Zero exit means on branch -> NOT detached
    mock_branch = subprocess.CompletedProcess(
        args=["git", "symbolic-ref", "-q", "HEAD"],
        returncode=0,
        stdout="refs/heads/main\n",
        stderr="",
    )
    with patch("subprocess.run", return_value=mock_branch):
        assert not is_detached_head(tmp_path)


def test_is_working_tree_clean(tmp_path: Path):
    """is_working_tree_clean correctly identifies clean, dirty, and provenance-only trees."""
    # 1. Clean working tree
    mock_clean = subprocess.CompletedProcess(
        args=["git", "status", "--porcelain", "-uall"],
        returncode=0,
        stdout="",
        stderr="",
    )
    with patch("subprocess.run", return_value=mock_clean):
        assert is_working_tree_clean(tmp_path) is True

    # 2. Dirty working tree (modified tracked files and untracked files)
    mock_dirty = subprocess.CompletedProcess(
        args=["git", "status", "--porcelain", "-uall"],
        returncode=0,
        stdout=" M src/click/core.py\n?? untracked_script.py\n",
        stderr="",
    )
    with patch("subprocess.run", return_value=mock_dirty):
        assert is_working_tree_clean(tmp_path) is False

    # 3. Only provenance.json present (excluded by default)
    mock_prov_only = subprocess.CompletedProcess(
        args=["git", "status", "--porcelain", "-uall"],
        returncode=0,
        stdout="?? provenance.json\n",
        stderr="",
    )
    with patch("subprocess.run", return_value=mock_prov_only):
        assert is_working_tree_clean(tmp_path) is True
