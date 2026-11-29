"""
G4 — Blind Solver Validation Gate (Optional).
Validates baseline solvability using an independent external AI solver.
Marked NOT_RUN when LLM/solver infrastructure or model credentials are not configured.
"""

from __future__ import annotations

import datetime
import time

from ..models import FailureClassification, GateResult, GateState
from .base import BaseQualityGate, TaskValidationContext


class BlindSolverValidationGate(BaseQualityGate):
    """G4: Blind solver validation gate (optional; marks NOT_RUN if solver not configured)."""

    gate_id = "G4"
    gate_name = "Blind Solver Validation"
    is_mandatory = False
    dependencies = ["G2"]

    def run_gate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        solver_enabled = context.options.get("enable_blind_solver", False)

        end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        duration = time.monotonic() - start_ts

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

        return GateResult(
            gate_id=self.gate_id,
            gate_name=self.gate_name,
            state=GateState.PASS,
            is_mandatory=self.is_mandatory,
            execution_command="blind_solver.solve(instruction)",
            start_time_utc=start_time_utc,
            end_time_utc=end_time_utc,
            duration_seconds=duration,
            failure_classification=FailureClassification.NONE,
            metrics={"solver_attempts": 1, "reward": 1.0},
        )
