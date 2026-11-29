"""
G4 — Blind Solver Validation Gate (Optional).
Validates baseline solvability using an independent external AI solver.
Requires actual recorded execution evidence; simulated success is prohibited.
"""

from __future__ import annotations

import datetime
import time
from typing import Any, Dict

from ..models import FailureClassification, GateResult, GateState
from .base import BaseQualityGate, TaskValidationContext


class BlindSolverValidationGate(BaseQualityGate):
    """G4: Blind solver validation gate (optional; marks NOT_RUN or BLOCKED if solver not configured)."""

    gate_id = "G4"
    gate_name = "Blind Solver Validation"
    is_mandatory = False
    dependencies = ["G2"]

    def run_gate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        solver_enabled = context.options.get("enable_blind_solver", False)
        solver_instance = context.options.get("blind_solver")

        end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        duration = time.monotonic() - start_ts

        # 1. If not enabled, transparently report NOT_RUN
        if not solver_enabled:
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.NOT_RUN,
                is_mandatory=self.is_mandatory,
                execution_command="blind_solver.solve(instruction)",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=duration,
                failure_classification=FailureClassification.NONE,
                details={
                    "status_reason": "Blind solver validation is optional; no external LLM API credentials or solver agents are enabled.",
                    "framework_status": "NOT_CONFIGURED",
                },
                stdout_summary="G4 Blind Solver Validation marked NOT_RUN (external model API/agent not configured).",
            )

        # 2. If enabled but no real solver is configured, refuse synthetic PASS
        if solver_instance is None or not callable(getattr(solver_instance, "solve", None)):
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.BLOCKED,
                is_mandatory=self.is_mandatory,
                execution_command="blind_solver.solve(instruction)",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=duration,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=(
                    "Blind solver validation was enabled via options, but no actual external solver "
                    "or LLM agent is configured. Synthetic or simulated PASS is prohibited by integrity policy."
                ),
                details={"framework_status": "UNAVAILABLE"},
            )

        # 3. Real solver execution
        try:
            # Solver must only receive instruction.md and clean environment (no solutions/tests)
            instruction_text = (context.task_dir / "instruction.md").read_text(encoding="utf-8")
            result_data: Dict[str, Any] = solver_instance.solve(instruction=instruction_text, task_dir=context.task_dir)

            reward = float(result_data.get("reward", 0.0))
            state = GateState.PASS if reward >= 1.0 else GateState.FAIL
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=state,
                is_mandatory=self.is_mandatory,
                execution_command="blind_solver.solve(instruction)",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.NONE if state == GateState.PASS else FailureClassification.ASSERTION_FAILURE,
                metrics={"solver_reward": reward, "attempts": result_data.get("attempts", 1)},
                details=result_data,
            )
        except Exception as exc:
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.ERROR,
                is_mandatory=self.is_mandatory,
                execution_command="blind_solver.solve(instruction)",
                start_time_utc=start_time_utc,
                end_time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=f"Blind solver execution crashed: {exc}",
            )
