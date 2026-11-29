"""Test execution runner for G1 NOP and G2 Oracle validation."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..errors import TaskFactoryError
from ..git import run_git
from .models import ExecutionPhase, TaskTestValidationResult, TestSuiteDefinition


class FeatureTestRunner:
    """Executes feature test suites in ephemeral git worktrees for G1 NOP and G2 Oracle."""

    def __init__(
        self,
        workspace_root: Path,
        intake_dir: Path,
        python_bin: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ):
        self.workspace_root = workspace_root
        self.intake_dir = intake_dir
        self.python_bin = python_bin or sys.executable
        self.timeout_seconds = float(timeout_seconds) if timeout_seconds is not None else 60.0

    def run_validation(
        self,
        suite: TestSuiteDefinition,
        solution_patch_path: Optional[Path] = None,
    ) -> Tuple[TaskTestValidationResult, Optional[TaskTestValidationResult]]:
        """Performs G1 NOP and optional G2 Oracle validation."""
        g1_result = self._execute_g1_nop(suite)

        g2_result: Optional[TaskTestValidationResult] = None
        if solution_patch_path and solution_patch_path.is_file():
            g2_result = self._execute_g2_oracle(suite, solution_patch_path)

        return g1_result, g2_result

    def _execute_g1_nop(self, suite: TestSuiteDefinition) -> TaskTestValidationResult:
        """Executes feature tests against unpatched baseline. Must fail behaviorally."""
        with tempfile.TemporaryDirectory() as td:
            wt_path = Path(td) / "wt"
            run_git(
                ["worktree", "add", "--detach", str(wt_path), suite.base_commit],
                cwd=self.intake_dir,
                timeout=60.0,
            )
            try:
                # Copy test file into worktree tests/ directory
                target_test = wt_path / "tests" / suite.test_module_filename
                target_test.write_text(suite.test_module_content, encoding="utf-8")

                cmd = [
                    self.python_bin,
                    "-m",
                    "pytest",
                    f"tests/{suite.test_module_filename}",
                    "-v",
                ]
                proc = subprocess.run(
                    cmd,
                    cwd=wt_path,
                    capture_output=True,
                    text=True,
                    env={**os.environ, "PYTHONPATH": "src"},
                    timeout=self.timeout_seconds,
                )

                collected, passed, failed = self._parse_pytest_summary(proc.stdout)
                # Valid NOP requirement:
                # 1. Non-zero exit code
                # 2. At least one behavioral assertion failure
                # 3. No syntax or import collection errors
                is_valid_nop = (proc.returncode != 0) and (failed > 0) and ("SyntaxError" not in proc.stderr) and ("ImportError" not in proc.stderr)

                return TaskTestValidationResult(
                    task_id=suite.task_id,
                    phase=ExecutionPhase.G1_NOP,
                    passed=is_valid_nop,
                    collected_count=collected,
                    passed_count=passed,
                    failed_count=failed,
                    skipped_count=0,
                    exit_code=proc.returncode,
                    failure_details=self._extract_failure_snippets(proc.stdout),
                    stdout_summary=proc.stdout[-500:] if proc.stdout else "",
                    stderr_summary=proc.stderr[-500:] if proc.stderr else "",
                )
            finally:
                run_git(
                    ["worktree", "remove", "--force", str(wt_path)],
                    cwd=self.intake_dir,
                    timeout=30.0,
                )

    def _execute_g2_oracle(
        self, suite: TestSuiteDefinition, patch_path: Path
    ) -> TaskTestValidationResult:
        """Executes feature tests against patched baseline. Must pass 100%."""
        with tempfile.TemporaryDirectory() as td:
            wt_path = Path(td) / "wt"
            run_git(
                ["worktree", "add", "--detach", str(wt_path), suite.base_commit],
                cwd=self.intake_dir,
                timeout=60.0,
            )
            try:
                # Apply reference solution patch
                patch_proc = subprocess.run(
                    ["git", "apply", str(patch_path)],
                    cwd=wt_path,
                    capture_output=True,
                    text=True,
                    timeout=30.0,
                )
                if patch_proc.returncode != 0:
                    return TaskTestValidationResult(
                        task_id=suite.task_id,
                        phase=ExecutionPhase.G2_ORACLE,
                        passed=False,
                        collected_count=0,
                        passed_count=0,
                        failed_count=1,
                        skipped_count=0,
                        exit_code=patch_proc.returncode,
                        failure_details=[{"error": f"Patch application failed: {patch_proc.stderr}"}],
                        stdout_summary="",
                        stderr_summary=patch_proc.stderr,
                    )

                # Write feature tests
                target_test = wt_path / "tests" / suite.test_module_filename
                target_test.write_text(suite.test_module_content, encoding="utf-8")

                cmd = [
                    self.python_bin,
                    "-m",
                    "pytest",
                    f"tests/{suite.test_module_filename}",
                    "-v",
                ]
                proc = subprocess.run(
                    cmd,
                    cwd=wt_path,
                    capture_output=True,
                    text=True,
                    env={**os.environ, "PYTHONPATH": "src"},
                    timeout=self.timeout_seconds,
                )

                collected, passed, failed = self._parse_pytest_summary(proc.stdout)
                is_valid_oracle = (proc.returncode == 0) and (failed == 0) and (passed == len(suite.cases))

                return TaskTestValidationResult(
                    task_id=suite.task_id,
                    phase=ExecutionPhase.G2_ORACLE,
                    passed=is_valid_oracle,
                    collected_count=collected,
                    passed_count=passed,
                    failed_count=failed,
                    skipped_count=0,
                    exit_code=proc.returncode,
                    failure_details=self._extract_failure_snippets(proc.stdout) if proc.returncode != 0 else [],
                    stdout_summary=proc.stdout[-500:] if proc.stdout else "",
                    stderr_summary=proc.stderr[-500:] if proc.stderr else "",
                )
            finally:
                run_git(
                    ["worktree", "remove", "--force", str(wt_path)],
                    cwd=self.intake_dir,
                    timeout=30.0,
                )

    def _parse_pytest_summary(self, stdout: str) -> Tuple[int, int, int]:
        """Parses pytest summary line for collected, passed, and failed counts."""
        passed = 0
        failed = 0
        collected = 0

        collected_m = re.search(r"collected (\d+) items?", stdout)
        if collected_m:
            collected = int(collected_m.group(1))

        passed_m = re.search(r"(\d+) passed", stdout)
        if passed_m:
            passed = int(passed_m.group(1))

        failed_m = re.search(r"(\d+) failed", stdout)
        if failed_m:
            failed = int(failed_m.group(1))

        return collected, passed, failed

    def _extract_failure_snippets(self, stdout: str) -> List[Dict[str, Any]]:
        """Extracts failure headers from pytest output."""
        failures = []
        for line in stdout.splitlines():
            if line.startswith("FAILED "):
                failures.append({"failure": line.strip()})
        return failures
