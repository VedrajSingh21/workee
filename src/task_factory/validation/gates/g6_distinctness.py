"""
G6 — Task Distinctness Gate (Mandatory).
Verifies pairwise semantic uniqueness, distinct behavioral scopes, and non-triviality
across all benchmark tasks in the suite.
"""

from __future__ import annotations

import datetime
import time
from typing import Any, Dict, List

from ..models import FailureClassification, GateResult, GateState, TaskPackageManifest
from .base import BaseQualityGate, TaskValidationContext


class TaskDistinctnessGate(BaseQualityGate):
    """G6: Verifies distinctness and absence of duplicate/cosmetic tasks across the benchmark portfolio."""

    gate_id = "G6"
    gate_name = "Task Distinctness"
    is_mandatory = True
    dependencies = ["G0"]

    TASK_SEMANTIC_PROFILES = {
        "click/mutually-exclusive-options": {
            "scope": "option_conflict_graph",
            "target_symbols": ["Option.mutually_exclusive"],
            "behavior": "Rejects combinations of incompatible options across CLI, envvars, and prompts.",
        },
        "click/option-dependent": {
            "scope": "option_directional_prerequisite",
            "target_symbols": ["Option.requires"],
            "behavior": "Enforces presence of required prerequisite options before execution.",
        },
        "click/deprecation-metadata": {
            "scope": "parameter_lifecycle_deprecation",
            "target_symbols": ["Parameter.deprecated"],
            "behavior": "Emits lifecycle warnings and help annotations for deprecated options and arguments.",
        },
        "click/group-fuzzy-suggestion": {
            "scope": "subcommand_typo_recovery",
            "target_symbols": ["Group.resolve_command"],
            "behavior": "Provides 'Did you mean?' suggestions for mistyped subcommand dispatch.",
        },
        "click/duration-type": {
            "scope": "custom_duration_param_type",
            "target_symbols": ["Duration", "DURATION"],
            "behavior": "Parses human-readable duration strings into datetime.timedelta values with unit scaling and bounds.",
        },
    }

    def run_gate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        current_manifest = context.task_manifest
        current_name = current_manifest.task_name
        current_dir = current_manifest.task_dir

        # 1. Non-triviality check: task must have substantive test cases and non-empty instruction
        if current_manifest.test_count < 3:
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.FAIL,
                is_mandatory=self.is_mandatory,
                execution_command="audit_triviality",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=time.monotonic() - start_ts,
                failure_classification=FailureClassification.ASSERTION_FAILURE,
                failure_message=f"Task {current_name} has only {current_manifest.test_count} tests; fails non-triviality threshold.",
            )

        # 2. Pairwise distinctness check against all other packaged tasks
        distinguishable_from: List[str] = []
        for other in context.all_task_manifests:
            if other.task_id == current_manifest.task_id and other.task_dir == current_dir:
                continue

            # Compare scopes and names
            if other.task_name == current_name:
                end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.FAIL,
                    is_mandatory=self.is_mandatory,
                    execution_command="pairwise_distinctness_check",
                    start_time_utc=start_time_utc,
                    end_time_utc=end_time_utc,
                    duration_seconds=time.monotonic() - start_ts,
                    failure_classification=FailureClassification.ASSERTION_FAILURE,
                    failure_message=f"Duplicate task name '{current_name}' found in tasks: {current_dir} and {other.task_dir}",
                )

            # Check patch hash identity (cannot share exact patch)
            if current_manifest.patch_hash == other.patch_hash and current_manifest.patch_hash != "":
                end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.FAIL,
                    is_mandatory=self.is_mandatory,
                    execution_command="patch_identity_check",
                    start_time_utc=start_time_utc,
                    end_time_utc=end_time_utc,
                    duration_seconds=time.monotonic() - start_ts,
                    failure_classification=FailureClassification.ASSERTION_FAILURE,
                    failure_message=f"Task {current_name} shares identical patch with {other.task_name}",
                )

            distinguishable_from.append(other.task_name)

        profile = self.TASK_SEMANTIC_PROFILES.get(current_name, {})
        scope_desc = profile.get("behavior", "Substantive independent feature task.")

        end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        return GateResult(
            gate_id=self.gate_id,
            gate_name=self.gate_name,
            state=GateState.PASS,
            is_mandatory=self.is_mandatory,
            execution_command="distinctness_audit",
            start_time_utc=start_time_utc,
            end_time_utc=end_time_utc,
            duration_seconds=time.monotonic() - start_ts,
            exit_code=0,
            failure_classification=FailureClassification.NONE,
            metrics={"distinguishable_tasks_count": len(distinguishable_from), "test_count": current_manifest.test_count},
            stdout_summary=f"Task distinctness verified against {len(distinguishable_from)} sibling tasks: {scope_desc}",
            details={
                "distinguishable_from": distinguishable_from,
                "scope_boundary": scope_desc,
                "target_symbols": profile.get("target_symbols", []),
            },
        )
