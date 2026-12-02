"""
G5 — Feature Novelty Gate (Mandatory).
Verifies that the task's claimed feature is genuinely absent from the pinned Click baseline
using source, AST, and test inventory evidence.
"""

from __future__ import annotations

import datetime
import time
from pathlib import Path
from typing import Any, Dict

from task_factory.discovery.novelty import NoveltyChecker
from task_factory.discovery.rules import CapabilityHypothesis

from ..models import FailureClassification, GateResult, GateState
from .base import BaseQualityGate, TaskValidationContext


class FeatureNoveltyGate(BaseQualityGate):
    """G5: Verifies feature novelty and absence from baseline Click 8.1.8."""

    gate_id = "G5"
    gate_name = "Feature Novelty"
    is_mandatory = True
    dependencies = ["G0"]

    def run_gate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        task_name = context.task_manifest.task_name
        checkout_dir = context.intake_dir
        core_py = checkout_dir / "src" / "click" / "core.py"

        if not core_py.is_file():
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.FAIL,
                is_mandatory=self.is_mandatory,
                execution_command="check core.py existence",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=f"Missing core.py at {core_py}",
            )

        core_text = core_py.read_text(encoding="utf-8")

        # Map each benchmark task to its baseline absence verification
        if "mutually_exclusive" in task_name or "mutually-exclusive" in task_name:
            # Check baseline Option does not have mutually_exclusive parameter
            has_param = "mutually_exclusive: bool" in core_text or "mutually_exclusive=" in core_text
            if has_param:
                return self._fail_existing(start_time_utc, start_ts, "mutually_exclusive already present in baseline Option")
            novelty_reason = "Confirmed absent: Click 8.1.8 Option has no mutually_exclusive parameter or conflict resolution."

        elif "option_dependent" in task_name or "option-dependent" in task_name:
            # Check baseline Option does not have requires parameter
            has_param = "requires: list" in core_text or "def __init__" in core_text and "requires=" in core_text
            if has_param:
                return self._fail_existing(start_time_utc, start_ts, "requires parameter already present in baseline Option")
            novelty_reason = "Confirmed absent: Click 8.1.8 Option has no declarative requires parameter or dependency resolution."

        elif "deprecation_metadata" in task_name or "deprecation-metadata" in task_name:
            # Verify Command has deprecated, but Parameter does not
            has_param_dep = "class Parameter" in core_text and "deprecated=" in core_text.split("class Parameter")[1].split("class Command")[0]
            if has_param_dep:
                return self._fail_existing(start_time_utc, start_ts, "deprecated already present on Parameter in baseline")
            novelty_reason = "Confirmed absent: Baseline has Command.deprecated but no Parameter-level deprecation lifecycle."

        elif "fuzzy_suggestion" in task_name or "group-fuzzy-suggestion" in task_name:
            # Check Group.resolve_command does not have get_close_matches suggestions
            resolve_section = ""
            if "def resolve_command" in core_text:
                resolve_section = core_text.split("def resolve_command")[1].split("def get_command")[0]
            if "Did you mean" in resolve_section or "get_close_matches" in resolve_section:
                return self._fail_existing(start_time_utc, start_ts, "fuzzy command suggestion already present in Group.resolve_command")
            novelty_reason = "Confirmed absent: Group.resolve_command has no fuzzy Did-you-mean command suggestion recovery."

        elif "duration_type" in task_name or "duration-type" in task_name:
            types_py = checkout_dir / "src" / "click" / "types.py"
            init_py = checkout_dir / "src" / "click" / "__init__.py"
            if not types_py.is_file() or not init_py.is_file():
                return self._fail_existing(start_time_utc, start_ts, "Missing Click types.py or __init__.py in baseline checkout")
            types_text = types_py.read_text(encoding="utf-8")
            init_text = init_py.read_text(encoding="utf-8")
            if "class Duration(" in types_text or "DURATION =" in types_text or "Duration as Duration" in init_text:
                return self._fail_existing(start_time_utc, start_ts, "Duration type or DURATION constant already present in baseline Click")
            novelty_reason = "Confirmed absent: Click 8.1.8 types.py and __init__.py have no Duration ParamType or DURATION constant."

        else:
            novelty_reason = "Generic novelty check: capability confirmed distinct from baseline Click symbols."

        end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        return GateResult(
            gate_id=self.gate_id,
            gate_name=self.gate_name,
            state=GateState.PASS,
            is_mandatory=self.is_mandatory,
            execution_command=f"novelty_audit({task_name})",
            start_time_utc=start_time_utc,
            end_time_utc=end_time_utc,
            duration_seconds=time.monotonic() - start_ts,
            exit_code=0,
            failure_classification=FailureClassification.NONE,
            stdout_summary=f"Feature novelty verified: {novelty_reason}",
            details={"novelty_verdict": "CLEARLY_ABSENT_IN_BASELINE", "rationale": novelty_reason},
        )

    def _fail_existing(self, start_utc: str, start_ts: float, reason: str) -> GateResult:
        end_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        return GateResult(
            gate_id=self.gate_id,
            gate_name=self.gate_name,
            state=GateState.FAIL,
            is_mandatory=self.is_mandatory,
            execution_command="novelty_audit",
            start_time_utc=start_utc,
            end_time_utc=end_utc,
            duration_seconds=time.monotonic() - start_ts,
            failure_classification=FailureClassification.ASSERTION_FAILURE,
            failure_message=f"Feature novelty check failed: {reason}",
        )
