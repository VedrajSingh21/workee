"""
Validation orchestration module for Coding Task Factory.
"""

from .engine import QualityValidationEngine
from .models import (
    FailureClassification,
    GateResult,
    GateState,
    TaskPackageManifest,
    TaskValidationResult,
    ValidationReport,
)
from .serialization import (
    compute_directory_hash,
    compute_file_sha256,
    serialize_json_deterministic,
    write_validation_report_atomic,
)
from .taxonomy import classify_test_failure

__all__ = [
    "QualityValidationEngine",
    "GateState",
    "FailureClassification",
    "GateResult",
    "TaskPackageManifest",
    "TaskValidationResult",
    "ValidationReport",
    "compute_directory_hash",
    "compute_file_sha256",
    "serialize_json_deterministic",
    "write_validation_report_atomic",
    "classify_test_failure",
]
