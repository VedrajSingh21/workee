"""
G0 — Baseline Integrity Gate (Mandatory).
Verifies repository provenance, immutable commit matching, and baseline test suite integrity.
Enforces mandatory baseline regression testing; skipping regression prevents overall PASS.
"""

from __future__ import annotations

import datetime
import os
import platform
import subprocess
import time
from typing import Any, Dict

from task_factory.git import get_git_version, is_working_tree_clean, run_git

from ..models import FailureClassification, GateResult, GateState
from .base import BaseQualityGate, TaskValidationContext, build_gate_subprocess_environment


class BaselineIntegrityGate(BaseQualityGate):
    """G0: Validates baseline repository state, immutable commit SHA, and regression test health."""

    gate_id = "G0"
    gate_name = "Baseline Integrity"
    is_mandatory = True
    dependencies = []

    PINNED_CLICK_BASELINE = "934813e4d421071a1b3db3973c02fe2721359a6e"

    def run_gate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        # 1. Verify declared commit matches pinned baseline
        declared_commit = context.task_manifest.base_commit
        if declared_commit != self.PINNED_CLICK_BASELINE:
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.FAIL,
                is_mandatory=self.is_mandatory,
                execution_command=f"validate base_commit == {self.PINNED_CLICK_BASELINE}",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.INTEGRITY_FAILURE,
                failure_message=f"Declared commit {declared_commit} does not match pinned Click baseline {self.PINNED_CLICK_BASELINE}",
            )

        # 2. Verify intake repository checkout exists and is clean
        if not context.intake_dir.is_dir():
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.FAIL,
                is_mandatory=self.is_mandatory,
                execution_command=f"check_dir {context.intake_dir}",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=f"Intake repository checkout directory not found at: {context.intake_dir}",
            )

        # Check git rev-parse HEAD in intake dir
        head_proc = run_git(["rev-parse", "HEAD"], cwd=context.intake_dir)
        head_rev = head_proc.stdout.strip()
        if head_rev != self.PINNED_CLICK_BASELINE:
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.FAIL,
                is_mandatory=self.is_mandatory,
                execution_command="git rev-parse HEAD",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.INTEGRITY_FAILURE,
                failure_message=f"Intake checkout HEAD ({head_rev}) does not match expected SHA ({self.PINNED_CLICK_BASELINE})",
            )

        # 3. Check working tree cleanliness
        if not is_working_tree_clean(context.intake_dir):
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
                failure_message=f"Intake checkout working tree is dirty: {context.intake_dir}",
            )

        # 4. Mandatory baseline regression execution
        metrics: Dict[str, Any] = {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "git_version": get_git_version(),
            "base_commit": self.PINNED_CLICK_BASELINE,
        }

        # Check if user attempted to skip mandatory regression
        skip_regression = context.options.get("skip_baseline_regression", False)
        if skip_regression:
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            metrics["baseline_test_status"] = "SKIPPED_BY_OPTION"
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.SKIPPED,
                is_mandatory=self.is_mandatory,
                execution_command="pytest tests [SKIPPED]",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.REGRESSION_FAILURE,
                failure_message=(
                    "Mandatory baseline regression check was skipped via diagnostic option. "
                    "A skipped mandatory gate cannot receive overall PASS."
                ),
                metrics=metrics,
                stdout_summary="G0 Baseline Integrity marked SKIPPED (mandatory regression verification bypassed).",
            )

        is_fast_baseline = context.options.get("fast_baseline", False)
        test_target = "tests/test_basic.py" if is_fast_baseline else "tests"
        metrics["baseline_mode"] = "DIAGNOSTIC_FAST_SUBSET" if is_fast_baseline else "FULL_BASELINE_REGRESSION"
        metrics["test_target"] = test_target

        cmd = [
            context.python_bin,
            "-m",
            "pytest",
            test_target,
            "-W",
            "ignore::DeprecationWarning",
        ]
        env = build_gate_subprocess_environment()
        proc = subprocess.run(
            cmd,
            cwd=context.intake_dir,
            capture_output=True,
            text=True,
            env=env,
            timeout=context.timeout_seconds,
        )
        if proc.returncode != 0:
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            metrics["baseline_test_status"] = "FAILED"
            fail_msg = (
                "Diagnostic baseline subset failed on clean checkout."
                if is_fast_baseline
                else "Baseline regression suite failed on clean checkout."
            )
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
                failure_classification=FailureClassification.REGRESSION_FAILURE,
                failure_message=fail_msg,
                stdout_summary=proc.stdout[-500:] if proc.stdout else "",
                stderr_summary=proc.stderr[-500:] if proc.stderr else "",
                metrics=metrics,
            )

        if is_fast_baseline:
            # Diagnostic fast subset succeeded, but CANNOT satisfy mandatory full baseline regression
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            metrics["baseline_test_status"] = "DIAGNOSTIC_SUBSET_PASSED"
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.SKIPPED,
                is_mandatory=self.is_mandatory,
                execution_command=f"PYTHONPATH=src {' '.join(cmd)}",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                exit_code=0,
                failure_classification=FailureClassification.DIAGNOSTIC_ONLY,
                failure_message=(
                    "Diagnostic baseline subset (tests/test_basic.py) succeeded, but diagnostic mode "
                    "does not satisfy mandatory full baseline regression validation. "
                    "Overall task cannot receive PASS."
                ),
                metrics=metrics,
                stdout_summary=(
                    "Diagnostic fast baseline passed, marked SKIPPED (non-passing) to prevent "
                    "false-positive validation PASS."
                ),
            )

        metrics["baseline_test_status"] = "PASSED"
        end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        return GateResult(
            gate_id=self.gate_id,
            gate_name=self.gate_name,
            state=GateState.PASS,
            is_mandatory=self.is_mandatory,
            execution_command=f"PYTHONPATH=src {' '.join(cmd)}",
            start_time_utc=start_time_utc,
            end_time_utc=end_time_utc,
            duration_seconds=time.monotonic() - start_ts,
            exit_code=0,
            failure_classification=FailureClassification.NONE,
            metrics=metrics,
            stdout_summary=f"Baseline integrity verified ({metrics['baseline_mode']}): commit immutable, working tree clean, full regression healthy.",
        )
