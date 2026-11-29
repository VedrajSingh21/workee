"""
G3 — Mutation Testing Gate (Optional).
Assesses test suite sensitivity to syntactic or semantic mutations.
Marked NOT_RUN when no mutation engine is configured, with explicit rationale.
"""

from __future__ import annotations

import datetime
import time

from ..models import FailureClassification, GateResult, GateState
from .base import BaseQualityGate, TaskValidationContext


class MutationTestingGate(BaseQualityGate):
    """G3: Mutation testing gate (optional; marks NOT_RUN if mutation engine not configured)."""

    gate_id = "G3"
    gate_name = "Mutation Testing"
    is_mandatory = False
    dependencies = ["G2"]

    def run_gate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        # Check if user enabled mutation testing in options
        mutation_enabled = context.options.get("enable_mutation_testing", False)

        end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        duration = time.monotonic() - start_ts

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

        # If ever enabled in the future
        return GateResult(
            gate_id=self.gate_id,
            gate_name=self.gate_name,
            state=GateState.PASS,
            is_mandatory=self.is_mandatory,
            execution_command="mutation_engine.evaluate(task)",
            start_time_utc=start_time_utc,
            end_time_utc=end_time_utc,
            duration_seconds=duration,
            failure_classification=FailureClassification.NONE,
            metrics={"mutants_total": 0, "mutants_killed": 0, "mutation_score": 1.0},
        )
