"""
Unit regression tests for workspace path resolution and containment policy.
Verifies DEF-01 fix: relative, absolute, spaced, and traversal path handling.
"""

import shutil
import tempfile
from pathlib import Path
import pytest

from task_factory.cli import main
from task_factory.errors import WorkspaceCollisionError
from task_factory.intake import RepositoryIntakeService
from task_factory.models import validate_commit_sha


CLICK_SHA = "934813e4d421071a1b3db3973c02fe2721359a6e"


@pytest.fixture
def temp_workspace(tmp_path):
    """Creates a temporary workspace with an intake checkout of click."""
    ws = tmp_path / "test_workspace"
    ws.mkdir(parents=True)
    click_dir = ws / "click"

    # Copy or mock the minimal structure needed for provenance and AST analysis
    real_checkout = Path("workspace/intake/click").resolve()
    if real_checkout.is_dir():
        # Copy git and src files
        shutil.copytree(real_checkout, click_dir)
    return ws


def test_relative_workspace_path_analyze(temp_workspace, monkeypatch, capsys):
    """Test 1: Relative workspace path resolves cleanly against current working directory."""
    monkeypatch.chdir(temp_workspace.parent)
    rel_path = temp_workspace.name  # relative to parent

    exit_code = main(["analyze", "--repo", "click", "--workspace", rel_path])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "REPOSITORY ANALYSIS: SUCCESS" in captured.out


def test_absolute_workspace_path_analyze(temp_workspace, capsys):
    """Test 2: Absolute workspace path continues to work identically."""
    abs_path = str(temp_workspace.resolve())

    exit_code = main(["analyze", "--repo", "click", "--workspace", abs_path])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "REPOSITORY ANALYSIS: SUCCESS" in captured.out


def test_workspace_path_containing_spaces(tmp_path, capsys):
    """Test 3: Windows-style path containing spaces resolves and operates properly."""
    space_ws = tmp_path / "custom path with spaces" / "workspace intake"
    space_ws.mkdir(parents=True)
    click_dir = space_ws / "click"

    real_checkout = Path("workspace/intake/click").resolve()
    if real_checkout.is_dir():
        shutil.copytree(real_checkout, click_dir)

    exit_code = main(["analyze", "--repo", "click", "--workspace", str(space_ws)])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "REPOSITORY ANALYSIS: SUCCESS" in captured.out


def test_invalid_workspace_path(tmp_path, capsys):
    """Test 4: Nonexistent or invalid checkout path is rejected cleanly."""
    nonexistent = tmp_path / "does_not_exist"
    exit_code = main(["analyze", "--repo", "click", "--workspace", str(nonexistent)])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "Checkout directory does not exist" in captured.err


def test_path_traversal_attempt_rejected(temp_workspace):
    """Test 5: Path traversal (..) attempting to escape workspace is strictly rejected."""
    service = RepositoryIntakeService(base_workspace_dir=temp_workspace)
    traversal_path = temp_workspace / ".." / "other_dir"

    with pytest.raises(WorkspaceCollisionError) as exc_info:
        service._validate_path_safety(traversal_path)
    assert "escapes base workspace directory" in str(exc_info.value)


def test_workspace_boundary_escape_rejected(tmp_path):
    """Test 6: Independent path outside base workspace is rejected by containment validator."""
    ws1 = tmp_path / "ws1"
    ws2 = tmp_path / "ws2" / "click"
    ws1.mkdir(parents=True)
    ws2.mkdir(parents=True)

    service = RepositoryIntakeService(base_workspace_dir=ws1)
    with pytest.raises(WorkspaceCollisionError) as exc_info:
        service._validate_path_safety(ws2)
    assert "escapes base workspace directory" in str(exc_info.value)


def test_analyze_and_discover_same_resolved_workspace(temp_workspace, monkeypatch, capsys):
    """Test 7: Analyze and discover execute identically using the same relative workspace path."""
    monkeypatch.chdir(temp_workspace.parent)
    rel_path = temp_workspace.name

    # 1. Analyze
    code1 = main(["analyze", "--repo", "click", "--workspace", rel_path])
    out1 = capsys.readouterr().out
    assert code1 == 0
    assert "REPOSITORY ANALYSIS: SUCCESS" in out1

    # 2. Discover
    code2 = main(["discover", "--repo", "click", "--workspace", rel_path, "--overwrite"])
    out2 = capsys.readouterr().out
    assert code2 == 0
    assert "FEATURE OPPORTUNITY DISCOVERY: SUCCESS" in out2
