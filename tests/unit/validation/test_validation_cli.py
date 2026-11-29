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
        "--fast-baseline",
        "--skip-baseline-regression",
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
        "--fast-baseline",
        "--skip-baseline-regression",
        "--output", str(out_file),
        "--json",
    ])
    assert code == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["summary"]["overall_status"] == "ALL_PASSED"
    assert data["summary"]["total_tasks_evaluated"] == 1


def test_cli_validate_unknown_task_error(capsys):
    code = main([
        "validate",
        "--task", "unknown_task_xyz",
    ])
    assert code == 1
    captured = capsys.readouterr()
    assert "ERROR" in captured.err or "UNEXPECTED ERROR" in captured.err
