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
from .mutation import (
    DiffScopedMutationEngine,
    MutantCandidate,
    MutantEvaluationResult,
    MutantStatus,
    compute_mutation_score_metrics,
    generate_mutants_from_patch,
    parse_patch_added_lines,
)
from .serialization import (
    compute_directory_hash,
    compute_file_sha256,
    serialize_json_deterministic,
    write_validation_report_atomic,
)
from .taxonomy import classify_test_failure
from .blind_patch import (
    CandidatePatchInvalidError,
    CandidatePatchPolicyValidator,
    CandidatePatchSecurityError,
    SafeArchiveExtractor,
    WorkspaceManifestAuditor,
)
from .blind_reporting import build_public_g4_gate_result, write_g4_private_evidence_atomic
from .blind_rpc import RPCSecurityViolation, RPCValidationError, WorkerRPCRouter
from .blind_sandbox import DockerG4SandboxRunner, DockerPreFlightStatus
from .blind_solver import GeminiBlindSolver, HostBlindSolverOrchestrator, MockBlindSolver
from .blind_solver_models import (
    BlindSolveArtifact,
    BlindSolveRequest,
    BlindSolverBackend,
    SolveBudget,
    WorkerRPCRouterProtocol,
)
from .blind_verifier import (
    ExpectedTestInventory,
    Phase2VerificationOutcome,
    discover_expected_test_targets,
    evaluate_node_report,
)
from .g4_certification import (
    CertificationCheckResult,
    CertificationStatus,
    G4CertificationHarness,
    G4CertificationReport,
    validate_certification_report_completeness,
)

__all__ = [
    "QualityValidationEngine",
    "DiffScopedMutationEngine",
    "MutantCandidate",
    "MutantEvaluationResult",
    "MutantStatus",
    "compute_mutation_score_metrics",
    "generate_mutants_from_patch",
    "parse_patch_added_lines",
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
    "SolveBudget",
    "BlindSolveRequest",
    "BlindSolveArtifact",
    "BlindSolverBackend",
    "WorkerRPCRouterProtocol",
    "SafeArchiveExtractor",
    "CandidatePatchPolicyValidator",
    "CandidatePatchSecurityError",
    "CandidatePatchInvalidError",
    "WorkspaceManifestAuditor",
    "WorkerRPCRouter",
    "RPCValidationError",
    "RPCSecurityViolation",
    "DockerG4SandboxRunner",
    "DockerPreFlightStatus",
    "GeminiBlindSolver",
    "MockBlindSolver",
    "HostBlindSolverOrchestrator",
    "ExpectedTestInventory",
    "Phase2VerificationOutcome",
    "discover_expected_test_targets",
    "evaluate_node_report",
    "build_public_g4_gate_result",
    "write_g4_private_evidence_atomic",
    "CertificationStatus",
    "CertificationCheckResult",
    "G4CertificationReport",
    "G4CertificationHarness",
    "validate_certification_report_completeness",
]
