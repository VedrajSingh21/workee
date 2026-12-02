"""
Data models and state representations for Quality & Validation Orchestration Engine.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class GateState(str, Enum):
    """Execution state of a quality validation gate."""

    PASS = "PASS"
    FAIL = "FAIL"
    SKIPPED = "SKIPPED"
    NOT_RUN = "NOT_RUN"
    BLOCKED = "BLOCKED"
    ERROR = "ERROR"


class FailureClassification(str, Enum):
    """Standardized failure taxonomy for validation outcomes."""

    NONE = "NONE"
    INTENDED_BEHAVIORAL_FAILURE = "INTENDED_BEHAVIORAL_FAILURE"
    ASSERTION_FAILURE = "ASSERTION_FAILURE"
    SYNTAX_ERROR = "SYNTAX_ERROR"
    IMPORT_ERROR = "IMPORT_ERROR"
    COLLECTION_ERROR = "COLLECTION_ERROR"
    DEPENDENCY_ERROR = "DEPENDENCY_ERROR"
    TIMEOUT = "TIMEOUT"
    INFRASTRUCTURE_ERROR = "INFRASTRUCTURE_ERROR"
    DOCKER_ERROR = "DOCKER_ERROR"
    PATCH_APPLICATION_FAILURE = "PATCH_APPLICATION_FAILURE"
    REGRESSION_FAILURE = "REGRESSION_FAILURE"
    INTEGRITY_FAILURE = "INTEGRITY_FAILURE"
    DIAGNOSTIC_ONLY = "DIAGNOSTIC_ONLY"


@dataclass(frozen=True)
class GateResult:
    """Individual outcome record for a specific quality gate."""

    gate_id: str
    gate_name: str
    state: GateState
    is_mandatory: bool
    execution_command: str
    start_time_utc: str
    end_time_utc: str
    duration_seconds: float
    exit_code: Optional[int] = None
    failure_classification: FailureClassification = FailureClassification.NONE
    failure_message: Optional[str] = None
    metrics: Dict[str, Any] = field(default_factory=dict)
    stdout_summary: str = ""
    stderr_summary: str = ""
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "gate_name": self.gate_name,
            "state": self.state.value if isinstance(self.state, GateState) else str(self.state),
            "is_mandatory": self.is_mandatory,
            "execution_command": self.execution_command,
            "start_time_utc": self.start_time_utc,
            "end_time_utc": self.end_time_utc,
            "duration_seconds": round(self.duration_seconds, 3),
            "exit_code": self.exit_code,
            "failure_classification": (
                self.failure_classification.value
                if isinstance(self.failure_classification, FailureClassification)
                else str(self.failure_classification)
            ),
            "failure_message": self.failure_message,
            "metrics": self.metrics,
            "stdout_summary": self.stdout_summary,
            "stderr_summary": self.stderr_summary,
            "details": self.details,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> GateResult:
        return cls(
            gate_id=data["gate_id"],
            gate_name=data["gate_name"],
            state=GateState(data["state"]),
            is_mandatory=bool(data["is_mandatory"]),
            execution_command=data["execution_command"],
            start_time_utc=data["start_time_utc"],
            end_time_utc=data["end_time_utc"],
            duration_seconds=float(data["duration_seconds"]),
            exit_code=data.get("exit_code"),
            failure_classification=FailureClassification(data.get("failure_classification", "NONE")),
            failure_message=data.get("failure_message"),
            metrics=data.get("metrics", {}),
            stdout_summary=data.get("stdout_summary", ""),
            stderr_summary=data.get("stderr_summary", ""),
            details=data.get("details", {}),
        )


@dataclass(frozen=True)
class TaskPackageManifest:
    """Metadata and integrity digests for a packaged benchmark task."""

    task_id: str
    task_dir: str
    task_name: str
    schema_version: str
    base_commit: str
    package_hash: str
    patch_hash: str
    test_hash: str
    instruction_word_count: int
    test_count: int
    per_file_test_counts: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> TaskPackageManifest:
        return cls(
            task_id=data["task_id"],
            task_dir=data["task_dir"],
            task_name=data["task_name"],
            schema_version=data["schema_version"],
            base_commit=data["base_commit"],
            package_hash=data["package_hash"],
            patch_hash=data["patch_hash"],
            test_hash=data["test_hash"],
            instruction_word_count=int(data["instruction_word_count"]),
            test_count=int(data["test_count"]),
            per_file_test_counts=data.get("per_file_test_counts", {}),
        )


@dataclass
class TaskValidationResult:
    """Aggregate validation outcome for a single benchmark task across all gates."""

    task_manifest: TaskPackageManifest
    overall_state: GateState
    gate_results: Dict[str, GateResult]
    passed_mandatory_gates: List[str] = field(default_factory=list)
    failed_mandatory_gates: List[str] = field(default_factory=list)
    blocked_gates: List[str] = field(default_factory=list)
    skipped_gates: List[str] = field(default_factory=list)
    failed_optional_gates: List[str] = field(default_factory=list)
    evidence_manifest_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_manifest": self.task_manifest.to_dict(),
            "overall_state": self.overall_state.value,
            "gate_results": {k: v.to_dict() for k, v in self.gate_results.items()},
            "passed_mandatory_gates": self.passed_mandatory_gates,
            "failed_mandatory_gates": self.failed_mandatory_gates,
            "blocked_gates": self.blocked_gates,
            "skipped_gates": self.skipped_gates,
            "failed_optional_gates": self.failed_optional_gates,
            "evidence_manifest_path": self.evidence_manifest_path,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> TaskValidationResult:
        manifest = TaskPackageManifest.from_dict(data["task_manifest"])
        gate_res = {k: GateResult.from_dict(v) for k, v in data.get("gate_results", {}).items()}
        return cls(
            task_manifest=manifest,
            overall_state=GateState(data["overall_state"]),
            gate_results=gate_res,
            passed_mandatory_gates=data.get("passed_mandatory_gates", []),
            failed_mandatory_gates=data.get("failed_mandatory_gates", []),
            blocked_gates=data.get("blocked_gates", []),
            skipped_gates=data.get("skipped_gates", []),
            failed_optional_gates=data.get("failed_optional_gates", []),
            evidence_manifest_path=data.get("evidence_manifest_path"),
        )


@dataclass
class ValidationReport:
    """Complete summary report of an entire validation run across all tasks."""

    report_id: str
    timestamp_utc: str
    engine_version: str
    harbor_version: str
    environment: Dict[str, Any]
    task_results: List[TaskValidationResult]
    summary: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "report_id": self.report_id,
            "timestamp_utc": self.timestamp_utc,
            "engine_version": self.engine_version,
            "harbor_version": self.harbor_version,
            "environment": self.environment,
            "task_results": [t.to_dict() for t in self.task_results],
            "summary": self.summary,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ValidationReport:
        return cls(
            report_id=data["report_id"],
            timestamp_utc=data["timestamp_utc"],
            engine_version=data["engine_version"],
            harbor_version=data["harbor_version"],
            environment=data.get("environment", {}),
            task_results=[TaskValidationResult.from_dict(t) for t in data.get("task_results", [])],
            summary=data.get("summary", {}),
        )
