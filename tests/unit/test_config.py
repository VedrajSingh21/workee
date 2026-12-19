"""
Unit tests for configuration loading, precedence, and validation in Task Factory.
"""

from pathlib import Path
import pytest

from task_factory.config import (
    ConfigurationError,
    TaskFactoryConfig,
    load_config,
)


def test_default_config_resolution():
    cfg = load_config(config_path=None, base_dir=Path("."))
    assert cfg.default_repo == "click"
    assert "click" in cfg.pinned_commits
    assert cfg.pinned_commits["click"] == "934813e4d421071a1b3db3973c02fe2721359a6e"
    assert cfg.workspace_root == Path("workspace")
    assert cfg.tasks_dir == Path("tasks")


def test_cli_overrides_precedence(tmp_path: Path):
    cfg_file = tmp_path / "custom.toml"
    cfg_file.write_text("""
[task_factory]
workspace_root = "custom_workspace"
default_repo = "zod"
""", encoding="utf-8")

    # Override default_repo via CLI
    overrides = {
        "repo": "click",
        "workspace": "cli_workspace",
    }
    cfg = load_config(config_path=cfg_file, cli_overrides=overrides)
    assert cfg.workspace_root == Path("cli_workspace")
    assert cfg.default_repo == "click"


def test_invalid_unapproved_repository_rejected(tmp_path: Path):
    cfg_file = tmp_path / "invalid_repo.toml"
    cfg_file.write_text("""
[task_factory]
default_repo = "unapproved_repo_xyz"
""", encoding="utf-8")

    with pytest.raises(ConfigurationError) as exc:
        load_config(config_path=cfg_file)
    assert "not an approved repository ID" in str(exc.value)


def test_invalid_commit_sha_rejected(tmp_path: Path):
    cfg_file = tmp_path / "invalid_sha.toml"
    cfg_file.write_text("""
[task_factory.pinned_commits]
click = "invalid_short_sha"
""", encoding="utf-8")

    with pytest.raises(ConfigurationError) as exc:
        load_config(config_path=cfg_file)
    assert "not a valid 40-char hex string" in str(exc.value)


def test_nonexistent_config_file_rejected(tmp_path: Path):
    nonexistent = tmp_path / "does_not_exist.toml"
    with pytest.raises(ConfigurationError) as exc:
        load_config(config_path=nonexistent)
    assert "does not exist" in str(exc.value)


def test_load_config_allows_unapproved_repo_when_decoupled(tmp_path: Path):
    cfg_file = tmp_path / "local.toml"
    cfg_file.write_text(
        '[task_factory]\ndefault_repo = "my_custom_local_app"\n',
        encoding="utf-8",
    )
    cfg = load_config(config_path=cfg_file, require_approved_repo=False)
    assert cfg.default_repo == "my_custom_local_app"


def test_load_workee_config_from_toml_and_overrides(tmp_path: Path):
    from task_factory.config import load_workee_config

    cfg_file = tmp_path / ".workee.toml"
    cfg_file.write_text(
        '[workee]\n'
        'project_root = "app"\n'
        'default_provider = "gemini"\n'
        'default_model = "gemini-2.5-pro"\n'
        'max_scan_files = 250\n'
        'max_scan_depth = 4\n',
        encoding="utf-8",
    )

    cfg = load_workee_config(base_dir=tmp_path)
    assert cfg.project_root == Path("app")
    assert cfg.default_provider == "gemini"
    assert cfg.default_model == "gemini-2.5-pro"
    assert cfg.max_scan_files == 250
    assert cfg.max_scan_depth == 4

    overridden = load_workee_config(
        base_dir=tmp_path,
        cli_overrides={"max_files": 50, "provider": "mock"},
    )
    assert overridden.max_scan_files == 50
    assert overridden.default_provider == "mock"


def test_load_workee_config_rejects_invalid_values(tmp_path: Path):
    from task_factory.config import load_workee_config

    bad_file = tmp_path / ".workee.toml"
    bad_file.write_text(
        '[workee]\ndefault_provider = "invalid_llm"\nmax_scan_files = 0\n',
        encoding="utf-8",
    )
    with pytest.raises(ConfigurationError) as exc:
        load_workee_config(config_path=bad_file)
    assert "default_provider" in str(exc.value)
    assert "max_scan_files" in str(exc.value)


def test_cli_scan_respects_workee_toml_limits(tmp_path: Path, capsys):
    import json
    from task_factory.cli import main

    proj = tmp_path / "proj"
    proj.mkdir()
    for idx in range(6):
        (proj / f"mod_{idx}.py").write_text(f"X = {idx}\n", encoding="utf-8")

    cfg_file = tmp_path / ".workee.toml"
    cfg_file.write_text("[workee]\nmax_scan_files = 2\n", encoding="utf-8")

    code = main(["--config-path", str(cfg_file), "scan", str(proj), "--json"])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["structure"]["truncated"] is True
    assert data["limits_applied"]["max_files"] == 2
