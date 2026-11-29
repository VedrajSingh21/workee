"""
G1 — NOP / No-Solution Validation Gate (Mandatory).
Verifies that the target feature is genuinely absent in the baseline Click checkout.
Confirms behavioral test failures while distinguishing them from syntax, import, or infrastructure crashes.
"""

from __future__ import annotations

import datetime
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Tuple

from task_factory.git import run_git

from ..models import FailureClassification, GateResult, GateState
from ..taxonomy import classify_test_failure
from .base import BaseQualityGate, TaskValidationContext


class NopValidationGate(BaseQualityGate):
    """G1: Confirms feature-under-test genuinely fails behaviorally on unpatched baseline."""

    gate_id = "G1"
    gate_name = "NOP / No-Solution Validation"
    is_mandatory = True
    dependencies = ["G0"]

    def run_gate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        task_dir = context.task_dir
        tests_dir = task_dir / "tests"
        test_files = list(tests_dir.glob("test_*.py"))
        if not test_files:
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.FAIL,
                is_mandatory=self.is_mandatory,
                execution_command="find tests/test_*.py",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=f"No test files found in {tests_dir}",
            )

        test_file = test_files[0]
        test_content = test_file.read_text(encoding="utf-8")

        # 1. Ephemeral worktree isolation for unpatched baseline execution
        with tempfile.TemporaryDirectory() as td:
            wt_path = Path(td) / "wt"
            run_git(
                ["worktree", "add", "--detach", str(wt_path), context.task_manifest.base_commit],
                cwd=context.intake_dir,
                timeout=60.0,
            )
            try:
                # Copy test file into worktree tests/ directory
                target_test = wt_path / "tests" / test_file.name
                target_test.write_text(test_content, encoding="utf-8")

                cmd = [
                    context.python_bin,
                    "-m",
                    "pytest",
                    f"tests/{test_file.name}",
                    "-v",
                    "-W",
                    "ignore::DeprecationWarning",
                ]
                proc = subprocess.run(
                    cmd,
                    cwd=wt_path,
                    capture_output=True,
                    text=True,
                    env={**os.environ, "PYTHONPATH": "src"},
                    timeout=90.0,
                )

                collected, passed, failed = self._parse_pytest_summary(proc.stdout)
                failure_class = classify_test_failure(
                    proc.stdout,
                    proc.stderr,
                    proc.returncode,
                    is_nop_context=True,
                )

                # NOP Acceptance Criteria:
                # 1. Non-zero exit code
                # 2. At least one behavioral test failure
                # 3. Exactly classified as INTENDED_BEHAVIORAL_FAILURE
                # 4. Zero syntax, import, or collection errors
                is_valid_behavioral_nop = (
                    proc.returncode != 0
                    and failed > 0
                    and failure_class == FailureClassification.INTENDED_BEHAVIORAL_FAILURE
                )

                metrics: Dict[str, Any] = {
                    "tests_collected": collected,
                    "tests_passed": passed,
                    "tests_failed": failed,
                    "exit_code": proc.returncode,
                    "behavioral_failure_detected": is_valid_behavioral_nop,
                    "failure_classification": failure_class.value,
                }

                # Check for existing Harbor NOP job evidence if present
                harbor_evidence = self._check_harbor_nop_evidence(context.workspace_root, context.task_manifest.task_name)
                metrics.update(harbor_evidence)

                end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
                duration = time.monotonic() - start_ts

                if is_valid_behavioral_nop:
                    return GateResult(
                        gate_id=self.gate_id,
                        gate_name=self.gate_name,
                        state=GateState.PASS,
                        is_mandatory=self.is_mandatory,
                        execution_command=f"PYTHONPATH=src {' '.join(cmd)}",
                        start_time_utc=start_time_utc,
                        end_time_utc=end_time_utc,
                        duration_seconds=duration,
                        exit_code=proc.returncode,
                        failure_classification=FailureClassification.NONE,
                        metrics=metrics,
                        stdout_summary=proc.stdout[-500:] if proc.stdout else "",
                        stderr_summary=proc.stderr[-500:] if proc.stderr else "",
                        details={
                            "nop_verdict": "VERIFIED_BEHAVIORAL_GAP",
                            "message": f"Feature is confirmed absent in baseline. {failed} tests failed behaviorally as expected.",
                        },
                    )
                else:
                    msg = (
                        f"NOP validation failed: expected intended behavioral failure, "
                        f"but got exit_code={proc.returncode}, failed={failed}, "
                        f"classification={failure_class.value}"
                    )
                    return GateResult(
                        gate_id=self.gate_id,
                        gate_name=self.gate_name,
                        state=GateState.FAIL,
                        is_mandatory=self.is_mandatory,
                        execution_command=f"PYTHONPATH=src {' '.join(cmd)}",
                        start_time_utc=start_time_utc,
                        end_time_utc=end_time_utc,
                        duration_seconds=duration,
                        exit_code=proc.returncode,
                        failure_classification=failure_class,
                        failure_message=msg,
                        metrics=metrics,
                        stdout_summary=proc.stdout[-500:] if proc.stdout else "",
                        stderr_summary=proc.stderr[-500:] if proc.stderr else "",
                    )
            finally:
                run_git(
                    ["worktree", "remove", "--force", str(wt_path)],
                    cwd=context.intake_dir,
                    timeout=30.0,
                )

    def _parse_pytest_summary(self, stdout: str) -> Tuple[int, int, int]:
        """Parses collected, passed, failed counts from pytest summary output."""
        collected = 0
        coll_match = re.search(r"collected (\d+) items", stdout)
        if coll_match:
            collected = int(coll_match.group(1))

        passed = 0
        failed = 0

        # Pattern: "= 1 failed, 11 passed in 0.50s ="
        summary_match = re.search(r"=+\s*(.*?)\s+in\s+[\d\.]+s\s*=+", stdout)
        if summary_match:
            parts_str = summary_match.group(1)
            p_match = re.search(r"(\d+)\s+passed", parts_str)
            if p_match:
                passed = int(p_match.group(1))
            f_match = re.search(r"(\d+)\s+failed", parts_str)
            if f_match:
                failed = int(f_match.group(1))

        if collected == 0 and (passed > 0 or failed > 0):
            collected = passed + failed

        return collected, passed, failed

    def _check_harbor_nop_evidence(self, workspace_root: Path, task_name: str) -> Dict[str, Any]:
        """Checks for containerized Harbor NOP job results under jobs/."""
        jobs_dir = workspace_root / "jobs"
        if not jobs_dir.is_dir():
            return {"harbor_nop_trial": "NOT_RUN", "harbor_nop_rationale": "No jobs directory present"}

        # Search for nop jobs
        for job_path in jobs_dir.glob("*nop*"):
            if not job_path.is_dir():
                continue
            for child in job_path.iterdir():
                if child.is_dir() and (child / "result.json").is_file():
                    import json
                    try:
                        res = json.loads((child / "result.json").read_text(encoding="utf-8"))
                        if res.get("task_name") == task_name:
                            reward = res.get("verifier_result", {}).get("rewards", {}).get("reward", 0.0)
                            return {
                                "harbor_nop_trial": "RECORDED",
                                "harbor_nop_reward": reward,
                                "harbor_nop_job": job_path.name,
                            }
                    except Exception:
                        pass

        return {
            "harbor_nop_trial": "NOT_RUN",
            "harbor_nop_rationale": "Official Harbor NOP container trial not executed locally (Docker engine required in CI runner)",
        }
