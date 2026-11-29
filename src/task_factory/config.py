"""
Configuration management for Coding Task Factory.

Provides hierarchical configuration resolution with explicit precedence:
    CLI Arguments > Project Configuration (.taskfactory.toml or config/task_factory.toml) > Documented Defaults

Invariants:
- Deterministic resolution.
- Never stores or accepts secrets.
- Validates repository IDs, paths, and settings fail-closed.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from task_factory.errors import TaskFactoryError
from task_factory.registry import is_approved_repository


class ConfigurationError(TaskFactoryError):
    """Raised when configuration file or resolved settings are invalid."""


DEFAULT_CONFIG_FILES = [
    Path(".taskfactory.toml"),
    Path("config/task_factory.toml"),
    Path("task_factory.toml"),
]


@dataclass(frozen=True)
class TaskFactoryConfig:
    """Resolved configuration settings for Task Factory."""

    workspace_root: Path = field(default_factory=lambda: Path("workspace"))
    tasks_dir: Path = field(default_factory=lambda: Path("tasks"))
    intake_dir: Path = field(default_factory=lambda: Path("workspace/intake"))
    default_repo: str = "click"
    pinned_commits: Dict[str, str] = field(
        default_factory=lambda: {
            "click": "934813e4d421071a1b3db3973c02fe2721359a6e",
        }
    )
    python_bin: str = "python"
    timeout_seconds: float = 180.0
    config_source: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["workspace_root"] = self.workspace_root.as_posix()
        data["tasks_dir"] = self.tasks_dir.as_posix()
        data["intake_dir"] = self.intake_dir.as_posix()
        return data


def load_config(
    config_path: Optional[Path | str] = None,
    cli_overrides: Optional[Dict[str, Any]] = None,
    base_dir: Optional[Path | str] = None,
) -> TaskFactoryConfig:
    """
    Loads and resolves configuration using strict precedence:
    1. CLI overrides
    2. Explicit or discovered TOML configuration file
    3. Documented default settings
    """
    base = Path(base_dir) if base_dir else Path.cwd()
    raw_cfg: Dict[str, Any] = {}
    resolved_source: Optional[str] = None

    if config_path:
        p = Path(config_path)
        if not p.is_file():
            raise ConfigurationError(f"Specified configuration file does not exist: {p}")
        try:
            raw_cfg = tomllib.loads(p.read_text(encoding="utf-8"))
            resolved_source = p.resolve().as_posix()
        except Exception as exc:
            raise ConfigurationError(f"Failed to parse configuration file {p}: {exc}") from exc
    else:
        for candidate in DEFAULT_CONFIG_FILES:
            target = base / candidate if not candidate.is_absolute() else candidate
            if target.is_file():
                try:
                    raw_cfg = tomllib.loads(target.read_text(encoding="utf-8"))
                    resolved_source = target.resolve().as_posix()
                    break
                except Exception as exc:
                    raise ConfigurationError(f"Failed to parse discovered configuration file {target}: {exc}") from exc

    # Base defaults
    defaults = TaskFactoryConfig()

    # Extract sections from TOML
    factory_sec = raw_cfg.get("task_factory", {}) if isinstance(raw_cfg.get("task_factory"), dict) else {}
    workspace_val = factory_sec.get("workspace_root", defaults.workspace_root)
    tasks_val = factory_sec.get("tasks_dir", defaults.tasks_dir)
    intake_val = factory_sec.get("intake_dir", defaults.intake_dir)
    default_repo = factory_sec.get("default_repo", defaults.default_repo)
    python_bin = factory_sec.get("python_bin", defaults.python_bin)
    timeout_sec = float(factory_sec.get("timeout_seconds", defaults.timeout_seconds))

    pinned_commits = dict(defaults.pinned_commits)
    if "pinned_commits" in factory_sec and isinstance(factory_sec["pinned_commits"], dict):
        pinned_commits.update(factory_sec["pinned_commits"])

    # Apply CLI overrides if present
    overrides = cli_overrides or {}
    if overrides.get("workspace"):
        workspace_val = overrides["workspace"]
    if overrides.get("tasks_dir"):
        tasks_val = overrides["tasks_dir"]
    if overrides.get("intake_dir"):
        intake_val = overrides["intake_dir"]
    if overrides.get("repo"):
        default_repo = overrides["repo"]
    if overrides.get("python_bin"):
        python_bin = overrides["python_bin"]

    # Validate settings
    workspace_path = Path(workspace_val)
    tasks_path = Path(tasks_val)
    intake_path = Path(intake_val)

    if default_repo and not is_approved_repository(default_repo):
        raise ConfigurationError(
            f"Configured default repository '{default_repo}' is not an approved repository ID."
        )

    for r_id, sha in pinned_commits.items():
        if not is_approved_repository(r_id):
            raise ConfigurationError(f"Configured pinned repository '{r_id}' is not an approved repository ID.")
        if len(sha) != 40 or not all(c in "0123456789abcdefABCDEF" for c in sha):
            raise ConfigurationError(
                f"Configured commit SHA for repository '{r_id}' is not a valid 40-char hex string: {sha}"
            )

    return TaskFactoryConfig(
        workspace_root=workspace_path,
        tasks_dir=tasks_path,
        intake_dir=intake_path,
        default_repo=default_repo,
        pinned_commits=pinned_commits,
        python_bin=python_bin,
        timeout_seconds=timeout_sec,
        config_source=resolved_source,
    )
