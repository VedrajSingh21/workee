"""
G4 — Blind Solver Validation Gate (Optional).
Validates baseline solvability using a trust-boundary isolated blind solver backend.
Requires verified Linux Docker isolation and host-verified node execution;
simulated success or self-reported solver reward is prohibited.
"""

from __future__ import annotations

import datetime
import inspect
import time
from typing import Optional

from ..blind_reporting import sanitize_public_text
from ..blind_solver_models import BlindSolverBackend
from ..models import FailureClassification, GateResult, GateState
from .base import BaseQualityGate, TaskValidationContext


class BlindSolverValidationGate(BaseQualityGate):
    """
    G4: Blind solver validation gate (optional).
    - Disabled (`enable_blind_solver=False`): returns NOT_RUN (non-blocking).
    - Enabled: requires G0, G1, G2 PASS and conditional G3 PASS when G3 was enabled/run;
      fails closed with BLOCKED if Docker isolation or backend is unavailable.
    """

    gate_id = "G4"
    gate_name = "Blind Solver Validation"
    is_mandatory = False
    dependencies = ["G0", "G1", "G2"]

    def check_prerequisites(self, context: TaskValidationContext) -> Optional[GateResult]:
        """Enforces mandatory G0/G1/G2 PASS and conditional G3 PASS when G3 is enabled or non-NOT_RUN."""
        now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        for dep in ("G0", "G1", "G2"):
            dep_res = context.previous_results.get(dep)
            if dep_res is None or dep_res.state != GateState.PASS:
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.BLOCKED,
                    is_mandatory=self.is_mandatory,
                    execution_command="blind_solver.solve(BlindSolveRequest)",
                    start_time_utc=now_utc,
                    end_time_utc=now_utc,
                    duration_seconds=0.0,
                    failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                    failure_message=(
                        f"Prerequisite gate '{dep}' did not pass "
                        f"(state: {dep_res.state.value if dep_res else 'NOT_FOUND'})."
                    ),
                    details={"g4_outcome": "INFRASTRUCTURE_ERROR", "certification_eligible": False},
                )

        g3_res = context.previous_results.get("G3")
        mutation_enabled = bool(context.options.get("enable_mutation_testing", False))
        g3_was_run = g3_res is not None and g3_res.state != GateState.NOT_RUN
        if mutation_enabled or g3_was_run:
            if g3_res is None or g3_res.state != GateState.PASS:
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.BLOCKED,
                    is_mandatory=self.is_mandatory,
                    execution_command="blind_solver.solve(BlindSolveRequest)",
                    start_time_utc=now_utc,
                    end_time_utc=now_utc,
                    duration_seconds=0.0,
                    failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                    failure_message=(
                        f"Conditional prerequisite gate 'G3' must pass when enabled/executed "
                        f"(state: {g3_res.state.value if g3_res else 'NOT_FOUND'})."
                    ),
                    details={"g4_outcome": "INFRASTRUCTURE_ERROR", "certification_eligible": False},
                )

        return None

    def run_gate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        solver_enabled = bool(context.options.get("enable_blind_solver", False))
        solver_instance = context.options.get("blind_solver")

        # 1. If not enabled, transparently report NOT_RUN (non-blocking)
        if not solver_enabled:
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.NOT_RUN,
                is_mandatory=self.is_mandatory,
                execution_command="blind_solver.solve(BlindSolveRequest)",
                start_time_utc=start_time_utc,
                end_time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.NONE,
                details={
                    "status_reason": "Blind solver validation is disabled; G4 remains NOT_RUN.",
                    "framework_status": "NOT_CONFIGURED",
                    "g4_outcome": "NOT_RUN",
                    "certification_eligible": False,
                },
                stdout_summary="G4 Blind Solver Validation marked NOT_RUN (not enabled).",
            )

        # 2. If enabled but no BlindSolverBackend is configured, fail closed (BLOCKED -> overall FAIL)
        if solver_instance is None or not isinstance(solver_instance, BlindSolverBackend):
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.BLOCKED,
                is_mandatory=self.is_mandatory,
                execution_command="blind_solver.solve(BlindSolveRequest)",
                start_time_utc=start_time_utc,
                end_time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=(
                    "Blind solver validation was enabled, but no valid BlindSolverBackend is configured. "
                    "Synthetic or simulated PASS is prohibited."
                ),
                details={
                    "framework_status": "UNAVAILABLE",
                    "g4_outcome": "INFRASTRUCTURE_ERROR",
                    "certification_eligible": False,
                },
            )

        # 3. Guard against legacy insecure solver contracts accepting `task_dir`
        solve_fn = getattr(solver_instance, "solve")
        sig = inspect.signature(solve_fn)
        if "task_dir" in sig.parameters:
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.FAIL,
                is_mandatory=self.is_mandatory,
                execution_command="blind_solver.solve(BlindSolveRequest)",
                start_time_utc=start_time_utc,
                end_time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.INTEGRITY_FAILURE,
                failure_message="Rejected insecure solver contract accepting task_dir parameter.",
                details={"g4_outcome": "SECURITY_VIOLATION", "certification_eligible": False},
            )

        # 4. Run full trust-boundary isolated Zone 0 orchestration
        try:
            from ..blind_solver import HostBlindSolverOrchestrator

            orchestrator = HostBlindSolverOrchestrator(
                solver_backend=solver_instance,
                sandbox_runner=context.options.get("blind_sandbox_runner"),
                budget=context.options.get("g4_budget"),
            )
            return orchestrator.evaluate(context)
        except Exception as exc:
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.ERROR,
                is_mandatory=self.is_mandatory,
                execution_command="blind_solver.solve(BlindSolveRequest)",
                start_time_utc=start_time_utc,
                end_time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=sanitize_public_text(
                    f"Blind solver orchestration crashed: {exc}",
                    redact_values=[str(context.task_dir), str(context.workspace_root)],
                ),
                details={"g4_outcome": "INFRASTRUCTURE_ERROR", "certification_eligible": False},
            )
