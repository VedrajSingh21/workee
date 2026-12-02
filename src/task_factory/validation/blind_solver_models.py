"""
Strict trust-boundary data contracts for G4 Blind Solver validation.

Invariants:
- BlindSolveRequest NEVER contains task_dir, intake_dir, solution paths, private test paths,
  task.toml artifacts hints, or API keys.
- BlindSolverBackend never returns authoritative reward or pass/fail verdicts; reward is
  derived exclusively by Zone 2 host verification.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional, Protocol, Tuple, runtime_checkable


@dataclass(frozen=True)
class SolveBudget:
    """Deterministic resource and token budgets for single-attempt (Pass@1) blind solving."""

    max_turns: int = 20
    max_wall_seconds: float = 180.0
    max_output_tokens: int = 4096
    max_total_tokens: int = 120_000
    request_timeout_seconds: float = 60.0
    temperature: float = 0.0

    def __post_init__(self) -> None:
        if self.max_turns <= 0:
            raise ValueError(f"max_turns must be > 0, got {self.max_turns}")
        if self.max_wall_seconds <= 0.0:
            raise ValueError(f"max_wall_seconds must be > 0, got {self.max_wall_seconds}")
        if self.max_output_tokens <= 0:
            raise ValueError(f"max_output_tokens must be > 0, got {self.max_output_tokens}")
        if self.max_total_tokens <= 0:
            raise ValueError(f"max_total_tokens must be > 0, got {self.max_total_tokens}")
        if self.request_timeout_seconds <= 0.0:
            raise ValueError(f"request_timeout_seconds must be > 0, got {self.request_timeout_seconds}")
        if self.temperature < 0.0 or self.temperature > 2.0:
            raise ValueError(f"temperature must be in [0.0, 2.0], got {self.temperature}")


@dataclass(frozen=True)
class BlindSolveRequest:
    """Public-only input contract delivered to a BlindSolverBackend."""

    run_id: str
    task_id: str
    task_name: str
    repo_id: str
    base_commit: str
    instruction_text: str
    sandbox_mode: Literal["docker_isolated"] = "docker_isolated"
    budget: SolveBudget = field(default_factory=SolveBudget)
    allowed_tools: Tuple[str, ...] = (
        "list_files",
        "read_file",
        "write_file",
        "delete_file",
        "search_text",
        "run_baseline_pytest",
        "submit",
    )

    def __post_init__(self) -> None:
        if not self.task_id.strip():
            raise ValueError("BlindSolveRequest.task_id cannot be empty.")
        if not self.base_commit.strip():
            raise ValueError("BlindSolveRequest.base_commit cannot be empty.")
        if not self.instruction_text.strip():
            raise ValueError("BlindSolveRequest.instruction_text cannot be empty.")
        if self.sandbox_mode != "docker_isolated":
            raise ValueError(
                f"Unsupported sandbox_mode '{self.sandbox_mode}'. Only 'docker_isolated' is permitted."
            )


@dataclass(frozen=True)
class BlindSolveArtifact:
    """Output emitted from Phase 1 host orchestrator after Zone 1 freeze."""

    candidate_patch: str
    status: Literal["SUBMITTED", "TIMEOUT", "INFRASTRUCTURE_ERROR", "SECURITY_VIOLATION"]
    turns_used: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    duration_seconds: float = 0.0
    error_classification: Optional[str] = None
    error_message: Optional[str] = None
    transcript_redacted_summary: List[Dict[str, Any]] = field(default_factory=list)
    private_transcript: List[Dict[str, Any]] = field(default_factory=list)


@runtime_checkable
class WorkerRPCRouterProtocol(Protocol):
    """Typed RPC boundary between Zone 0 host solver and Zone 1 offline worker."""

    def call(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Executes one validated narrow RPC method in the Zone 1 worker."""
        ...


@runtime_checkable
class BlindSolverBackend(Protocol):
    """Interface that blind solver backends must implement (no task_dir access)."""

    backend_id: str

    def solve(
        self,
        request: BlindSolveRequest,
        rpc_client: WorkerRPCRouterProtocol,
    ) -> BlindSolveArtifact:
        """Attempts to solve the task solely via BlindSolveRequest and WorkerRPC."""
        ...
