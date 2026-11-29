"""
G3 — Mutation Testing Gate (Optional).
Assesses test suite sensitivity to syntactic or semantic mutations.
Requires actual mutant execution evidence; simulated success is prohibited.
"""

from __future__ import annotations

import datetime
import time
from typing import Any, Dict

from ..models import FailureClassification, GateResult, GateState
from .base import BaseQualityGate, TaskValidationContext


class MutationTestingGate(BaseQualityGate):
    """G3: Mutation testing gate (optional; marks NOT_RUN or BLOCKED if no engine configured)."""

    gate_id = "G3"
    gate_name = "Mutation Testing"
    is_mandatory = False
    dependencies = ["G2"]

    def run_gate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        mutation_enabled = context.options.get("enable_mutation_testing", False)
        mutation_engine = context.options.get("mutation_engine")

        end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        duration = time.monotonic() - start_ts

        # 1. If not enabled, transparently report NOT_RUN
        if not mutation_enabled:
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.NOT_RUN,
                is_mandatory=self.is_mandatory,
                execution_command="mutation_engine.evaluate(task)",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=duration,
                failure_classification=FailureClassification.NONE,
                details={
                    "status_reason": "Mutation testing is optional and no standalone mutation framework was configured for Phase 6A.",
                    "framework_status": "NOT_CONFIGURED",
                },
                stdout_summary="G3 Mutation Testing marked NOT_RUN (no mutation testing engine configured).",
            )

        # 2. If enabled but no real engine is provided, refuse simulated pass!
        if mutation_engine is None or not callable(getattr(mutation_engine, "evaluate", None)):
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.BLOCKED,
                is_mandatory=self.is_mandatory,
                execution_command="mutation_engine.evaluate(task)",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=duration,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=(
                    "Mutation testing was enabled via options, but no actual mutation engine "
                    "is integrated. Synthetic or simulated PASS is prohibited by integrity policy."
                ),
                details={"framework_status": "UNAVAILABLE"},
            )

        # 3. Real engine execution
        try:
            outcomes: Dict[str, Any] = mutation_engine.evaluate(context)
            total = outcomes.get("mutants_total", 0)
            killed = outcomes.get("mutants_killed", 0)
            score = (killed / total) if total > 0 else 0.0

            state = GateState.PASS if score >= 0.8 else GateState.FAIL
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=state,
                is_mandatory=self.is_mandatory,
                execution_command="mutation_engine.evaluate(task)",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.NONE if state == GateState.PASS else FailureClassification.ASSERTION_FAILURE,
                metrics={"mutants_total": total, "mutants_killed": killed, "mutation_score": score},
                details=outcomes,
            )
        except Exception as exc:
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.ERROR,
                is_mandatory=self.is_mandatory,
                execution_command="mutation_engine.evaluate(task)",
                start_time_utc=start_time_utc,
                end_time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=f"Mutation engine execution crashed: {exc}",
            )
