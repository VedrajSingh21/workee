"""
Unit regression tests for G0 Baseline Integrity Gate environment, pager handling,
and failure propagation under Windows and cross-platform environments.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from task_factory.validation.engine import QualityValidationEngine
from task_factory.validation.gates.base import TaskValidationContext
from task_factory.validation.gates.g0_baseline import BaselineIntegrityGate
from task_factory.validation.models import FailureClassification, GateResult, GateState, TaskPackageManifest


@pytest.fixture
def dummy_manifest(tmp_path: Path) -> TaskPackageManifest:
    task_dir = tmp_path / "click_test_task"
    task_dir.mkdir(parents=True)
    return TaskPackageManifest(
        task_id="click_test_task",
        task_dir=str(task_dir),
        task_name="click_test_task",
        schema_version="1.0",
        base_commit="934813e4d421071a1b3db3973c02fe2721359a6e",
        package_hash="hash1",
        patch_hash="hash2",
        test_hash="hash3",
        instruction_word_count=50,
        test_count=5,
    )


@pytest.fixture
def validation_context(tmp_path: Path, dummy_manifest: TaskPackageManifest) -> TaskValidationContext:
    intake = tmp_path / "intake"
    intake.mkdir(parents=True)
    return TaskValidationContext(
        task_dir=Path(dummy_manifest.task_dir),
        task_manifest=dummy_manifest,
        intake_dir=intake,
        workspace_root=tmp_path,
        python_bin="python",
        timeout_seconds=60.0,
        all_task_manifests=[dummy_manifest],
        previous_results={},
        options={},
    )


def test_g0_environment_sets_dumb_term_when_missing(validation_context: TaskValidationContext, monkeypatch):
    """Verifies that G0 injects TERM=dumb into subprocess environment when unset."""
    gate = BaselineIntegrityGate()
    monkeypatch.delenv("TERM", raising=False)

    captured_env = {}

    def mock_run(*args, **kwargs):
        nonlocal captured_env
        captured_env = kwargs.get("env") or {}
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = "650 passed"
        mock_proc.stderr = ""
        return mock_proc

    with patch("task_factory.validation.gates.g0_baseline.run_git") as mock_git, \
         patch("task_factory.validation.gates.g0_baseline.is_working_tree_clean", return_value=True), \
         patch("task_factory.validation.gates.g0_baseline.subprocess.run", side_effect=mock_run):
        mock_git.return_value.stdout = "934813e4d421071a1b3db3973c02fe2721359a6e"

        res = gate.run_gate(validation_context)
        assert res.state == GateState.PASS
        assert captured_env.get("TERM") == "dumb"
        assert captured_env.get("PYTHONPATH") == "src"


def test_g0_environment_preserves_custom_term(validation_context: TaskValidationContext, monkeypatch):
    """Verifies that G0 preserves user-supplied TERM when present in the parent environment."""
    gate = BaselineIntegrityGate()
    monkeypatch.setenv("TERM", "xterm-256color")

    captured_env = {}

    def mock_run(*args, **kwargs):
        nonlocal captured_env
        captured_env = kwargs.get("env") or {}
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = "650 passed"
        mock_proc.stderr = ""
        return mock_proc

    with patch("task_factory.validation.gates.g0_baseline.run_git") as mock_git, \
         patch("task_factory.validation.gates.g0_baseline.is_working_tree_clean", return_value=True), \
         patch("task_factory.validation.gates.g0_baseline.subprocess.run", side_effect=mock_run):
        mock_git.return_value.stdout = "934813e4d421071a1b3db3973c02fe2721359a6e"

        res = gate.run_gate(validation_context)
        assert res.state == GateState.PASS
        assert captured_env.get("TERM") == "xterm-256color"


def test_g0_accurately_reports_actual_baseline_failures(validation_context: TaskValidationContext):
    """Verifies that G0 fails, captures output, and classifies failure as REGRESSION_FAILURE on exit code != 0."""
    gate = BaselineIntegrityGate()

    def mock_run(*args, **kwargs):
        cmd = args[0] if args else kwargs.get("args", [])
        if cmd and cmd[0] == "git":
            mock_proc = MagicMock()
            mock_proc.returncode = 0
            mock_proc.stdout = "git version 2.45.0\n"
            mock_proc.stderr = ""
            return mock_proc
        mock_proc = MagicMock()
        mock_proc.returncode = 1
        mock_proc.stdout = "FAILED tests/test_utils.py::test_echo_via_pager[test0-cat]\n15 failed, 622 passed"
        mock_proc.stderr = "Traceback error"
        return mock_proc

    with patch("task_factory.validation.gates.g0_baseline.run_git") as mock_git, \
         patch("task_factory.validation.gates.g0_baseline.is_working_tree_clean", return_value=True), \
         patch("task_factory.validation.gates.g0_baseline.subprocess.run", side_effect=mock_run):
        mock_git.return_value.stdout = "934813e4d421071a1b3db3973c02fe2721359a6e"

        res = gate.run_gate(validation_context)
        assert res.state == GateState.FAIL
        assert res.failure_classification == FailureClassification.REGRESSION_FAILURE
        assert "Baseline regression suite failed" in res.failure_message
        assert "15 failed, 622 passed" in res.stdout_summary
        assert res.metrics["baseline_test_status"] == "FAILED"


def test_failed_g0_blocks_dependent_mandatory_gates(validation_context: TaskValidationContext):
    """Verifies that a failure in G0 blocks downstream gates from executing."""
    engine = QualityValidationEngine(workspace_root=Path("."))

    with patch.object(engine.gates[0], "execute") as mock_g0:
        mock_g0.return_value = GateResult(
            gate_id="G0",
            gate_name="Baseline Integrity",
            state=GateState.FAIL,
            is_mandatory=True,
            execution_command="pytest tests",
            start_time_utc="2026-11-29T12:00:00Z",
            end_time_utc="2026-11-29T12:00:01Z",
            duration_seconds=1.0,
            failure_classification=FailureClassification.REGRESSION_FAILURE,
            failure_message="Simulated G0 failure",
        )

        # Validate task
        task_manifest = validation_context.task_manifest
        result = engine.validate_task(task_manifest, all_manifests=[task_manifest])

        assert result.overall_state == GateState.FAIL
        assert "G0" in result.failed_mandatory_gates
        # G1 depends on G0, so G1 must be BLOCKED
        assert result.gate_results["G1"].state == GateState.BLOCKED
        assert "G1" in result.blocked_gates


def test_successful_g0_does_not_falsely_imply_downstream_pass(validation_context: TaskValidationContext):
    """Verifies that a PASS on G0 does not produce an overall PASS if downstream gates fail."""
    engine = QualityValidationEngine(workspace_root=Path("."))

    with patch.object(engine.gates[0], "execute") as mock_g0, \
         patch.object(engine.gates[1], "execute") as mock_g1:
        mock_g0.return_value = GateResult(
            gate_id="G0",
            gate_name="Baseline Integrity",
            state=GateState.PASS,
            is_mandatory=True,
            execution_command="pytest tests",
            start_time_utc="2026-11-29T12:00:00Z",
            end_time_utc="2026-11-29T12:00:01Z",
            duration_seconds=1.0,
            failure_classification=FailureClassification.NONE,
        )
        mock_g1.return_value = GateResult(
            gate_id="G1",
            gate_name="NOP Validation",
            state=GateState.FAIL,
            is_mandatory=True,
            execution_command="pytest test_nop",
            start_time_utc="2026-11-29T12:00:01Z",
            end_time_utc="2026-11-29T12:00:02Z",
            duration_seconds=1.0,
            failure_classification=FailureClassification.COLLECTION_ERROR,
            failure_message="Simulated G1 NOP failure",
        )

        task_manifest = validation_context.task_manifest
        result = engine.validate_task(task_manifest, all_manifests=[task_manifest])

        assert result.overall_state == GateState.FAIL
        assert "G0" in result.passed_mandatory_gates
        assert "G1" in result.failed_mandatory_gates


def test_json_and_human_readable_validation_output_consistency(tmp_path: Path, capsys):
    """Verifies that JSON report output structure matches summary metrics consistently."""
    from task_factory.cli import main

    out_file = tmp_path / "consistency_report.json"
    code = main([
        "validate",
        "--task", "click_deprecation_metadata",
        "--fast-baseline",
        "--output", str(out_file),
        "--json",
    ])
    # Fast baseline must exit 1 (fails overall PASS)
    assert code == 1
    captured = capsys.readouterr()
    data = json.loads(captured.out)

    assert data["summary"]["overall_status"] == "VALIDATION_FAILED"
    assert data["summary"]["passed_tasks_count"] == 0
    assert data["summary"]["failed_tasks_count"] == 1
    assert out_file.is_file()

    saved_data = json.loads(out_file.read_text(encoding="utf-8"))
    assert saved_data["summary"] == data["summary"]


def test_build_gate_subprocess_environment_contract():
    """Verifies build_gate_subprocess_environment preserves custom variables and sets standards."""
    from task_factory.validation.gates.base import build_gate_subprocess_environment

    base = {"CUSTOM_VAR": "val123", "PATH": "C:\\Windows\\System32"}
    env = build_gate_subprocess_environment(base_env=base)

    assert env["CUSTOM_VAR"] == "val123"
    assert env["PYTHONPATH"] == "src"
    assert env["TERM"] == "dumb"
    assert "C:\\Windows\\System32" in env["PATH"]


def test_build_gate_subprocess_environment_preserves_explicit_term():
    """Verifies build_gate_subprocess_environment never overwrites an existing TERM."""
    from task_factory.validation.gates.base import build_gate_subprocess_environment

    base = {"TERM": "vt100", "PATH": "C:\\Windows\\System32"}
    env = build_gate_subprocess_environment(base_env=base)
    assert env["TERM"] == "vt100"


def test_pager_branch_execution_fidelity():
    """
    Directly tests Click's pager logic under controlled scenarios:
    1. If a pager (cat) is available, the platform-appropriate pager handler
       (_tempfilepager on Windows, _pipepager on POSIX/Linux) MUST be called (not _nullpager).
    2. If no pager is available and TERM=dumb, _nullpager MUST be called as a headless fallback.
    """
    import sys
    for mod in list(sys.modules.keys()):
        if mod == "click" or mod.startswith("click."):
            del sys.modules[mod]
    sys.path.insert(0, "workspace/intake/click/src")
    import click
    import click._termui_impl as t

    old_temp = t._tempfilepager
    old_pipe = t._pipepager
    old_null = t._nullpager

    try:
        # Scenario 1: Valid pager available
        called_scenario_1 = []
        t._tempfilepager = lambda g, c, col: (called_scenario_1.append(c), True)[1]
        t._pipepager = lambda g, c, col: (called_scenario_1.append(c), True)[1]
        t._nullpager = lambda s, g, col: called_scenario_1.append("nullpager")
        t.isatty = lambda x: True

        os.environ["PAGER"] = "cat"
        os.environ["TERM"] = "dumb"
        click.echo_via_pager("test text 1\n")
        assert called_scenario_1 == ["cat"], f"Expected external pager 'cat', got {called_scenario_1}"

        # Scenario 2: Pager missing (which returns False), TERM=dumb
        called_scenario_2 = []
        # Return False to simulate command not found
        t._tempfilepager = lambda g, c, col: (called_scenario_2.append(f"tempfile_{c}"), False)[1]
        t._pipepager = lambda g, c, col: (called_scenario_2.append(f"pipe_{c}"), False)[1]
        t._nullpager = lambda s, g, col: called_scenario_2.append("nullpager")

        os.environ["PAGER"] = "nonexistent_pager_xyz"
        os.environ["TERM"] = "dumb"
        click.echo_via_pager("test text 2\n")
        # On Windows Click tries tempfile; on POSIX Click tries pipe
        expected_attempt = f"tempfile_nonexistent_pager_xyz" if t.WIN else f"pipe_nonexistent_pager_xyz"
        assert expected_attempt in called_scenario_2
        assert "nullpager" in called_scenario_2

    finally:
        t._tempfilepager = old_temp
        t._pipepager = old_pipe
        t._nullpager = old_null


def _setup_fake_git_cat(tmp_path: Path, monkeypatch):
    """Create a fake ProgramFiles/Git/usr/bin/cat.exe tree and patch Windows detection."""
    git_usr_bin = tmp_path / "Git" / "usr" / "bin"
    git_usr_bin.mkdir(parents=True)
    cat_exe = git_usr_bin / "cat.exe"
    cat_exe.write_bytes(b"stub")
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    monkeypatch.setattr("task_factory.validation.gates.base.platform.system", lambda: "Windows")
    return git_usr_bin, cat_exe


def test_build_gate_subprocess_environment_prepends_usable_cat(tmp_path: Path, monkeypatch):
    """Prepend Git usr/bin when cat is not on PATH and cat.exe exits 0."""
    import subprocess
    from task_factory.validation.gates.base import build_gate_subprocess_environment

    git_usr_bin, _ = _setup_fake_git_cat(tmp_path, monkeypatch)
    monkeypatch.setattr("task_factory.validation.gates.base.shutil.which", lambda *a, **kw: None)
    monkeypatch.setattr(
        "task_factory.validation.gates.base.subprocess.run",
        lambda *a, **kw: subprocess.CompletedProcess(args=a[0], returncode=0),
    )

    env = build_gate_subprocess_environment(base_env={"ProgramFiles": str(tmp_path), "PATH": "C:\\Windows\\System32"})
    assert env["PATH"].startswith(str(git_usr_bin.resolve()) + os.pathsep)


def test_build_gate_subprocess_environment_skips_nonzero_cat(tmp_path: Path, monkeypatch):
    """Do not prepend Git usr/bin when cat.exe returns a non-zero exit code."""
    import subprocess
    from task_factory.validation.gates.base import build_gate_subprocess_environment

    git_usr_bin, _ = _setup_fake_git_cat(tmp_path, monkeypatch)
    monkeypatch.setattr("task_factory.validation.gates.base.shutil.which", lambda *a, **kw: None)
    monkeypatch.setattr(
        "task_factory.validation.gates.base.subprocess.run",
        lambda *a, **kw: subprocess.CompletedProcess(args=a[0], returncode=3221225794),
    )

    env = build_gate_subprocess_environment(base_env={"ProgramFiles": str(tmp_path), "PATH": "C:\\Windows\\System32"})
    assert str(git_usr_bin.resolve()) not in env["PATH"]
    assert env["PATH"] == "C:\\Windows\\System32"


def test_build_gate_subprocess_environment_skips_oserror_cat(tmp_path: Path, monkeypatch):
    """Do not crash or prepend Git usr/bin when cat.exe raises OSError."""
    from task_factory.validation.gates.base import build_gate_subprocess_environment

    git_usr_bin, _ = _setup_fake_git_cat(tmp_path, monkeypatch)
    monkeypatch.setattr("task_factory.validation.gates.base.shutil.which", lambda *a, **kw: None)

    def _raise_oserror(*args, **kwargs):
        raise PermissionError("access denied")

    monkeypatch.setattr("task_factory.validation.gates.base.subprocess.run", _raise_oserror)

    env = build_gate_subprocess_environment(base_env={"ProgramFiles": str(tmp_path), "PATH": "C:\\Windows\\System32"})
    assert str(git_usr_bin.resolve()) not in env["PATH"]


def test_build_gate_subprocess_environment_skips_timeout_cat(tmp_path: Path, monkeypatch):
    """Do not crash or prepend Git usr/bin when cat.exe probe times out."""
    import subprocess
    from task_factory.validation.gates.base import build_gate_subprocess_environment

    git_usr_bin, _ = _setup_fake_git_cat(tmp_path, monkeypatch)
    monkeypatch.setattr("task_factory.validation.gates.base.shutil.which", lambda *a, **kw: None)

    def _raise_timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="cat.exe", timeout=5.0)

    monkeypatch.setattr("task_factory.validation.gates.base.subprocess.run", _raise_timeout)

    env = build_gate_subprocess_environment(base_env={"ProgramFiles": str(tmp_path), "PATH": "C:\\Windows\\System32"})
    assert str(git_usr_bin.resolve()) not in env["PATH"]


def test_build_gate_subprocess_environment_preserves_existing_cat(tmp_path: Path, monkeypatch):
    """Preserve PATH without probing Git usr/bin when a usable cat is already on PATH."""
    from task_factory.validation.gates.base import build_gate_subprocess_environment

    git_usr_bin, _ = _setup_fake_git_cat(tmp_path, monkeypatch)
    monkeypatch.setattr("task_factory.validation.gates.base.shutil.which", lambda *a, **kw: "C:\\Tools\\cat.exe")
    probe_calls = []
    monkeypatch.setattr(
        "task_factory.validation.gates.base.subprocess.run",
        lambda *a, **kw: probe_calls.append(a),
    )

    env = build_gate_subprocess_environment(base_env={"ProgramFiles": str(tmp_path), "PATH": "C:\\Tools"})
    assert env["PATH"] == "C:\\Tools"
    assert str(git_usr_bin.resolve()) not in env["PATH"]
    assert probe_calls == []

