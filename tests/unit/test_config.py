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
