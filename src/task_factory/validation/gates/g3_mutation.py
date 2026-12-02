"""
G3 — Mutation Testing Gate (Optional).
Assesses test suite sensitivity to syntactic or semantic mutations.
Requires actual mutant execution evidence; simulated success is prohibited.
"""

from __future__ import annotations

import datetime
import math
import time
from typing import Any, Dict, Optional

from ..models import FailureClassification, GateResult, GateState
from .base import BaseQualityGate, TaskValidationContext


def _parse_non_negative_int(value: Any, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"Metric '{name}' must be an integer, got bool.")
    if isinstance(value, float):
        if not math.isfinite(value) or not value.is_integer():
            raise ValueError(f"Metric '{name}' must be a whole finite integer, got {value!r}.")
        parsed = int(value)
    elif isinstance(value, int):
        parsed = value
    else:
        raise ValueError(f"Metric '{name}' must be an integer, got {type(value).__name__}.")
    if parsed < 0:
        raise ValueError(f"Metric '{name}' must be non-negative, got {parsed}.")
    return parsed


def _parse_unit_float(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"Metric '{name}' must be a finite float in [0.0, 1.0], got bool.")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Metric '{name}' is not numeric: {value!r}") from exc
    if not math.isfinite(parsed) or parsed < 0.0 or parsed > 1.0:
        raise ValueError(f"Metric '{name}' must be finite and within [0.0, 1.0], got {parsed!r}.")
    return parsed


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
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            dur = time.monotonic() - start_ts

            if outcomes.get("blocked"):
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.BLOCKED,
                    is_mandatory=self.is_mandatory,
                    execution_command="mutation_engine.evaluate(task)",
                    start_time_utc=start_time_utc,
                    end_time_utc=end_time_utc,
                    duration_seconds=dur,
                    failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                    failure_message=outcomes.get("error_reason") or "Mutation engine reported a blocked state.",
                    details=outcomes,
                )

            required_keys = (
                "mutants_total",
                "mutants_killed",
                "mutants_survived",
                "mutants_timed_out",
                "mutants_invalid",
                "mutants_infrastructure_error",
            )
            missing_keys = [k for k in required_keys if k not in outcomes]
            if missing_keys:
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.BLOCKED,
                    is_mandatory=self.is_mandatory,
                    execution_command="mutation_engine.evaluate(task)",
                    start_time_utc=start_time_utc,
                    end_time_utc=end_time_utc,
                    duration_seconds=dur,
                    failure_classification=FailureClassification.INTEGRITY_FAILURE,
                    failure_message=(
                        "Incomplete mutation engine metrics; refusing to evaluate partial data. "
                        f"Missing keys: {', '.join(missing_keys)}."
                    ),
                    details=outcomes,
                )

            try:
                total = _parse_non_negative_int(outcomes["mutants_total"], "mutants_total")
                killed = _parse_non_negative_int(outcomes["mutants_killed"], "mutants_killed")
                survived = _parse_non_negative_int(outcomes["mutants_survived"], "mutants_survived")
                timed_out = _parse_non_negative_int(outcomes["mutants_timed_out"], "mutants_timed_out")
                invalid = _parse_non_negative_int(outcomes["mutants_invalid"], "mutants_invalid")
                infra_err = _parse_non_negative_int(
                    outcomes["mutants_infrastructure_error"], "mutants_infrastructure_error"
                )
                target_import_crash = _parse_non_negative_int(
                    outcomes.get("mutants_target_import_crash", 0), "mutants_target_import_crash"
                )
                threshold = _parse_unit_float(outcomes.get("pass_threshold", 0.8), "pass_threshold")
            except ValueError as exc:
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.BLOCKED,
                    is_mandatory=self.is_mandatory,
                    execution_command="mutation_engine.evaluate(task)",
                    start_time_utc=start_time_utc,
                    end_time_utc=end_time_utc,
                    duration_seconds=dur,
                    failure_classification=FailureClassification.INTEGRITY_FAILURE,
                    failure_message=f"Invalid mutation engine metrics: {exc}",
                    details=outcomes,
                )

            denominator = killed + survived + timed_out + target_import_crash
            expected_total = denominator + invalid + infra_err
            if total != expected_total:
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.BLOCKED,
                    is_mandatory=self.is_mandatory,
                    execution_command="mutation_engine.evaluate(task)",
                    start_time_utc=start_time_utc,
                    end_time_utc=end_time_utc,
                    duration_seconds=dur,
                    failure_classification=FailureClassification.INTEGRITY_FAILURE,
                    failure_message=(
                        f"Contradictory mutation counts: mutants_total ({total}) != sum of outcome counts "
                        f"({expected_total} = killed:{killed} + survived:{survived} + timed_out:{timed_out} + "
                        f"target_import_crash:{target_import_crash} + invalid:{invalid} + infra:{infra_err})."
                    ),
                    details=outcomes,
                )

            for alias_key in ("mutants_valid_evaluated", "score_denominator"):
                if alias_key in outcomes:
                    try:
                        supplied_val = _parse_non_negative_int(outcomes[alias_key], alias_key)
                    except ValueError as exc:
                        return GateResult(
                            gate_id=self.gate_id,
                            gate_name=self.gate_name,
                            state=GateState.BLOCKED,
                            is_mandatory=self.is_mandatory,
                            execution_command="mutation_engine.evaluate(task)",
                            start_time_utc=start_time_utc,
                            end_time_utc=end_time_utc,
                            duration_seconds=dur,
                            failure_classification=FailureClassification.INTEGRITY_FAILURE,
                            failure_message=f"Invalid '{alias_key}' metric: {exc}",
                            details=outcomes,
                        )
                    if supplied_val != denominator:
                        return GateResult(
                            gate_id=self.gate_id,
                            gate_name=self.gate_name,
                            state=GateState.BLOCKED,
                            is_mandatory=self.is_mandatory,
                            execution_command="mutation_engine.evaluate(task)",
                            start_time_utc=start_time_utc,
                            end_time_utc=end_time_utc,
                            duration_seconds=dur,
                            failure_classification=FailureClassification.INTEGRITY_FAILURE,
                            failure_message=(
                                f"Contradictory denominator: {alias_key} ({supplied_val}) != derived valid denominator "
                                f"({denominator})."
                            ),
                            details=outcomes,
                        )

            exact_score = (killed / denominator) if denominator > 0 else 0.0
            score = round(exact_score, 4) if denominator > 0 else 0.0

            if "mutation_score" in outcomes:
                try:
                    supplied_score = _parse_unit_float(outcomes["mutation_score"], "mutation_score")
                except ValueError as exc:
                    return GateResult(
                        gate_id=self.gate_id,
                        gate_name=self.gate_name,
                        state=GateState.BLOCKED,
                        is_mandatory=self.is_mandatory,
                        execution_command="mutation_engine.evaluate(task)",
                        start_time_utc=start_time_utc,
                        end_time_utc=end_time_utc,
                        duration_seconds=dur,
                        failure_classification=FailureClassification.INTEGRITY_FAILURE,
                        failure_message=f"Invalid 'mutation_score' reported by engine: {exc}",
                        details=outcomes,
                    )
                if abs(supplied_score - exact_score) > 1e-4:
                    return GateResult(
                        gate_id=self.gate_id,
                        gate_name=self.gate_name,
                        state=GateState.BLOCKED,
                        is_mandatory=self.is_mandatory,
                        execution_command="mutation_engine.evaluate(task)",
                        start_time_utc=start_time_utc,
                        end_time_utc=end_time_utc,
                        duration_seconds=dur,
                        failure_classification=FailureClassification.INTEGRITY_FAILURE,
                        failure_message=(
                            f"Contradictory mutation_score ({supplied_score:.4f}) disagrees with derived score "
                            f"{exact_score:.4f} ({killed}/{denominator})."
                        ),
                        details=outcomes,
                    )

            metrics: Dict[str, Any] = {
                "mutants_total": total,
                "mutants_valid_evaluated": denominator,
                "score_denominator": denominator,
                "mutants_killed": killed,
                "mutants_survived": survived,
                "mutants_timed_out": timed_out,
                "mutants_target_import_crash": target_import_crash,
                "mutants_invalid": invalid,
                "mutants_infrastructure_error": infra_err,
                "mutation_score": score,
                "pass_threshold": threshold,
            }
            report_hash = outcomes.get("mutation_report_sha256") or outcomes.get("report_sha256")
            if isinstance(report_hash, str) and report_hash:
                metrics["mutation_report_sha256"] = report_hash

            if denominator == 0:
                if infra_err > 0:
                    return GateResult(
                        gate_id=self.gate_id,
                        gate_name=self.gate_name,
                        state=GateState.BLOCKED,
                        is_mandatory=self.is_mandatory,
                        execution_command="mutation_engine.evaluate(task)",
                        start_time_utc=start_time_utc,
                        end_time_utc=end_time_utc,
                        duration_seconds=dur,
                        failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                        failure_message=f"Mutation testing blocked: 0 valid mutants evaluated ({infra_err} infrastructure error(s)).",
                        metrics=metrics,
                        details=outcomes,
                    )
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.FAIL,
                    is_mandatory=self.is_mandatory,
                    execution_command="mutation_engine.evaluate(task)",
                    start_time_utc=start_time_utc,
                    end_time_utc=end_time_utc,
                    duration_seconds=dur,
                    failure_classification=FailureClassification.ASSERTION_FAILURE,
                    failure_message=outcomes.get("error_reason") or f"Mutation testing failed: 0 valid mutants evaluated (total={total}, invalid={invalid}).",
                    metrics=metrics,
                    details=outcomes,
                )

            state = GateState.PASS if exact_score >= threshold else GateState.FAIL
            failure_msg = None if state == GateState.PASS else (
                f"Mutation score {exact_score:.2%} ({killed}/{denominator}) is below required threshold {threshold:.2%}."
            )
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=state,
                is_mandatory=self.is_mandatory,
                execution_command="mutation_engine.evaluate(task)",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=dur,
                exit_code=0 if state == GateState.PASS else 1,
                failure_classification=FailureClassification.NONE if state == GateState.PASS else FailureClassification.ASSERTION_FAILURE,
                failure_message=failure_msg,
                metrics=metrics,
                stdout_summary=(
                    f"G3 Mutation Testing {state.value}: score={exact_score:.2%} ({killed}/{denominator} valid mutants; "
                    f"survived={survived}, timed_out={timed_out}, import_crash={target_import_crash}, "
                    f"invalid={invalid}, infra_err={infra_err})."
                ),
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
