"""
Acceptance and integration tests for Phase 6C.1 Configuration Integration.

Covers all 12 required test cases from Phase 6C.1 specification:
1. Configured workspace path used by intake when --workspace is omitted.
2. Explicit --workspace overrides configured workspace path.
3. Configured tasks directory used by tasks list when --tasks-dir is omitted.
4. Explicit --tasks-dir overrides configured tasks directory.
5. Configured tasks directory used by validation when --tasks-dir is omitted.
6. Configured default repository used when repository argument is omitted.
7. Explicit repository argument overrides configured default repository.
8. Explicit config path works for operational commands, not just config show.
9. Invalid workspace/intake/tasks path values handled correctly.
10. Invalid timeout, Python executable, repository ID and SHA rejected.
11. Existing CLI commands retain old behavior when no config file exists.
12. JSON output remains valid and machine-readable across all altered commands.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from task_factory.cli import main
from task_factory.config import (
    ConfigurationError,
    load_config,
    validate_configuration,
)
from task_factory.models import RepositoryDefinition


@pytest.fixture
def custom_config_file(tmp_path: Path) -> Path:
    cfg = tmp_path / "custom_config.toml"
    cfg.write_text(
        """
[task_factory]
workspace_root = "workspace"
tasks_dir = "tasks"
intake_dir = "workspace/intake"
default_repo = "click"
python_bin = "python"
timeout_seconds = 120.0

[task_factory.pinned_commits]
click = "934813e4d421071a1b3db3973c02fe2721359a6e"
""",
        encoding="utf-8",
    )
    return cfg


def test_1_configured_workspace_path_used_by_intake_when_omitted(tmp_path: Path):
    """1. Configured workspace path used by intake when --workspace is omitted."""
    custom_intake = tmp_path / "configured_intake"
    custom_intake.mkdir(parents=True)
    cfg_file = tmp_path / "test1.toml"
    cfg_file.write_text(
        f"""
[task_factory]
workspace_root = "{tmp_path.as_posix()}"
tasks_dir = "tasks"
intake_dir = "{custom_intake.as_posix()}"
default_repo = "click"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.RepositoryIntakeService") as mock_service_cls:
        mock_instance = MagicMock()
        mock_service_cls.return_value = mock_instance
        mock_res = MagicMock()
        mock_res.repository.id = "click"
        mock_res.repository.owner_name = "pallets"
        mock_res.repository.repo_url = "https://github.com/pallets/click.git"
        mock_res.commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
        mock_res.provenance.to_dict.return_value = {}
        mock_res.provenance.checkout_path = (custom_intake / "click").as_posix()
        mock_res.provenance.detached_head = True
        mock_res.provenance.git_version = "git 2.40"
        mock_res.provenance.intake_timestamp_utc = "2026-11-29T00:00:00Z"
        mock_res.provenance_file = custom_intake / "provenance.json"
        mock_instance.intake.return_value = mock_res

        code = main([
            "--config-path", cfg_file.as_posix(),
            "intake",
            "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
        ])

        assert code == 0
        mock_service_cls.assert_called_once_with(base_workspace_dir=custom_intake)
        mock_instance.intake.assert_called_once_with(
            repo_id="click",
            commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
            timeout=180.0,
        )


def test_2_explicit_workspace_overrides_configured_workspace(tmp_path: Path):
    """2. Explicit --workspace overrides configured workspace path."""
    configured_intake = tmp_path / "configured_intake"
    explicit_workspace = tmp_path / "explicit_workspace"
    configured_intake.mkdir()
    explicit_workspace.mkdir()

    cfg_file = tmp_path / "test2.toml"
    cfg_file.write_text(
        f"""
[task_factory]
workspace_root = "{tmp_path.as_posix()}"
tasks_dir = "tasks"
intake_dir = "{configured_intake.as_posix()}"
default_repo = "click"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.RepositoryIntakeService") as mock_service_cls:
        mock_instance = MagicMock()
        mock_service_cls.return_value = mock_instance
        mock_res = MagicMock()
        mock_res.repository.id = "click"
        mock_res.repository.owner_name = "pallets"
        mock_res.repository.repo_url = "https://github.com/pallets/click.git"
        mock_res.commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
        mock_res.provenance.to_dict.return_value = {}
        mock_res.provenance_file = explicit_workspace / "provenance.json"
        mock_instance.intake.return_value = mock_res

        code = main([
            "--config-path", cfg_file.as_posix(),
            "intake",
            "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
            "--workspace", explicit_workspace.as_posix(),
        ])

        assert code == 0
        mock_service_cls.assert_called_once_with(base_workspace_dir=explicit_workspace)


def test_3_configured_tasks_directory_used_by_tasks_list_when_omitted(tmp_path: Path):
    """3. Configured tasks directory used by tasks list when --tasks-dir is omitted."""
    custom_tasks = tmp_path / "custom_tasks"
    custom_tasks.mkdir()

    cfg_file = tmp_path / "test3.toml"
    cfg_file.write_text(
        f"""
[task_factory]
workspace_root = "{tmp_path.as_posix()}"
tasks_dir = "{custom_tasks.as_posix()}"
default_repo = "click"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.QualityValidationEngine") as mock_engine_cls:
        mock_engine = MagicMock()
        mock_engine_cls.return_value = mock_engine
        mock_engine.discover_benchmark_tasks.return_value = []

        code = main([
            "--config-path", cfg_file.as_posix(),
            "tasks",
            "list",
        ])

        assert code == 0
        mock_engine_cls.assert_called_once_with(
            workspace_root=Path(tmp_path.as_posix()),
            tasks_dir=custom_tasks.resolve(),
        )


def test_4_explicit_tasks_dir_overrides_configured_tasks_directory(tmp_path: Path):
    """4. Explicit --tasks-dir overrides configured tasks directory."""
    custom_tasks = tmp_path / "custom_tasks"
    explicit_tasks = tmp_path / "explicit_tasks"
    custom_tasks.mkdir()
    explicit_tasks.mkdir()

    cfg_file = tmp_path / "test4.toml"
    cfg_file.write_text(
        f"""
[task_factory]
workspace_root = "{tmp_path.as_posix()}"
tasks_dir = "{custom_tasks.as_posix()}"
default_repo = "click"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.QualityValidationEngine") as mock_engine_cls:
        mock_engine = MagicMock()
        mock_engine_cls.return_value = mock_engine
        mock_engine.discover_benchmark_tasks.return_value = []

        code = main([
            "--config-path", cfg_file.as_posix(),
            "tasks",
            "list",
            "--tasks-dir", explicit_tasks.as_posix(),
        ])

        assert code == 0
        mock_engine_cls.assert_called_once_with(
            workspace_root=Path(tmp_path.as_posix()),
            tasks_dir=explicit_tasks.resolve(),
        )


def test_5_configured_tasks_directory_used_by_validation_when_omitted(tmp_path: Path):
    """5. Configured tasks directory used by validation when --tasks-dir is omitted."""
    custom_tasks = tmp_path / "custom_tasks"
    custom_tasks.mkdir()

    cfg_file = tmp_path / "test5.toml"
    cfg_file.write_text(
        f"""
[task_factory]
workspace_root = "{tmp_path.as_posix()}"
tasks_dir = "{custom_tasks.as_posix()}"
default_repo = "click"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.QualityValidationEngine") as mock_engine_cls, \
         patch("task_factory.cli.write_validation_report_atomic"):
        mock_engine = MagicMock()
        mock_engine_cls.return_value = mock_engine
        mock_report = MagicMock()
        mock_report.summary = {"overall_status": "PASS", "failed_tasks_count": 0, "total_tasks_evaluated": 0, "passed_tasks_count": 0}
        mock_report.report_id = "test-report"
        mock_report.engine_version = "0.1.0"
        mock_report.harbor_version = "0.1.0"
        mock_report.task_results = []
        mock_engine.validate_all.return_value = mock_report

        code = main([
            "--config-path", cfg_file.as_posix(),
            "validate",
        ])

        assert code == 0
        _, kwargs = mock_engine_cls.call_args
        assert kwargs["tasks_dir"] == custom_tasks.resolve()


def test_6_configured_default_repository_used_when_omitted(tmp_path: Path):
    """6. Configured default repository used when repository argument is omitted."""
    cfg_file = tmp_path / "test6.toml"
    cfg_file.write_text(
        """
[task_factory]
default_repo = "click"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.RepositoryIntakeService") as mock_service_cls:
        mock_instance = MagicMock()
        mock_service_cls.return_value = mock_instance
        mock_res = MagicMock()
        mock_res.repository.id = "click"
        mock_res.repository.owner_name = "pallets"
        mock_res.repository.repo_url = "https://github.com/pallets/click.git"
        mock_res.commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
        mock_res.provenance.to_dict.return_value = {}
        mock_instance.intake.return_value = mock_res

        code = main([
            "--config-path", cfg_file.as_posix(),
            "intake",
            "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
        ])

        assert code == 0
        mock_instance.intake.assert_called_once_with(
            repo_id="click",
            commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
            timeout=180.0,
        )


def test_7_explicit_repository_argument_overrides_configured_default(tmp_path: Path):
    """7. Explicit repository argument overrides configured default repository."""
    cfg_file = tmp_path / "test7.toml"
    cfg_file.write_text(
        """
[task_factory]
default_repo = "zod"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.RepositoryIntakeService") as mock_service_cls:
        mock_instance = MagicMock()
        mock_service_cls.return_value = mock_instance
        mock_res = MagicMock()
        mock_res.repository.id = "click"
        mock_res.repository.owner_name = "pallets"
        mock_res.repository.repo_url = "https://github.com/pallets/click.git"
        mock_res.commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
        mock_res.provenance.to_dict.return_value = {}
        mock_instance.intake.return_value = mock_res

        code = main([
            "--config-path", cfg_file.as_posix(),
            "intake",
            "--repo", "click",
            "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
        ])

        assert code == 0
        mock_instance.intake.assert_called_once_with(
            repo_id="click",
            commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
            timeout=180.0,
        )


def test_8_explicit_config_path_works_for_operational_commands(tmp_path: Path):
    """8. Explicit config path works for operational commands, not just config show."""
    cfg_file = tmp_path / "test8.toml"
    cfg_file.write_text(
        """
[task_factory]
default_repo = "click"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.RepositoryIntakeService") as mock_service_cls:
        mock_instance = MagicMock()
        mock_service_cls.return_value = mock_instance
        mock_res = MagicMock()
        mock_res.repository.id = "click"
        mock_res.repository.owner_name = "pallets"
        mock_res.repository.repo_url = "https://github.com/pallets/click.git"
        mock_res.commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
        mock_res.provenance.to_dict.return_value = {}
        mock_instance.intake.return_value = mock_res

        # Pass --config-path after subcommand
        code = main([
            "intake",
            "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
            "--config-path", cfg_file.as_posix(),
        ])
        assert code == 0

        # Pass --config-path before subcommand
        code2 = main([
            "--config-path", cfg_file.as_posix(),
            "intake",
            "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
        ])
        assert code2 == 0


def test_9_invalid_workspace_intake_tasks_path_values_handled_correctly(tmp_path: Path, capsys):
    """9. Invalid workspace/intake/tasks path values handled correctly."""
    cfg_file = tmp_path / "test9.toml"
    cfg_file.write_text(
        """
[task_factory]
workspace_root = "nonexistent_workspace_dir_123"
tasks_dir = "nonexistent_tasks_dir_123"
intake_dir = "nonexistent_intake_dir_123"
""",
        encoding="utf-8",
    )

    code = main([
        "--config-path", cfg_file.as_posix(),
        "config", "validate",
    ])
    assert code == 1
    captured = capsys.readouterr()
    assert "CONFIGURATION INTEGRITY: INVALID" in captured.out
    assert "Tasks directory does not exist" in captured.out
    assert "Workspace directory does not exist" in captured.out
    assert "Intake directory does not exist" in captured.out


def test_10_invalid_timeout_python_executable_repository_id_and_sha_rejected(tmp_path: Path, capsys):
    """10. Invalid timeout, Python executable, repository ID and SHA rejected."""
    cfg_file = tmp_path / "test10.toml"
    cfg_file.write_text(
        """
[task_factory]
default_repo = "unapproved_repository_xyz"
python_bin = "nonexistent_python_binary_xyz_123"
timeout_seconds = -45.0

[task_factory.pinned_commits]
invalid_repo_xyz = "short_sha"
""",
        encoding="utf-8",
    )

    code = main([
        "--config-path", cfg_file.as_posix(),
        "config", "validate",
    ])
    assert code == 1
    captured = capsys.readouterr()
    assert "CONFIGURATION INTEGRITY: INVALID" in captured.out
    assert "Value for 'timeout_seconds' must be a positive finite number" in captured.out
    assert "Configured default repository 'unapproved_repository_xyz' is not an approved repository ID" in captured.out
    assert "Pinned repository 'invalid_repo_xyz' is not an approved repository ID" in captured.out
    assert "is not a valid 40-char hex string" in captured.out


def test_11_existing_cli_commands_retain_old_behavior_when_no_config_file_exists(tmp_path: Path):
    """11. Existing CLI commands retain old behavior when no config file exists."""
    empty_dir = tmp_path / "empty_dir"
    empty_dir.mkdir()

    # Load config pointing to empty directory with no config file
    cfg = load_config(config_path=None, base_dir=empty_dir)
    assert cfg.default_repo == "click"
    assert cfg.workspace_root == Path("workspace")
    assert cfg.tasks_dir == Path("tasks")
    assert cfg.timeout_seconds == 180.0
    assert cfg.python_bin == "python"
    assert cfg.config_source is None


def test_12_json_output_remains_valid_and_machine_readable(custom_config_file: Path, capsys):
    """12. JSON output remains valid and machine-readable across all altered commands."""
    # Test config show --json
    code = main([
        "--config-path", custom_config_file.as_posix(),
        "config", "show", "--json",
    ])
    assert code == 0
    show_out = json.loads(capsys.readouterr().out)
    assert show_out["default_repo"] == "click"
    assert show_out["timeout_seconds"] == 120.0

    # Test config validate --json
    code = main([
        "--config-path", custom_config_file.as_posix(),
        "config", "validate", "--json",
    ])
    assert code == 0
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["status"] == "VALID"
    assert val_out["errors"] == []
    assert isinstance(val_out["config"], dict)

    # Test tasks list --json
    with patch("task_factory.cli.QualityValidationEngine") as mock_engine_cls:
        mock_engine = MagicMock()
        mock_engine_cls.return_value = mock_engine
        mock_engine.discover_benchmark_tasks.return_value = []

        code = main([
            "--config-path", custom_config_file.as_posix(),
            "tasks", "list", "--json",
        ])
        assert code == 0
        tasks_out = json.loads(capsys.readouterr().out)
        assert isinstance(tasks_out, list)


def test_13_configured_timeout_passed_to_intake_and_validation(tmp_path: Path):
    """13. Configured timeout_seconds passed to intake and validation engine."""
    custom_tasks = tmp_path / "custom_tasks"
    custom_tasks.mkdir()
    cfg_file = tmp_path / "test13.toml"
    cfg_file.write_text(
        f"""
[task_factory]
workspace_root = "{tmp_path.as_posix()}"
tasks_dir = "{custom_tasks.as_posix()}"
timeout_seconds = 75.5
default_repo = "click"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.RepositoryIntakeService") as mock_service_cls:
        mock_instance = MagicMock()
        mock_service_cls.return_value = mock_instance
        mock_res = MagicMock()
        mock_res.repository.id = "click"
        mock_res.repository.owner_name = "pallets"
        mock_res.repository.repo_url = "https://github.com/pallets/click.git"
        mock_res.commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
        mock_res.provenance.to_dict.return_value = {}
        mock_instance.intake.return_value = mock_res

        code = main([
            "--config-path", cfg_file.as_posix(),
            "intake",
            "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
        ])
        assert code == 0
        mock_instance.intake.assert_called_once_with(
            repo_id="click",
            commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
            timeout=75.5,
        )

    with patch("task_factory.cli.QualityValidationEngine") as mock_engine_cls, \
         patch("task_factory.cli.write_validation_report_atomic"):
        mock_engine = MagicMock()
        mock_engine_cls.return_value = mock_engine
        mock_report = MagicMock()
        mock_report.summary = {"overall_status": "PASS", "failed_tasks_count": 0, "total_tasks_evaluated": 0, "passed_tasks_count": 0}
        mock_report.report_id = "test-report"
        mock_report.engine_version = "0.1.0"
        mock_report.harbor_version = "0.1.0"
        mock_report.task_results = []
        mock_engine.validate_all.return_value = mock_report

        code = main([
            "--config-path", cfg_file.as_posix(),
            "validate",
        ])
        assert code == 0
        _, kwargs = mock_engine_cls.call_args
        assert kwargs["timeout_seconds"] == 75.5


def test_14_configured_python_bin_passed_to_validation_and_runner(tmp_path: Path):
    """14. Configured python_bin passed to QualityValidationEngine and FeatureTestRunner."""
    custom_tasks = tmp_path / "custom_tasks"
    custom_tasks.mkdir()
    cfg_file = tmp_path / "test14.toml"
    cfg_file.write_text(
        f"""
[task_factory]
workspace_root = "{tmp_path.as_posix()}"
tasks_dir = "{custom_tasks.as_posix()}"
python_bin = "custom-python-bin"
default_repo = "click"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.QualityValidationEngine") as mock_engine_cls, \
         patch("task_factory.cli.write_validation_report_atomic"):
        mock_engine = MagicMock()
        mock_engine_cls.return_value = mock_engine
        mock_report = MagicMock()
        mock_report.summary = {"overall_status": "PASS", "failed_tasks_count": 0, "total_tasks_evaluated": 0, "passed_tasks_count": 0}
        mock_report.report_id = "test-report"
        mock_report.engine_version = "0.1.0"
        mock_report.harbor_version = "0.1.0"
        mock_report.task_results = []
        mock_engine.validate_all.return_value = mock_report

        code = main([
            "--config-path", cfg_file.as_posix(),
            "validate",
        ])
        assert code == 0
        _, kwargs = mock_engine_cls.call_args
        assert kwargs["python_bin"] == "custom-python-bin"


def test_15_configured_pinned_commit_used_when_commit_omitted(tmp_path: Path):
    """15. Configured pinned_commits used when --commit is omitted."""
    custom_intake = tmp_path / "configured_intake"
    custom_intake.mkdir(parents=True)
    cfg_file = tmp_path / "test15.toml"
    cfg_file.write_text(
        f"""
[task_factory]
workspace_root = "{tmp_path.as_posix()}"
intake_dir = "{custom_intake.as_posix()}"
default_repo = "click"

[task_factory.pinned_commits]
click = "934813e4d421071a1b3db3973c02fe2721359a6e"
""",
        encoding="utf-8",
    )

    with patch("task_factory.cli.RepositoryIntakeService") as mock_service_cls:
        mock_instance = MagicMock()
        mock_service_cls.return_value = mock_instance
        mock_res = MagicMock()
        mock_res.repository.id = "click"
        mock_res.repository.owner_name = "pallets"
        mock_res.repository.repo_url = "https://github.com/pallets/click.git"
        mock_res.commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
        mock_res.provenance.to_dict.return_value = {}
        mock_instance.intake.return_value = mock_res

        # Omit --commit completely
        code = main([
            "--config-path", cfg_file.as_posix(),
            "intake",
        ])
        assert code == 0
        mock_instance.intake.assert_called_once_with(
            repo_id="click",
            commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
            timeout=180.0,
        )

        # Explicit --commit overrides configured pinned_commit
        code2 = main([
            "--config-path", cfg_file.as_posix(),
            "intake",
            "--commit", "1111111111111111111111111111111111111111",
        ])
        assert code2 == 0
        mock_instance.intake.assert_called_with(
            repo_id="click",
            commit_sha="1111111111111111111111111111111111111111",
            timeout=180.0,
        )


def test_16_fresh_clone_layout_with_gitkeep_validates_cleanly(tmp_path: Path, monkeypatch, capsys):
    """16. Fresh clone with tracked workspace/.gitkeep and workspace/intake/.gitkeep validates cleanly."""
    (tmp_path / "tasks").mkdir()
    (tmp_path / "workspace" / "intake").mkdir(parents=True)
    (tmp_path / "workspace" / ".gitkeep").write_text("", encoding="utf-8")
    (tmp_path / "workspace" / "intake" / ".gitkeep").write_text("", encoding="utf-8")
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "task_factory.toml").write_text(
        """
[task_factory]
workspace_root = "workspace"
tasks_dir = "tasks"
intake_dir = "workspace/intake"
default_repo = "click"
""",
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    code = main(["config", "validate", "--json"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "VALID"
    assert out["errors"] == []
