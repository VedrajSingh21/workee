"""
Base classes and context definitions for quality gates.
"""

from __future__ import annotations

import datetime
import os
import platform
import shutil
import subprocess
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..models import FailureClassification, GateResult, GateState, TaskPackageManifest


@dataclass
class TaskValidationContext:
    """Execution context provided to each quality gate during task validation."""

    task_dir: Path
    task_manifest: TaskPackageManifest
    intake_dir: Path
    workspace_root: Path
    python_bin: str
    timeout_seconds: float = 180.0
    all_task_manifests: List[TaskPackageManifest] = field(default_factory=list)
    previous_results: Dict[str, GateResult] = field(default_factory=dict)
    options: Dict[str, Any] = field(default_factory=dict)


class BaseQualityGate(ABC):
    """Abstract base class for all validation quality gates."""

    gate_id: str
    gate_name: str
    is_mandatory: bool = True
    dependencies: List[str] = []

    def check_prerequisites(self, context: TaskValidationContext) -> Optional[GateResult]:
        """Verifies all gate prerequisites passed; returns a BLOCKED GateResult if any failed."""
        now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        for dep in self.dependencies:
            dep_res = context.previous_results.get(dep)
            if dep_res is None or dep_res.state != GateState.PASS:
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.BLOCKED,
                    is_mandatory=self.is_mandatory,
                    execution_command="",
                    start_time_utc=now_utc,
                    end_time_utc=now_utc,
                    duration_seconds=0.0,
                    failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                    failure_message=f"Prerequisite gate '{dep}' did not pass (state: {dep_res.state.value if dep_res else 'NOT_FOUND'}).",
                )
        return None

    def execute(self, context: TaskValidationContext) -> GateResult:
        """Executes the gate with automatic prerequisite checking, timing, and error handling."""
        blocked_result = self.check_prerequisites(context)
        if blocked_result is not None:
            return blocked_result

        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        try:
            result = self.run_gate(context)
            return result
        except Exception as exc:
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            duration = time.monotonic() - start_ts
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.ERROR,
                is_mandatory=self.is_mandatory,
                execution_command="",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=duration,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=f"Unexpected exception during gate execution: {exc}",
            )

    @abstractmethod
    def run_gate(self, context: TaskValidationContext) -> GateResult:
        """Concrete gate execution logic."""


def _is_executable_usable(
    executable: Path,
    probe_args: tuple[str, ...] = ("--version",),
    timeout_seconds: float = 5.0,
) -> bool:
    """Return True if an optional executable starts and exits 0 within timeout."""
    try:
        proc = subprocess.run(
            [str(executable), *probe_args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout_seconds,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def build_gate_subprocess_environment(base_env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """
    Constructs an explicit, deterministic environment contract for validation subprocesses.

    Invariants:
    1. Inherits current system environment variables.
    2. Explicitly sets PYTHONPATH=src for intake / worktree execution.
    3. On Windows, if a POSIX pager binary ('cat') is available (e.g. in Git's usr/bin)
       and actually executable, includes it in PATH so upstream external pager execution
       paths are realistically exercised.
    4. Ensures non-interactive headless subprocesses have TERM set (defaulting to 'dumb'
       only when unset), preventing unintended interactive terminal pager fallbacks.
    """
    env = dict(base_env if base_env is not None else os.environ)
    env["PYTHONPATH"] = "src"

    if platform.system() == "Windows" and not shutil.which("cat", path=env.get("PATH")):
        git_usr_bin = Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "Git" / "usr" / "bin"
        cat_exe = git_usr_bin / "cat.exe"
        if cat_exe.is_file() and _is_executable_usable(cat_exe):
            cur_path = env.get("PATH", "")
            env["PATH"] = str(git_usr_bin.resolve()) + os.pathsep + cur_path

    env["TERM"] = env.get("TERM", "dumb")
    return env


def build_g4_allowlisted_env(
    *,
    home_dir: str,
    tmp_dir: str,
    pythonpath: str = "src",
    path_env: Optional[str] = None,
) -> Dict[str, str]:
    """
    Constructs a strictly allowlisted environment for G4 blind-solver and verification
    subprocesses. NEVER inherits or copies os.environ, host secrets, or API keys.
    """
    safe_path = path_env if path_env is not None else "/usr/local/bin:/usr/bin:/bin"
    return {
        "PATH": safe_path,
        "PYTHONPATH": pythonpath,
        "HOME": home_dir,
        "TMPDIR": tmp_dir,
        "TEMP": tmp_dir,
        "TMP": tmp_dir,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TERM": "dumb",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
        "PIP_NO_CACHE_DIR": "1",
    }
