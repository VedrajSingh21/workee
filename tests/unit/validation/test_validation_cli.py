"""
Unit tests for the CLI validate subcommand.
"""

import json
from pathlib import Path

import pytest
from task_factory.cli import main


def test_cli_validate_help(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["validate", "--help"])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert "quality gates" in captured.out.lower()


def test_cli_validate_success(tmp_path: Path, capsys):
    out_file = tmp_path / "val_report.json"
    code = main([
        "validate",
        "--task", "click_deprecation_metadata",
        "--output", str(out_file),
    ])
    assert code == 0
    captured = capsys.readouterr()
    assert "QUALITY VALIDATION ORCHESTRATION: ALL_PASSED" in captured.out
    assert out_file.is_file()


def test_cli_validate_json_flag(tmp_path: Path, capsys):
    out_file = tmp_path / "val_report.json"
    code = main([
        "validate",
        "--task", "click_deprecation_metadata",
        "--output", str(out_file),
        "--json",
    ])
    assert code == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["summary"]["overall_status"] == "ALL_PASSED"
    assert data["summary"]["total_tasks_evaluated"] == 1


def test_cli_validate_fast_baseline_fails_overall_pass(tmp_path: Path, capsys):
    out_file = tmp_path / "val_report_fast.json"
    code = main([
        "validate",
        "--task", "click_deprecation_metadata",
        "--fast-baseline",
        "--output", str(out_file),
    ])
    assert code == 1
    captured = capsys.readouterr()
    assert "VALIDATION_FAILED" in captured.out
    assert "DIAGNOSTIC_ONLY" in captured.out or "SKIPPED" in captured.out
    assert out_file.is_file()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["summary"]["overall_status"] == "VALIDATION_FAILED"
    assert data["summary"]["passed_tasks_count"] == 0
    task_res = data["task_results"][0]
    assert task_res["overall_state"] == "FAIL"
    assert task_res["gate_results"]["G0"]["state"] == "SKIPPED"
    assert task_res["gate_results"]["G0"]["metrics"]["baseline_mode"] == "DIAGNOSTIC_FAST_SUBSET"
    assert task_res["gate_results"]["G0"]["metrics"]["test_target"] == "tests/test_basic.py"


def test_cli_validate_unknown_task_error(capsys):
    code = main([
        "validate",
        "--task", "unknown_task_xyz",
    ])
    assert code == 1
    captured = capsys.readouterr()
    assert "ERROR" in captured.err or "UNEXPECTED ERROR" in captured.err


def test_cli_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    captured = capsys.readouterr()
    assert "0.1.0" in captured.out


def test_cli_tasks_list(capsys):
    code = main(["tasks", "list"])
    assert code == 0
    captured = capsys.readouterr()
    assert "BENCHMARK TASKS" in captured.out
    assert "click_option_dependent" in captured.out


def test_cli_tasks_list_json(capsys):
    code = main(["tasks", "list", "--json"])
    assert code == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert isinstance(data, list)
    task_ids = [item["task_id"] for item in data]
    assert "click_option_dependent" in task_ids


def test_cli_tasks_info(capsys):
    code = main(["tasks", "info", "click_option_dependent"])
    assert code == 0
    captured = capsys.readouterr()
    assert "TASK DETAILS: click_option_dependent" in captured.out
    assert "Test Count:" in captured.out


def test_cli_tasks_info_unknown_task(capsys):
    code = main(["tasks", "info", "nonexistent_task_xyz"])
    assert code == 1
    captured = capsys.readouterr()
    assert "Benchmark task not found" in captured.err


def test_cli_config_show(capsys):
    code = main(["config", "show"])
    assert code == 0
    captured = capsys.readouterr()
    assert "TASK FACTORY CONFIGURATION" in captured.out
    assert "click" in captured.out


def test_cli_config_validate(capsys):
    code = main(["config", "validate"])
    assert code == 0
    captured = capsys.readouterr()
    assert "CONFIGURATION INTEGRITY: VALID" in captured.out

def test_cli_validate_enable_blind_solver_fails_closed_without_docker(tmp_path: Path, capsys, monkeypatch):
    """CLI --enable-blind-solver must wire G4, remain NOT_RUN when disabled, and fail closed (BLOCKED -> exit 1) when Docker is unavailable."""
    import shutil

    out_file = tmp_path / "val_g4_cli.json"
    priv_dir = tmp_path / "g4_priv"

    orig_which = shutil.which
    monkeypatch.setattr("shutil.which", lambda bin_name, **kw: None if bin_name == "docker" else orig_which(bin_name, **kw))

    code = main([
        "validate",
        "--task", "click_deprecation_metadata",
        "--enable-blind-solver",
        "--g4-private-dir", str(priv_dir),
        "--output", str(out_file),
    ])
    captured = capsys.readouterr()
    assert code == 1
    assert "VALIDATION_FAILED" in captured.out
    rep = json.loads(out_file.read_text(encoding="utf-8"))
    g4_res = rep["task_results"][0]["gate_results"]["G4"]
    assert g4_res["state"] == "BLOCKED"
    assert g4_res["failure_classification"] == "DOCKER_ERROR"
    assert g4_res["details"]["certification_eligible"] is False
    assert priv_dir.is_dir()
