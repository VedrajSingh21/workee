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

import math
import os
import shutil
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from task_factory.errors import TaskFactoryError
from task_factory.registry import is_approved_repository


class ConfigurationError(TaskFactoryError):
    """Raised when configuration file or resolved settings are invalid."""


DEFAULT_CONFIG_FILES = [
    Path(".taskfactory.toml"),
    Path("config/task_factory.toml"),
    Path("task_factory.toml"),
]

DEFAULT_WORKEE_CONFIG_FILES = [
    Path(".workee.toml"),
    Path("workee.toml"),
    Path("config/workee.toml"),
]


@dataclass(frozen=True)
class WorkeeLocalConfig:
    """Resolved local-first configuration settings for Workee Developer Intelligence."""

    project_root: Path = field(default_factory=lambda: Path("."))
    default_provider: str = "mock"
    default_model: str = "gemini-2.5-flash"
    max_scan_files: int = 5000
    max_scan_depth: int = 12
    config_source: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["project_root"] = self.project_root.as_posix()
        return data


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


def validate_config_structure(
    raw_cfg: Dict[str, Any],
    config_source: Optional[str] = None,
    require_approved_repo: bool = True,
) -> List[str]:
    """
    Validates raw dictionary configuration structure.
    Returns a list of human-actionable error messages (empty if valid).
    """
    errors: List[str] = []

    if not isinstance(raw_cfg, dict):
        return ["Configuration root must be a table/mapping."]

    # Allow [task_factory] and [workee] top-level sections
    allowed_root_keys = {"task_factory", "workee"}
    unknown_root_keys = set(raw_cfg.keys()) - allowed_root_keys
    if unknown_root_keys:
        errors.append(f"Unknown top-level configuration sections: {', '.join(sorted(unknown_root_keys))}")

    workee_sec = raw_cfg.get("workee")
    if workee_sec is not None and not isinstance(workee_sec, dict):
        errors.append("[workee] section must be a table/mapping.")
    elif isinstance(workee_sec, dict):
        allowed_workee_keys = {
            "project_root",
            "default_provider",
            "default_model",
            "max_scan_files",
            "max_scan_depth",
        }
        unknown_w_keys = set(workee_sec.keys()) - allowed_workee_keys
        if unknown_w_keys:
            errors.append(f"Unknown keys in [workee]: {', '.join(sorted(unknown_w_keys))}")
        if "project_root" in workee_sec:
            pr = workee_sec["project_root"]
            if not isinstance(pr, str) or not pr.strip():
                errors.append("Value for 'workee.project_root' must be a non-empty string.")
        if "default_provider" in workee_sec:
            prov = workee_sec["default_provider"]
            if not isinstance(prov, str) or prov.strip().lower() not in {"mock", "gemini", "github", "copilot"}:
                errors.append("Value for 'workee.default_provider' must be 'mock', 'gemini', 'github', or 'copilot'.")
        if "default_model" in workee_sec:
            dm = workee_sec["default_model"]
            if not isinstance(dm, str) or not dm.strip():
                errors.append("Value for 'workee.default_model' must be a non-empty string.")
        for int_key in ("max_scan_files", "max_scan_depth"):
            if int_key in workee_sec:
                iv = workee_sec[int_key]
                if not isinstance(iv, int) or isinstance(iv, bool) or iv <= 0:
                    errors.append(f"Value for 'workee.{int_key}' must be a positive integer, got {iv!r}.")

    factory_sec = raw_cfg.get("task_factory")
    if factory_sec is not None and not isinstance(factory_sec, dict):
        errors.append("[task_factory] section must be a table/mapping.")
        return errors

    if isinstance(factory_sec, dict):
        allowed_factory_keys = {
            "workspace_root",
            "tasks_dir",
            "intake_dir",
            "default_repo",
            "python_bin",
            "timeout_seconds",
            "pinned_commits",
        }
        unknown_keys = set(factory_sec.keys()) - allowed_factory_keys
        if unknown_keys:
            errors.append(f"Unknown keys in [task_factory]: {', '.join(sorted(unknown_keys))}")

        # Check types and values
        for path_key in ("workspace_root", "tasks_dir", "intake_dir"):
            if path_key in factory_sec:
                val = factory_sec[path_key]
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"Value for '{path_key}' must be a non-empty string.")

        if "python_bin" in factory_sec:
            py_val = factory_sec["python_bin"]
            if not isinstance(py_val, str) or not py_val.strip():
                errors.append("Value for 'python_bin' must be a non-empty string.")

        if "timeout_seconds" in factory_sec:
            t_val = factory_sec["timeout_seconds"]
            if (
                not isinstance(t_val, (int, float))
                or isinstance(t_val, bool)
                or math.isnan(t_val)
                or math.isinf(t_val)
                or t_val <= 0
            ):
                errors.append(f"Value for 'timeout_seconds' must be a positive finite number, got {t_val!r}.")

        if "default_repo" in factory_sec:
            d_repo = factory_sec["default_repo"]
            if not isinstance(d_repo, str) or not d_repo.strip():
                errors.append("Value for 'default_repo' must be a non-empty string.")
            elif require_approved_repo and not is_approved_repository(d_repo):
                errors.append(f"Configured default repository '{d_repo}' is not an approved repository ID.")

        if "pinned_commits" in factory_sec:
            p_commits = factory_sec["pinned_commits"]
            if not isinstance(p_commits, dict):
                errors.append("[task_factory.pinned_commits] must be a table/mapping of repo_id to commit SHA.")
            else:
                for r_id, sha in p_commits.items():
                    if require_approved_repo and not is_approved_repository(r_id):
                        errors.append(f"Pinned repository '{r_id}' is not an approved repository ID.")
                    if (
                        not isinstance(sha, str)
                        or len(sha) != 40
                        or not all(c in "0123456789abcdefABCDEF" for c in sha)
                    ):
                        errors.append(
                            f"Commit SHA for repository '{r_id}' is not a valid 40-char hex string: {sha}"
                        )

    return errors


def load_config(
    config_path: Optional[Path | str] = None,
    cli_overrides: Optional[Dict[str, Any]] = None,
    base_dir: Optional[Path | str] = None,
    require_approved_repo: bool = True,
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

    # Validate raw structure if loaded from file
    if raw_cfg:
        structural_errors = validate_config_structure(
            raw_cfg,
            config_source=resolved_source,
            require_approved_repo=require_approved_repo,
        )
        if structural_errors:
            raise ConfigurationError(
                f"Configuration file {resolved_source} is invalid:\n"
                + "\n".join(f"  - {e}" for e in structural_errors)
            )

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

    # Apply CLI overrides if present (CLI > Config > Defaults)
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
    if overrides.get("timeout_seconds"):
        timeout_sec = float(overrides["timeout_seconds"])

    # Validate settings
    workspace_path = Path(workspace_val)
    tasks_path = Path(tasks_val)
    intake_path = Path(intake_val)

    if require_approved_repo and default_repo and not is_approved_repository(default_repo):
        raise ConfigurationError(
            f"Configured default repository '{default_repo}' is not an approved repository ID."
        )

    for r_id, sha in pinned_commits.items():
        if require_approved_repo and not is_approved_repository(r_id):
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


def validate_configuration(
    config_path: Optional[Path | str] = None,
    base_dir: Optional[Path | str] = None,
) -> Tuple[bool, List[str], Optional[TaskFactoryConfig]]:
    """
    Validates configuration file syntax, structure, paths, repository IDs,
    commit SHAs, python executable, and timeout.
    Returns (is_valid, errors, resolved_config).
    Does NOT modify repository state or create missing directories.
    """
    errors: List[str] = []
    base = Path(base_dir) if base_dir else Path.cwd()
    target_path: Optional[Path] = None
    resolved_source: Optional[str] = None
    raw_cfg: Dict[str, Any] = {}

    if config_path:
        p = Path(config_path)
        if not p.is_file():
            return False, [f"Specified configuration file does not exist: {p}"], None
        target_path = p
    else:
        for candidate in DEFAULT_CONFIG_FILES:
            tp = base / candidate if not candidate.is_absolute() else candidate
            if tp.is_file():
                target_path = tp
                break

    if target_path:
        resolved_source = target_path.resolve().as_posix()
        try:
            raw_cfg = tomllib.loads(target_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return False, [f"Failed to parse configuration file {target_path}: {exc}"], None

        structural_errors = validate_config_structure(raw_cfg, config_source=resolved_source)
        errors.extend(structural_errors)

    cfg: Optional[TaskFactoryConfig] = None
    try:
        cfg = load_config(config_path=config_path, base_dir=base_dir)
    except ConfigurationError as exc:
        exc_str = str(exc)
        if not any(err in exc_str for err in errors):
            errors.append(exc_str)

    if cfg is not None:
        # Check tasks_dir exists and is a directory
        if not cfg.tasks_dir.is_dir():
            errors.append(f"Tasks directory does not exist or is not a directory: {cfg.tasks_dir}")

        # Check workspace directory exists or is valid
        if not cfg.workspace_root.is_dir():
            errors.append(f"Workspace directory does not exist or is not a directory: {cfg.workspace_root}")

        # Check intake directory exists or is valid
        if not cfg.intake_dir.is_dir():
            errors.append(f"Intake directory does not exist or is not a directory: {cfg.intake_dir}")

        # Check Python executable
        if not shutil.which(cfg.python_bin) and not Path(cfg.python_bin).is_file():
            errors.append(f"Configured Python executable '{cfg.python_bin}' was not found on PATH or as an executable file.")

        # Check default repository is approved
        if not is_approved_repository(cfg.default_repo):
            errors.append(f"Configured default repository '{cfg.default_repo}' is not an approved repository ID.")

        # Check timeout is positive finite number
        if (
            not isinstance(cfg.timeout_seconds, (int, float))
            or math.isnan(cfg.timeout_seconds)
            or math.isinf(cfg.timeout_seconds)
            or cfg.timeout_seconds <= 0
        ):
            errors.append(f"Configured timeout_seconds must be a positive finite number, got {cfg.timeout_seconds!r}.")

        # Check pinned commits
        for r_id, sha in cfg.pinned_commits.items():
            if not is_approved_repository(r_id):
                errors.append(f"Configured pinned repository '{r_id}' is not an approved repository ID.")
            if len(sha) != 40 or not all(c in "0123456789abcdefABCDEF" for c in sha):
                errors.append(f"Configured commit SHA for repository '{r_id}' is not a valid 40-char hex string: {sha}")

    is_valid = len(errors) == 0
    return is_valid, errors, cfg


def load_workee_config(
    config_path: Optional[Path | str] = None,
    cli_overrides: Optional[Dict[str, Any]] = None,
    base_dir: Optional[Path | str] = None,
) -> WorkeeLocalConfig:
    """
    Loads local-first Workee configuration without requiring an approved benchmark repository.

    Precedence: CLI overrides > .workee.toml / workee.toml / config/workee.toml > defaults.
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
        for candidate in DEFAULT_WORKEE_CONFIG_FILES + DEFAULT_CONFIG_FILES:
            target = base / candidate if not candidate.is_absolute() else candidate
            if target.is_file():
                try:
                    raw_cfg = tomllib.loads(target.read_text(encoding="utf-8"))
                    resolved_source = target.resolve().as_posix()
                    break
                except Exception as exc:
                    raise ConfigurationError(f"Failed to parse discovered configuration file {target}: {exc}") from exc

    if raw_cfg:
        structural_errors = validate_config_structure(
            raw_cfg,
            config_source=resolved_source,
            require_approved_repo=False,
        )
        if structural_errors:
            raise ConfigurationError(
                f"Configuration file {resolved_source} is invalid:\n"
                + "\n".join(f"  - {e}" for e in structural_errors)
            )

    defaults = WorkeeLocalConfig()
    workee_sec = raw_cfg.get("workee", {}) if isinstance(raw_cfg.get("workee"), dict) else {}

    project_root_val = workee_sec.get("project_root", defaults.project_root)
    default_provider = str(workee_sec.get("default_provider", defaults.default_provider)).strip().lower()
    default_model = str(workee_sec.get("default_model", defaults.default_model)).strip()
    max_scan_files = int(workee_sec.get("max_scan_files", defaults.max_scan_files))
    max_scan_depth = int(workee_sec.get("max_scan_depth", defaults.max_scan_depth))

    overrides = cli_overrides or {}
    if overrides.get("project_root"):
        project_root_val = overrides["project_root"]
    if overrides.get("provider"):
        default_provider = str(overrides["provider"]).strip().lower()
    if overrides.get("model"):
        default_model = str(overrides["model"]).strip()
    if overrides.get("max_files") is not None:
        max_scan_files = int(overrides["max_files"])
    if overrides.get("max_depth") is not None:
        max_scan_depth = int(overrides["max_depth"])

    return WorkeeLocalConfig(
        project_root=Path(project_root_val),
        default_provider=default_provider,
        default_model=default_model,
        max_scan_files=max_scan_files,
        max_scan_depth=max_scan_depth,
        config_source=resolved_source,
    )
