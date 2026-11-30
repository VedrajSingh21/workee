"""
G1 — NOP / No-Solution Validation Gate (Mandatory).
Verifies that the target feature is genuinely absent in the baseline Click checkout across
all applicable test files.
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
from typing import Any, Dict, List, Tuple

from task_factory.git import run_git

from ..models import FailureClassification, GateResult, GateState
from ..taxonomy import classify_test_failure
from .base import BaseQualityGate, TaskValidationContext, build_gate_subprocess_environment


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
        test_files = sorted(tests_dir.glob("test_*.py"))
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
                failure_classification=FailureClassification.COLLECTION_ERROR,
                failure_message=f"No test files found in {tests_dir}; collection failure cannot be treated as valid NOP.",
            )

        # 1. Ephemeral worktree isolation for unpatched baseline execution
        with tempfile.TemporaryDirectory() as td:
            wt_path = Path(td) / "wt"
            run_git(
                ["worktree", "add", "--detach", str(wt_path), context.task_manifest.base_commit],
                cwd=context.intake_dir,
                timeout=60.0,
            )
            try:
                # 2. Verify that worktree is unpatched and clean
                status_proc = subprocess.run(
                    ["git", "status", "--porcelain"],
                    cwd=wt_path,
                    capture_output=True,
                    text=True,
                    timeout=15.0,
                )
                if status_proc.stdout.strip():
                    end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    return GateResult(
                        gate_id=self.gate_id,
                        gate_name=self.gate_name,
                        state=GateState.FAIL,
                        is_mandatory=self.is_mandatory,
                        execution_command="git status --porcelain",
                        start_time_utc=start_time_utc,
                        end_time_utc=end_time_utc,
                        duration_seconds=time.monotonic() - start_ts,
                        failure_classification=FailureClassification.INTEGRITY_FAILURE,
                        failure_message=f"Worktree baseline is dirty before NOP execution: {status_proc.stdout.strip()}",
                    )

                # 3. Copy ALL test files into worktree tests/ directory
                for tf in test_files:
                    target_test = wt_path / "tests" / tf.name
                    target_test.write_text(tf.read_text(encoding="utf-8"), encoding="utf-8")

                # 4. Execute all discovered test files
                test_targets = [f"tests/{tf.name}" for tf in test_files]
                cmd = [
                    context.python_bin,
                    "-m",
                    "pytest",
                    *test_targets,
                    "-v",
                    "-W",
                    "ignore::DeprecationWarning",
                ]
                env = build_gate_subprocess_environment()
                proc = subprocess.run(
                    cmd,
                    cwd=wt_path,
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=context.timeout_seconds,
                )

                total_collected, total_passed, total_failed = self._parse_pytest_summary(proc.stdout)
                failure_class = classify_test_failure(
                    proc.stdout,
                    proc.stderr,
                    proc.returncode,
                    is_nop_context=True,
                )

                # Parse per-file breakdowns
                per_file_metrics = self._parse_per_file_breakdown(proc.stdout, test_files)

                # 5. Verify baseline regression suite continues to pass in the unpatched tree
                reg_cmd = [
                    context.python_bin,
                    "-m",
                    "pytest",
                    "tests/test_basic.py",
                    "-W",
                    "ignore::DeprecationWarning",
                ]
                reg_proc = subprocess.run(
                    reg_cmd,
                    cwd=wt_path,
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=context.timeout_seconds,
                )
                if reg_proc.returncode != 0:
                    end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    return GateResult(
                        gate_id=self.gate_id,
                        gate_name=self.gate_name,
                        state=GateState.FAIL,
                        is_mandatory=self.is_mandatory,
                        execution_command=f"PYTHONPATH=src {' '.join(reg_cmd)}",
                        start_time_utc=start_time_utc,
                        end_time_utc=end_time_utc,
                        duration_seconds=time.monotonic() - start_ts,
                        exit_code=reg_proc.returncode,
                        failure_classification=FailureClassification.REGRESSION_FAILURE,
                        failure_message="Baseline regression suite failed in unpatched worktree during G1 NOP validation.",
                        stdout_summary=reg_proc.stdout[-500:] if reg_proc.stdout else "",
                        stderr_summary=reg_proc.stderr[-500:] if reg_proc.stderr else "",
                    )

                # NOP Acceptance Criteria:
                # 1. Non-zero exit code
                # 2. At least one behavioral test failure (feature absent)
                # 3. Classified strictly as INTENDED_BEHAVIORAL_FAILURE
                # 4. Zero syntax, import, collection, dependency or infrastructure errors
                is_valid_behavioral_nop = (
                    proc.returncode != 0
                    and total_failed > 0
                    and failure_class == FailureClassification.INTENDED_BEHAVIORAL_FAILURE
                )

                metrics: Dict[str, Any] = {
                    "test_files_executed": [tf.name for tf in test_files],
                    "total_tests_collected": total_collected,
                    "total_tests_passed": total_passed,
                    "total_tests_failed": total_failed,
                    "per_file_metrics": per_file_metrics,
                    "exit_code": proc.returncode,
                    "behavioral_failure_detected": is_valid_behavioral_nop,
                    "failure_classification": failure_class.value,
                    "baseline_regression_verified": True,
                    "direct_baseline_nop_status": "PASS" if is_valid_behavioral_nop else "FAIL",
                }

                # Check for existing official Harbor NOP job evidence if present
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
                            "message": f"Feature is confirmed absent in baseline. {total_failed} tests failed behaviorally as expected across {len(test_files)} test file(s).",
                            "execution_type": "DIRECT_BASELINE_NOP_VALIDATION",
                        },
                    )
                else:
                    msg = (
                        f"NOP validation failed: expected intended behavioral failure, "
                        f"but got exit_code={proc.returncode}, failed={total_failed}, "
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

    def _parse_per_file_breakdown(self, stdout: str, test_files: List[Path]) -> Dict[str, Dict[str, int]]:
        """Extracts pass/fail test item counts per test file from verbose pytest stdout."""
        breakdown: Dict[str, Dict[str, int]] = {}
        for tf in test_files:
            fname = tf.name
            passed_items = len(re.findall(rf"tests[/\\]{re.escape(fname)}::\S+\s+PASSED", stdout))
            failed_items = len(re.findall(rf"tests[/\\]{re.escape(fname)}::\S+\s+FAILED", stdout))
            breakdown[fname] = {
                "passed": passed_items,
                "failed": failed_items,
                "total": passed_items + failed_items,
            }
        return breakdown

    def _check_harbor_nop_evidence(self, workspace_root: Path, task_name: str) -> Dict[str, Any]:
        """Checks for official containerized Harbor NOP job results under jobs/."""
        jobs_dir = workspace_root / "jobs"
        if not jobs_dir.is_dir():
            return {
                "harbor_nop_trial": "NOT_RUN",
                "harbor_nop_rationale": "Direct pytest execution is not an official Harbor NOP trial. No official Harbor NOP container trial executed locally.",
            }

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
                            reward = float(res.get("verifier_result", {}).get("rewards", {}).get("reward", 0.0))
                            return {
                                "harbor_nop_trial": "RECORDED",
                                "harbor_nop_reward": reward,
                                "harbor_nop_job": job_path.name,
                            }
                    except Exception:
                        pass

        return {
            "harbor_nop_trial": "NOT_RUN",
            "harbor_nop_rationale": "Direct pytest execution is not an official Harbor NOP trial. Official Harbor NOP container trial not executed locally.",
        }
