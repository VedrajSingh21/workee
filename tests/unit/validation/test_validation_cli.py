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


def _create_mini_click_workspace(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path, str]:
    """Create an isolated mini Click repo and single task package in tmp_path."""
    from task_factory.git import run_git
    from task_factory.validation.gates.g0_baseline import BaselineIntegrityGate

    intake_dir = tmp_path / "intake" / "click"
    (intake_dir / "src" / "click").mkdir(parents=True)
    (intake_dir / "tests").mkdir(parents=True)
    (intake_dir / "src" / "click" / "__init__.py").write_text(
        "from .core import existing\n", encoding="utf-8"
    )
    (intake_dir / "src" / "click" / "core.py").write_text(
        "def existing(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )
    (intake_dir / "tests" / "test_basic.py").write_text(
        "from click.core import existing\n\ndef test_existing():\n    assert existing(1) == 2\n",
        encoding="utf-8",
    )
    (intake_dir / "tests" / "test_imports.py").write_text(
        "import click\n\ndef test_imp():\n    assert hasattr(click, 'existing')\n",
        encoding="utf-8",
    )
    (intake_dir / ".gitignore").write_text("__pycache__/\n*.pyc\n.pytest_cache/\n", encoding="utf-8")
    run_git(["init", "-b", "main"], cwd=intake_dir)
    run_git(["config", "user.email", "cli@example.com"], cwd=intake_dir)
    run_git(["config", "user.name", "CLI Test"], cwd=intake_dir)
    run_git(["add", "."], cwd=intake_dir)
    run_git(["commit", "-m", "pinned baseline"], cwd=intake_dir)
    base_sha = run_git(["rev-parse", "HEAD"], cwd=intake_dir).stdout.strip()

    core_p = intake_dir / "src" / "click" / "core.py"
    orig_core = core_p.read_bytes()
    core_p.write_text(
        "def existing(x: int) -> int:\n"
        "    return x + 1\n\n"
        "def extra_check(val: int) -> bool:\n"
        "    if val >= 10:\n"
        "        return True\n"
        "    return False\n",
        encoding="utf-8",
    )
    patch_diff = run_git(["diff"], cwd=intake_dir).stdout
    core_p.write_bytes(orig_core)

    tasks_dir = tmp_path / "tasks"
    task_dir = tasks_dir / "click_cli_mut_test"
    (task_dir / "environment").mkdir(parents=True)
    (task_dir / "solution").mkdir(parents=True)
    (task_dir / "tests").mkdir(parents=True)
    (task_dir / "task.toml").write_text(
        'schema_version = "1.4"\n[task]\nname = "click/cli-mut-test"\ndescription = "CLI mutation test"\n',
        encoding="utf-8",
    )
    (task_dir / "environment" / "Dockerfile").write_text(
        f"FROM python:3.12-slim\nRUN git checkout {base_sha}\n", encoding="utf-8"
    )
    (task_dir / "instruction.md").write_text("Add extra_check(val) returning val >= 10.\n", encoding="utf-8")
    (task_dir / "solution" / "implementation.patch").write_text(patch_diff, encoding="utf-8")
    (task_dir / "tests" / "test_extra.py").write_text(
        "import click.core\n\n"
        "def test_a():\n"
        "    assert hasattr(click.core, 'extra_check')\n"
        "    assert click.core.extra_check(10) is True\n\n"
        "def test_b():\n"
        "    assert click.core.extra_check(9) is False\n\n"
        "def test_c():\n"
        "    assert click.core.extra_check(100) is True\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(BaselineIntegrityGate, "PINNED_CLICK_BASELINE", base_sha)
    return intake_dir, tasks_dir, task_dir, base_sha


def test_cli_validate_enable_mutation_testing_and_default_not_run(tmp_path: Path, capsys, monkeypatch):
    """Fix 5: Verify --enable-mutation-testing enables G3 and attaches DiffScopedMutationEngine, while default keeps G3 NOT_RUN."""
    from unittest.mock import patch
    from task_factory.validation.gates.g3_mutation import MutationTestingGate
    from task_factory.validation.gates.base import TaskValidationContext
    from task_factory.validation.models import GateState, TaskPackageManifest

    intake_dir, tasks_dir, task_dir, base_sha = _create_mini_click_workspace(tmp_path, monkeypatch)

    # 1. Default validate without --enable-mutation-testing leaves G3 NOT_RUN
    out_default = tmp_path / "report_default.json"
    code_default = main([
        "validate",
        "--tasks-dir", str(tasks_dir),
        "--workspace", str(tmp_path / "intake"),
        "--output", str(out_default),
    ])
    capsys.readouterr()
    assert code_default == 0
    rep_default = json.loads(out_default.read_text(encoding="utf-8"))
    g3_default = rep_default["task_results"][0]["gate_results"]["G3"]
    assert g3_default["state"] == "NOT_RUN"

    # 2. With --enable-mutation-testing: DiffScopedMutationEngine attaches & passes
    out_mut = tmp_path / "report_mut.json"
    from task_factory.validation.mutation import DiffScopedMutationEngine

    real_eval = DiffScopedMutationEngine.evaluate
    eval_calls = []

    def _wrapped(self, context):
        eval_calls.append(context.task_manifest.task_id)
        context.options["mutation_reports_dir"] = str(tmp_path / "cli_mut_reports")
        return real_eval(self, context)

    with patch.object(DiffScopedMutationEngine, "evaluate", new=_wrapped):
        code_mut = main([
            "validate",
            "--task", "click_cli_mut_test",
            "--tasks-dir", str(tasks_dir),
            "--workspace", str(tmp_path / "intake"),
            "--enable-mutation-testing",
            "--output", str(out_mut),
        ])
        captured_mut = capsys.readouterr()
        assert code_mut == 0, f"CLI failed:\n{captured_mut.out}\n{captured_mut.err}"
        assert eval_calls == ["click_cli_mut_test"]

    assert code_mut == 0
    rep_mut = json.loads(out_mut.read_text(encoding="utf-8"))
    g3_mut = rep_mut["task_results"][0]["gate_results"]["G3"]
    assert g3_mut["state"] == "PASS"
    assert g3_mut["metrics"]["mutants_killed"] == g3_mut["metrics"]["score_denominator"]
    assert "mutation_report_sha256" in g3_mut["metrics"]

    # 3. Missing mutation_engine when enabled fails closed (never false PASS)
    dummy_manifest = TaskPackageManifest(
        task_id="click_cli_mut_test",
        task_dir=str(task_dir),
        task_name="click/cli-mut-test",
        schema_version="1.4",
        base_commit=base_sha,
        package_hash="h1",
        patch_hash="h2",
        test_hash="h3",
        instruction_word_count=10,
        test_count=3,
    )
    blocked_res = MutationTestingGate().run_gate(
        TaskValidationContext(
            task_dir=task_dir,
            task_manifest=dummy_manifest,
            intake_dir=intake_dir,
            workspace_root=tmp_path,
            python_bin="python",
            options={"enable_mutation_testing": True, "mutation_engine": None},
        )
    )
    assert blocked_res.state == GateState.BLOCKED


def test_cli_validate_enable_blind_solver_fails_closed_without_docker(tmp_path: Path, capsys, monkeypatch):
    """CLI --enable-blind-solver must wire G4, remain NOT_RUN when disabled, and fail closed (BLOCKED -> exit 1) when Docker is unavailable."""
    import shutil

    _, tasks_dir, _, _ = _create_mini_click_workspace(tmp_path, monkeypatch)
    out_file = tmp_path / "val_g4_cli.json"
    priv_dir = tmp_path / "g4_priv"

    orig_which = shutil.which
    monkeypatch.setattr("shutil.which", lambda bin_name, **kw: None if bin_name == "docker" else orig_which(bin_name, **kw))

    code = main([
        "validate",
        "--task", "click_cli_mut_test",
        "--tasks-dir", str(tasks_dir),
        "--workspace", str(tmp_path / "intake"),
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
