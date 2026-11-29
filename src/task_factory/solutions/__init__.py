"""
Reference Solution Generator module for producing minimal, reproducible,
reviewable reference implementation patches against exact pinned repository baselines.
"""

from task_factory.solutions.click_adapter import (
    CLICK_ADAPTER_NAME,
    CLICK_ADAPTER_VERSION,
    ClickSolutionAdapter,
)
from task_factory.solutions.generator import (
    ENGINE_VERSION,
    REPORT_SCHEMA_VERSION,
    ReferenceSolutionEngine,
)
from task_factory.solutions.models import (
    PatchApplicationResult,
    PatchApplicationStatus,
    SolutionMetadata,
    SolutionReport,
    SolutionStatus,
    SolutionValidationResult,
)
from task_factory.solutions.patch_builder import PatchBuilder
from task_factory.solutions.serialization import (
    serialize_json_deterministic,
    write_file_atomic,
    write_solution_bundle_atomic,
    write_solution_report_atomic,
)
from task_factory.solutions.validator import (
    ALLOWED_CLICK_MODIFIED_FILES,
    SolutionInputValidator,
    SolutionPatchValidator,
)

__all__ = [
    "ALLOWED_CLICK_MODIFIED_FILES",
    "CLICK_ADAPTER_NAME",
    "CLICK_ADAPTER_VERSION",
    "ClickSolutionAdapter",
    "ENGINE_VERSION",
    "PatchApplicationResult",
    "PatchApplicationStatus",
    "PatchBuilder",
    "REPORT_SCHEMA_VERSION",
    "ReferenceSolutionEngine",
    "SolutionInputValidator",
    "SolutionMetadata",
    "SolutionPatchValidator",
    "SolutionReport",
    "SolutionStatus",
    "SolutionValidationResult",
    "serialize_json_deterministic",
    "write_file_atomic",
    "write_solution_bundle_atomic",
    "write_solution_report_atomic",
]
