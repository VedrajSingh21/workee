"""
Base classes and context definitions for quality gates.
"""

from __future__ import annotations

import datetime
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..models import FailureClassification, GateResult, GateState, TaskPackageManifest


@dataclass
class TaskValidationContext:
    """Execution context provided to each quality gate during task validation."""

    task_dir: Path
    task_manifest: TaskPackageManifest
    intake_dir: Path
    workspace_root: Path
    python_bin: str
    timeout_seconds: float = 180.0
    all_task_manifests: List[TaskPackageManifest] = field(default_factory=list)
    previous_results: Dict[str, GateResult] = field(default_factory=dict)
    options: Dict[str, Any] = field(default_factory=dict)


class BaseQualityGate(ABC):
    """Abstract base class for all validation quality gates."""

    gate_id: str
    gate_name: str
    is_mandatory: bool = True
    dependencies: List[str] = []

    def check_prerequisites(self, context: TaskValidationContext) -> Optional[GateResult]:
        """Verifies all gate prerequisites passed; returns a BLOCKED GateResult if any failed."""
        now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        for dep in self.dependencies:
            dep_res = context.previous_results.get(dep)
            if dep_res is None or dep_res.state != GateState.PASS:
                return GateResult(
                    gate_id=self.gate_id,
                    gate_name=self.gate_name,
                    state=GateState.BLOCKED,
                    is_mandatory=self.is_mandatory,
                    execution_command="",
                    start_time_utc=now_utc,
                    end_time_utc=now_utc,
                    duration_seconds=0.0,
                    failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                    failure_message=f"Prerequisite gate '{dep}' did not pass (state: {dep_res.state.value if dep_res else 'NOT_FOUND'}).",
                )
        return None

    def execute(self, context: TaskValidationContext) -> GateResult:
        """Executes the gate with automatic prerequisite checking, timing, and error handling."""
        blocked_result = self.check_prerequisites(context)
        if blocked_result is not None:
            return blocked_result

        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        try:
            result = self.run_gate(context)
            return result
        except Exception as exc:
            end_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
            duration = time.monotonic() - start_ts
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.ERROR,
                is_mandatory=self.is_mandatory,
                execution_command="",
                start_time_utc=start_time_utc,
                end_time_utc=end_time_utc,
                duration_seconds=duration,
                failure_classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message=f"Unexpected exception during gate execution: {exc}",
            )

    @abstractmethod
    def run_gate(self, context: TaskValidationContext) -> GateResult:
        """Concrete gate execution logic."""
        pass
