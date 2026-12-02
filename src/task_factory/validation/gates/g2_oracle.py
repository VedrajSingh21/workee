"""
G2 — Oracle Validation Gate (Mandatory).
Verifies that the reference solution patch applies cleanly, all feature tests pass 100%,
and baseline behavior has zero regressions.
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
from .base import BaseQualityGate, TaskValidationContext, build_gate_subprocess_environment


class OracleValidationGate(BaseQualityGate):
    """G2: Validates clean reference patch application, 100% feature test pass, and zero regressions."""

    gate_id = "G2"
    gate_name = "Oracle Validation"
    is_mandatory = True
    dependencies = ["G0"]

    def run_gate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        task_dir = context.task_dir
        patch_path = task_dir / "solution" / "implementation.patch"
        if not patch_path.is_file():
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.FAIL,
                is_mandatory=self.is_mandatory,
                execution_command=f"check_file {patch_path}",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.PATCH_APPLICATION_FAILURE,
                failure_message=f"Reference solution patch not found at: {patch_path}",
            )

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
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=f"No test files found in {tests_dir}",
            )

        # Isolated worktree execution
        with tempfile.TemporaryDirectory() as td:
            wt_path = Path(td) / "wt"
            run_git(
                ["worktree", "add", "--detach", str(wt_path), context.task_manifest.base_commit],
                cwd=context.intake_dir,
                timeout=60.0,
            )
            try:
                # 1. Apply reference solution patch
                patch_proc = subprocess.run(
                    ["git", "apply", str(patch_path.resolve())],
                    cwd=wt_path,
                    capture_output=True,
                    text=True,
                    timeout=30.0,
                )
                if patch_proc.returncode != 0:
                    end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    return GateResult(
                        gate_id=self.gate_id,
                        gate_name=self.gate_name,
                        state=GateState.FAIL,
                        is_mandatory=self.is_mandatory,
                        execution_command=f"git apply {patch_path.name}",
                        start_time_utc=start_time_utc,
                        end_time_utc=end_time_utc,
                        duration_seconds=time.monotonic() - start_ts,
                        exit_code=patch_proc.returncode,
                        failure_classification=FailureClassification.PATCH_APPLICATION_FAILURE,
                        failure_message=f"Reference patch failed to apply: {patch_proc.stderr}",
                        stderr_summary=patch_proc.stderr,
                    )

                # 2. Write all feature test files into worktree
                for tf in test_files:
                    target_test = wt_path / "tests" / tf.name
                    target_test.write_text(tf.read_text(encoding="utf-8"), encoding="utf-8")

                # 3. Execute all feature tests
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

                collected, passed, failed = self._parse_pytest_summary(proc.stdout)
                failure_class = classify_test_failure(proc.stdout, proc.stderr, proc.returncode)

                if proc.returncode != 0 or failed > 0:
                    end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    return GateResult(
                        gate_id=self.gate_id,
                        gate_name=self.gate_name,
                        state=GateState.FAIL,
                        is_mandatory=self.is_mandatory,
                        execution_command=f"PYTHONPATH=src {' '.join(cmd)}",
                        start_time_utc=start_time_utc,
                        end_time_utc=end_time_utc,
                        duration_seconds=time.monotonic() - start_ts,
                        exit_code=proc.returncode,
                        failure_classification=failure_class,
                        failure_message=f"Oracle feature tests failed: {failed} failed out of {collected} collected.",
                        stdout_summary=proc.stdout[-500:] if proc.stdout else "",
                        stderr_summary=proc.stderr[-500:] if proc.stderr else "",
                        metrics={"tests_collected": collected, "tests_passed": passed, "tests_failed": failed},
                    )

                # 4. Optional / configured regression check in patched tree
                skip_reg = context.options.get("skip_baseline_regression", False)
                reg_target = None
                if not skip_reg:
                    reg_target = "tests/test_basic.py" if context.options.get("fast_baseline", False) else "tests"
                    reg_cmd = [
                        context.python_bin,
                        "-m",
                        "pytest",
                        reg_target,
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
                            failure_message="Baseline regression suite failed after applying reference solution patch.",
                            stdout_summary=reg_proc.stdout[-500:] if reg_proc.stdout else "",
                            stderr_summary=reg_proc.stderr[-500:] if reg_proc.stderr else "",
                        )

                metrics: Dict[str, Any] = {
                    "tests_collected": collected,
                    "tests_passed": passed,
                    "tests_failed": 0,
                    "patch_applied_cleanly": True,
                    "oracle_pass_rate": 1.0,
                    "regression_target": reg_target or "SKIPPED",
                }

                # Check for existing Harbor Oracle job results
                harbor_evidence = self._check_harbor_oracle_evidence(context.workspace_root, context.task_manifest.task_name)
                metrics.update(harbor_evidence)

                end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
                test_names_str = " ".join(tf.name for tf in test_files)
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.PASS,
                    is_mandatory=self.is_mandatory,
                    execution_command=f"git apply && pytest {test_names_str}",
                    start_time_utc=start_time_utc,
                    end_time_utc=end_time_utc,
                    duration_seconds=time.monotonic() - start_ts,
                    exit_code=0,
                    failure_classification=FailureClassification.NONE,
                    metrics=metrics,
                    stdout_summary=f"Oracle validation passed: patch applied cleanly and all {passed} feature tests succeeded.",
                )
            finally:
                run_git(
                    ["worktree", "remove", "--force", str(wt_path)],
                    cwd=context.intake_dir,
                    timeout=30.0,
                )

    def _parse_pytest_summary(self, stdout: str) -> Tuple[int, int, int]:
        collected = 0
        coll_match = re.search(r"collected (\d+) items", stdout)
        if coll_match:
            collected = int(coll_match.group(1))

        passed = 0
        failed = 0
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

    def _check_harbor_oracle_evidence(self, workspace_root: Path, task_name: str) -> Dict[str, Any]:
        """Checks for containerized Harbor Oracle job results under jobs/."""
        jobs_dir = workspace_root / "jobs"
        if not jobs_dir.is_dir():
            return {"harbor_oracle_trial": "NOT_RECORDED_LOCALLY"}

        import json
        for job_path in jobs_dir.glob("*oracle*"):
            if not job_path.is_dir():
                continue
            for child in job_path.iterdir():
                if child.is_dir() and (child / "result.json").is_file():
                    try:
                        res = json.loads((child / "result.json").read_text(encoding="utf-8"))
                        if res.get("task_name") == task_name:
                            reward = float(res.get("verifier_result", {}).get("rewards", {}).get("reward", 0.0))
                            return {
                                "harbor_oracle_trial": "RECORDED",
                                "harbor_oracle_reward": reward,
                                "harbor_oracle_job": job_path.name,
                            }
                    except Exception:
                        pass

        return {"harbor_oracle_trial": "NOT_RECORDED_LOCALLY"}
