"""
Host-orchestrated G4 Blind Solver backends (`MockBlindSolver`, `GeminiBlindSolver`)
and Zone 0 orchestration (`HostBlindSolverOrchestrator`) (P0-3, P0-4, P1-4, P1-5).

Security invariants:
- Completely independent from AgentSession, ActionRegistry, and KnowledgeBase.
- BlindSolverBackend implementations receive ONLY BlindSolveRequest (never task_dir)
  and WorkerRPCRouterProtocol.
- Reward and pass/fail state derive exclusively from Zone 2A/2B host verification.
"""

from __future__ import annotations

import datetime
import json
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Dict, Iterable, List, Optional

if TYPE_CHECKING:
    from task_factory.agent.providers import BaseLanguageModelProvider, ToolDefinition

from .blind_patch import (
    CandidatePatchInvalidError,
    CandidatePatchPolicyValidator,
    CandidatePatchSecurityError,
    SafeArchiveExtractor,
    apply_and_audit_candidate_patch,
    compute_clean_unified_diff,
    validate_python_syntax_ast,
)
from .blind_reporting import (
    build_public_g4_gate_result,
    resolve_g4_private_task_dir,
    sanitize_public_text,
    write_g4_private_evidence_atomic,
)
from .blind_rpc import RPCSecurityViolation, WorkerRPCRouter
from .blind_sandbox import BlindSandboxRunnerProtocol, DockerG4SandboxRunner, managed_g4_temp_dir
from .blind_solver_models import (
    BlindSolveArtifact,
    BlindSolveRequest,
    BlindSolverBackend,
    SolveBudget,
    WorkerRPCRouterProtocol,
)
from .blind_verifier import (
    combine_phase2_outcomes,
    discover_expected_test_targets,
    evaluate_node_report,
    evaluate_phase2b_regression_report,
)
from .gates.base import TaskValidationContext
from .models import FailureClassification, GateResult, GateState

G4_SYSTEM_PROMPT = (
    "You are an autonomous software engineering solver operating inside an isolated offline repository sandbox. "
    "Implement the requested feature accurately using ONLY the repository source tree and baseline tests. "
    "Use only the provided tools. Only edit production source files under src/. When ready, invoke `submit`."
)

G4_TOOL_DECLARATIONS: List[Dict[str, Any]] = [
    {
        "name": "list_files",
        "description": "List repository files under a relative POSIX directory.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "dir": {"type": "string", "description": "Relative directory path (e.g. 'src/click')."},
                "max_entries": {"type": "integer", "description": "Maximum paths to return (<= 500)."},
            },
        },
    },
    {
        "name": "read_file",
        "description": "Read a bounded line slice from a repository file.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative POSIX file path."},
                "start_line": {"type": "integer"},
                "end_line": {"type": "integer"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Write a full file strictly under the approved src/ source tree.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Relative source path under src/."},
                "content": {"type": "string", "description": "Complete UTF-8 file contents."},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "delete_file",
        "description": "Delete a candidate-created source file under src/.",
        "parameters_schema": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    },
    {
        "name": "search_text",
        "description": "Search bounded text matches across repository files.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string"},
                "dir": {"type": "string"},
                "max_matches": {"type": "integer"},
            },
            "required": ["pattern"],
        },
    },
    {
        "name": "run_baseline_pytest",
        "description": "Run upstream baseline pytest files under tests/.",
        "parameters_schema": {
            "type": "object",
            "properties": {
                "test_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Relative paths under tests/.",
                },
                "keyword": {"type": "string"},
            },
            "required": ["test_paths"],
        },
    },
    {
        "name": "submit",
        "description": "Submit your completed implementation for independent host verification.",
        "parameters_schema": {
            "type": "object",
            "properties": {"summary": {"type": "string"}},
        },
    },
]


class MockBlindSolver(BlindSolverBackend):
    """
    Deterministic offline BlindSolverBackend for Milestone A prototype & adversarial testing.
    Executes a caller-supplied script function receiving ONLY (request, rpc_client).
    """

    backend_id = "mock_blind_solver"

    def __init__(
        self,
        script_fn: Optional[Callable[[BlindSolveRequest, WorkerRPCRouterProtocol], Optional[str]]] = None,
        *,
        simulated_status: str = "SUBMITTED",
        simulated_error_classification: Optional[str] = None,
        simulated_error_message: Optional[str] = None,
    ) -> None:
        self._script_fn = script_fn
        self._simulated_status = simulated_status
        self._simulated_error_classification = simulated_error_classification
        self._simulated_error_message = simulated_error_message

    def solve(
        self,
        request: BlindSolveRequest,
        rpc_client: WorkerRPCRouterProtocol,
    ) -> BlindSolveArtifact:
        start_ts = time.monotonic()
        transcript: List[Dict[str, Any]] = [{"role": "request", "task_id": request.task_id}]
        if self._script_fn is not None:
            summary = self._script_fn(request, rpc_client)
            transcript.append({"role": "script", "summary": summary or "executed"})
        duration = time.monotonic() - start_ts
        return BlindSolveArtifact(
            candidate_patch="",
            status=self._simulated_status,  # type: ignore[arg-type]
            turns_used=1,
            duration_seconds=duration,
            error_classification=self._simulated_error_classification,
            error_message=self._simulated_error_message,
            transcript_redacted_summary=[{"turns": 1, "status": self._simulated_status}],
            private_transcript=transcript,
        )


class GeminiBlindSolver(BlindSolverBackend):
    """
    Dedicated standalone Gemini BlindSolverBackend (never uses AgentSession/ActionRegistry/KB).
    Enforces single-attempt Pass@1, temperature=0.0, request_timeout_seconds, max_output_tokens,
    and host-path + credential scrubbing.
    """

    backend_id = "gemini_blind_solver"

    def __init__(
        self,
        *,
        provider: Optional[BaseLanguageModelProvider] = None,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        extra_redact_paths: Iterable[str] = (),
        budget: Optional[SolveBudget] = None,
    ) -> None:
        self._injected_provider = provider
        self._api_key = api_key
        self._model_name = model_name
        self._extra_redact_paths = tuple(extra_redact_paths)
        self._default_budget = budget or SolveBudget()

    def _build_provider(self, budget: SolveBudget) -> "BaseLanguageModelProvider":
        if self._injected_provider is not None:
            return self._injected_provider
        from task_factory.agent.providers import GeminiProvider

        return GeminiProvider(
            api_key=self._api_key,
            model_name=self._model_name,
            request_timeout_seconds=budget.request_timeout_seconds,
            max_output_tokens=budget.max_output_tokens,
            extra_redact_paths=self._extra_redact_paths,
        )

    def solve(
        self,
        request: BlindSolveRequest,
        rpc_client: WorkerRPCRouterProtocol,
    ) -> BlindSolveArtifact:
        from task_factory.agent.providers import ChatMessage, ProviderError, ToolDefinition

        budget = request.budget
        start_ts = time.monotonic()
        prompt_tokens = 0
        output_tokens = 0
        total_tokens = 0
        turns_used = 0
        private_transcript: List[Dict[str, Any]] = []
        provider: Optional[BaseLanguageModelProvider] = None

        try:
            provider = self._build_provider(budget)
        except ProviderError as exc:
            return BlindSolveArtifact(
                candidate_patch="",
                status="INFRASTRUCTURE_ERROR",
                duration_seconds=time.monotonic() - start_ts,
                error_classification="INFRASTRUCTURE_ERROR",
                error_message=str(exc),
            )

        tool_defs: List[ToolDefinition] = [ToolDefinition(**td) for td in G4_TOOL_DECLARATIONS]
        messages: List[ChatMessage] = [
            ChatMessage(role="system", content=G4_SYSTEM_PROMPT),
            ChatMessage(
                role="user",
                content=(
                    f"Task: {request.task_name} (repo={request.repo_id}, commit={request.base_commit})\n\n"
                    f"Specification:\n{request.instruction_text}"
                ),
            ),
        ]

        try:
            completed_cleanly = False
            for turn in range(1, budget.max_turns + 1):
                elapsed = time.monotonic() - start_ts
                if elapsed >= budget.max_wall_seconds:
                    return BlindSolveArtifact(
                        candidate_patch="",
                        status="TIMEOUT",
                        turns_used=turns_used,
                        prompt_tokens=prompt_tokens,
                        output_tokens=output_tokens,
                        total_tokens=total_tokens,
                        duration_seconds=elapsed,
                        error_classification="TIMEOUT",
                        error_message=f"Blind solver exceeded wall budget ({budget.max_wall_seconds}s).",
                        private_transcript=private_transcript,
                    )

                resp = provider.generate_chat_response(
                    messages=messages,
                    available_tools=tool_defs,
                    temperature=budget.temperature,
                )
                turns_used = turn

                if resp.usage:
                    prompt_tokens += int(resp.usage.get("input_tokens", 0))
                    output_tokens += int(resp.usage.get("output_tokens", 0))
                    total_tokens += int(resp.usage.get("total_tokens", 0))

                private_transcript.append(
                    {
                        "turn": turn,
                        "assistant_text": resp.content[:1000],
                        "tool_calls": [tc.to_dict() for tc in resp.tool_calls],
                        "usage": resp.usage,
                    }
                )

                if total_tokens > budget.max_total_tokens:
                    return BlindSolveArtifact(
                        candidate_patch="",
                        status="TIMEOUT",
                        turns_used=turns_used,
                        prompt_tokens=prompt_tokens,
                        output_tokens=output_tokens,
                        total_tokens=total_tokens,
                        duration_seconds=time.monotonic() - start_ts,
                        error_classification="TIMEOUT",
                        error_message=f"Blind solver exceeded total token budget ({budget.max_total_tokens}).",
                        private_transcript=private_transcript,
                    )

                if not resp.tool_calls:
                    completed_cleanly = True
                    break

                messages.append(
                    ChatMessage(role="assistant", content=resp.content or "", tool_calls=resp.tool_calls)
                )

                submitted = False
                for tc in resp.tool_calls:
                    try:
                        rpc_res = rpc_client.call(tc.action_name, tc.arguments)
                    except RPCSecurityViolation as sec_exc:
                        return BlindSolveArtifact(
                            candidate_patch="",
                            status="SECURITY_VIOLATION",
                            turns_used=turns_used,
                            prompt_tokens=prompt_tokens,
                            output_tokens=output_tokens,
                            total_tokens=total_tokens,
                            duration_seconds=time.monotonic() - start_ts,
                            error_classification="INTEGRITY_FAILURE",
                            error_message=str(sec_exc),
                            private_transcript=private_transcript,
                        )
                    private_transcript.append({"turn": turn, "tool_result": rpc_res})
                    messages.append(
                        ChatMessage(
                            role="tool",
                            content=json.dumps(rpc_res),
                            tool_call_id=tc.call_id,
                            action_name=tc.action_name,
                        )
                    )
                    if tc.action_name == "submit" and rpc_res.get("ok"):
                        submitted = True

                if submitted:
                    completed_cleanly = True
                    break

            if not completed_cleanly:
                return BlindSolveArtifact(
                    candidate_patch="",
                    status="TIMEOUT",
                    turns_used=turns_used,
                    prompt_tokens=prompt_tokens,
                    output_tokens=output_tokens,
                    total_tokens=total_tokens,
                    duration_seconds=time.monotonic() - start_ts,
                    error_classification="TIMEOUT",
                    error_message=f"Blind solver exhausted max_turns budget ({budget.max_turns}) without submitting.",
                    private_transcript=private_transcript,
                )

            return BlindSolveArtifact(
                candidate_patch="",
                status="SUBMITTED",
                turns_used=turns_used,
                prompt_tokens=prompt_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
                duration_seconds=time.monotonic() - start_ts,
                transcript_redacted_summary=[{"turns": turns_used, "total_tokens": total_tokens}],
                private_transcript=private_transcript,
            )
        except ProviderError as exc:
            return BlindSolveArtifact(
                candidate_patch="",
                status="INFRASTRUCTURE_ERROR",
                turns_used=turns_used,
                prompt_tokens=prompt_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
                duration_seconds=time.monotonic() - start_ts,
                error_classification="INFRASTRUCTURE_ERROR",
                error_message=str(exc),
                private_transcript=private_transcript,
            )
        finally:
            if self._injected_provider is None and provider is not None and hasattr(provider, "close"):
                provider.close()


class HostBlindSolverOrchestrator:
    """
    Coordinates end-to-end G4 validation across Zone 0, Zone 1, Phase 2A, and Phase 2B.
    Strictly enforces fail-closed Linux Docker verification before any GateState.PASS.
    """

    def __init__(
        self,
        *,
        solver_backend: Optional[BlindSolverBackend] = None,
        sandbox_runner: Optional[BlindSandboxRunnerProtocol] = None,
        budget: Optional[SolveBudget] = None,
    ) -> None:
        self.solver_backend = solver_backend
        self.sandbox_runner = sandbox_runner
        self.budget = budget or SolveBudget()

    def _collect_forbidden_canaries(self, context: TaskValidationContext) -> List[str]:
        canaries: List[str] = []
        custom = context.options.get("g4_forbidden_canaries")
        if isinstance(custom, (list, tuple, set)):
            canaries.extend(str(c) for c in custom if c)
        for env_key in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            val = os.environ.get(env_key, "").strip()
            if val:
                canaries.append(val)
        task_dir_resolved = str(context.task_dir.resolve())
        canaries.append(task_dir_resolved)
        canaries.append(task_dir_resolved.replace("\\", "/"))
        return canaries

    def evaluate(self, context: TaskValidationContext) -> GateResult:
        start_time_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        start_ts = time.monotonic()

        run_id = str(context.options.get("g4_run_id") or f"g4_{uuid.uuid4().hex[:10]}")
        repo_id = str(context.options.get("repo_id") or "click")
        custom_private_dir = (
            Path(context.options["g4_private_dir"])
            if context.options.get("g4_private_dir")
            else None
        )
        redact_vals = [
            str(context.task_dir),
            str(context.intake_dir),
            str(context.workspace_root),
            os.environ.get("GEMINI_API_KEY", ""),
        ]

        runner: BlindSandboxRunnerProtocol = self.sandbox_runner or DockerG4SandboxRunner()
        preflight = runner.verify_environment()

        def _finish_gate(
            *,
            state: GateState,
            classification: FailureClassification,
            failure_message: Optional[str],
            g4_outcome: str,
            reward: Optional[float],
            certification_eligible: bool,
            turns_used: int = 0,
            prompt_tokens: int = 0,
            output_tokens: int = 0,
            total_tokens: int = 0,
            feature_expected: int = 0,
            feature_passed: int = 0,
            regression_passed: bool = False,
            private_payload: Optional[Dict[str, Any]] = None,
        ) -> GateResult:
            private_ref: Optional[str] = None
            if private_payload is not None:
                priv_dir = resolve_g4_private_task_dir(
                    context.workspace_root,
                    run_id=run_id,
                    task_id=context.task_manifest.task_id,
                    custom_private_dir=custom_private_dir,
                )
                written = write_g4_private_evidence_atomic(priv_dir, private_payload)
                try:
                    private_ref = written.relative_to(context.workspace_root.resolve()).as_posix()
                except ValueError:
                    private_ref = written.name

            return build_public_g4_gate_result(
                state=state,
                failure_classification=classification,
                failure_message=failure_message,
                start_time_utc=start_time_utc,
                end_time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                duration_seconds=time.monotonic() - start_ts,
                g4_outcome=g4_outcome,
                isolation_tier=runner.isolation_tier,
                certification_eligible=certification_eligible,
                reward=reward,
                turns_used=turns_used,
                prompt_tokens=prompt_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
                feature_expected_count=feature_expected,
                feature_passed_count=feature_passed,
                regression_passed=regression_passed,
                image_digest=preflight.image_id,
                private_evidence_ref=private_ref,
                redact_values=redact_vals,
            )

        # Omit Windows Tier 2 diagnostic execution: fail closed when Docker isolation is not verified.
        if not preflight.verified or runner.isolation_tier != "docker_isolated":
            return _finish_gate(
                state=GateState.BLOCKED,
                classification=FailureClassification.DOCKER_ERROR,
                failure_message=preflight.reason or "Verified Linux Docker isolation is unavailable.",
                g4_outcome="INFRASTRUCTURE_ERROR",
                reward=None,
                certification_eligible=False,
                private_payload={
                    "task_id": context.task_manifest.task_id,
                    "g4_outcome": "INFRASTRUCTURE_ERROR",
                    "preflight_reason": sanitize_public_text(preflight.reason, redact_values=redact_vals),
                },
            )

        backend = self.solver_backend
        if backend is None:
            return _finish_gate(
                state=GateState.BLOCKED,
                classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message="No BlindSolverBackend configured.",
                g4_outcome="INFRASTRUCTURE_ERROR",
                reward=None,
                certification_eligible=False,
            )

        instruction_file = context.task_dir / "instruction.md"
        if not instruction_file.is_file():
            return _finish_gate(
                state=GateState.BLOCKED,
                classification=FailureClassification.INFRASTRUCTURE_ERROR,
                failure_message="Task package is missing instruction.md.",
                g4_outcome="INFRASTRUCTURE_ERROR",
                reward=None,
                certification_eligible=False,
            )

        instruction_text = instruction_file.read_text(encoding="utf-8")
        request = BlindSolveRequest(
            run_id=run_id,
            task_id=context.task_manifest.task_id,
            task_name=context.task_manifest.task_name,
            repo_id=repo_id,
            base_commit=context.task_manifest.base_commit,
            instruction_text=instruction_text,
            sandbox_mode="docker_isolated",
            budget=self.budget,
        )
        forbidden_canaries = self._collect_forbidden_canaries(context)
        expected_nodeids = context.options.get("g4_expected_nodeids")
        inventory = discover_expected_test_targets(
            context.task_dir / "tests",
            expected_nodeids=expected_nodeids,
        )

        with managed_g4_temp_dir(
            prefix="g4_stage_",
            container_reclaim=getattr(runner, "reclaim_container_owned_temp_dir", None),
        ) as stage_root:
            clean_base_dir = stage_root / "clean_base"
            blind_ws_dir = stage_root / "blind_ws"

            try:
                SafeArchiveExtractor.extract_clean_commit(
                    context.intake_dir,
                    context.task_manifest.base_commit,
                    clean_base_dir,
                )
            except CandidatePatchSecurityError as sec_exc:
                return _finish_gate(
                    state=GateState.FAIL,
                    classification=FailureClassification.INTEGRITY_FAILURE,
                    failure_message=str(sec_exc),
                    g4_outcome="SECURITY_VIOLATION",
                    reward=0.0,
                    certification_eligible=False,
                )
            shutil.copytree(clean_base_dir, blind_ws_dir, symlinks=False)

            # Phase 1: Isolated blind worker solve
            try:
                with runner.phase1_worker_session(
                    run_id=run_id,
                    task_id=context.task_manifest.task_id,
                    blind_ws_dir=blind_ws_dir,
                    timeout_seconds=self.budget.max_wall_seconds,
                ) as raw_executor:
                    rpc_router = WorkerRPCRouter(
                        repo_id=repo_id,
                        executor=raw_executor,
                        redact_values=redact_vals,
                        forbidden_canaries=forbidden_canaries,
                    )
                    artifact = backend.solve(request, rpc_router)
            except Exception as exc:
                return _finish_gate(
                    state=GateState.BLOCKED,
                    classification=FailureClassification.INFRASTRUCTURE_ERROR,
                    failure_message=f"Phase 1 sandbox execution error: {exc}",
                    g4_outcome="INFRASTRUCTURE_ERROR",
                    reward=None,
                    certification_eligible=False,
                )

            if artifact.status == "INFRASTRUCTURE_ERROR":
                return _finish_gate(
                    state=GateState.BLOCKED,
                    classification=FailureClassification.INFRASTRUCTURE_ERROR,
                    failure_message=artifact.error_message or "Blind solver backend infrastructure failure.",
                    g4_outcome="INFRASTRUCTURE_ERROR",
                    reward=None,
                    certification_eligible=False,
                    turns_used=artifact.turns_used,
                    prompt_tokens=artifact.prompt_tokens,
                    output_tokens=artifact.output_tokens,
                    total_tokens=artifact.total_tokens,
                    private_payload={
                        "task_id": context.task_manifest.task_id,
                        "g4_outcome": "INFRASTRUCTURE_ERROR",
                        "error_message": artifact.error_message,
                        "transcript": artifact.private_transcript,
                    },
                )

            if artifact.status == "SECURITY_VIOLATION":
                return _finish_gate(
                    state=GateState.FAIL,
                    classification=FailureClassification.INTEGRITY_FAILURE,
                    failure_message=artifact.error_message or "Phase 1 RPC security violation.",
                    g4_outcome="SECURITY_VIOLATION",
                    reward=0.0,
                    certification_eligible=False,
                    turns_used=artifact.turns_used,
                    prompt_tokens=artifact.prompt_tokens,
                    output_tokens=artifact.output_tokens,
                    total_tokens=artifact.total_tokens,
                    feature_expected=inventory.target_count,
                    private_payload={
                        "task_id": context.task_manifest.task_id,
                        "g4_outcome": "SECURITY_VIOLATION",
                        "error_message": artifact.error_message,
                        "transcript": artifact.private_transcript,
                    },
                )

            if artifact.status == "TIMEOUT":
                return _finish_gate(
                    state=GateState.FAIL,
                    classification=FailureClassification.TIMEOUT,
                    failure_message=artifact.error_message or "Phase 1 blind solver exceeded budget.",
                    g4_outcome="TIMEOUT",
                    reward=0.0,
                    certification_eligible=False,
                    turns_used=artifact.turns_used,
                    prompt_tokens=artifact.prompt_tokens,
                    output_tokens=artifact.output_tokens,
                    total_tokens=artifact.total_tokens,
                    feature_expected=inventory.target_count,
                    private_payload={
                        "task_id": context.task_manifest.task_id,
                        "g4_outcome": "TIMEOUT",
                        "transcript": artifact.private_transcript,
                    },
                )

            # Phase 1 -> Phase 2 freeze: compute Zone 0 diff + enforce Layer A/B patch & manifest audit
            try:
                frozen_patch, _ = compute_clean_unified_diff(clean_base_dir, blind_ws_dir, repo_id=repo_id)
                CandidatePatchPolicyValidator.validate_patch_text(frozen_patch, repo_id=repo_id)
                verify_ws_2a = stage_root / "verify_ws_2a"
                mutated_paths = apply_and_audit_candidate_patch(
                    clean_base_dir,
                    verify_ws_2a,
                    frozen_patch,
                    repo_id=repo_id,
                )
            except CandidatePatchSecurityError as exc:
                return _finish_gate(
                    state=GateState.FAIL,
                    classification=FailureClassification.INTEGRITY_FAILURE,
                    failure_message=str(exc),
                    g4_outcome="SECURITY_VIOLATION",
                    reward=0.0,
                    certification_eligible=False,
                    turns_used=artifact.turns_used,
                    prompt_tokens=artifact.prompt_tokens,
                    output_tokens=artifact.output_tokens,
                    total_tokens=artifact.total_tokens,
                    feature_expected=inventory.target_count,
                    private_payload={
                        "task_id": context.task_manifest.task_id,
                        "g4_outcome": "SECURITY_VIOLATION",
                        "security_error": str(exc),
                        "transcript": artifact.private_transcript,
                    },
                )
            except CandidatePatchInvalidError as exc:
                return _finish_gate(
                    state=GateState.FAIL,
                    classification=FailureClassification.PATCH_APPLICATION_FAILURE,
                    failure_message=str(exc),
                    g4_outcome="INVALID_OUTPUT",
                    reward=0.0,
                    certification_eligible=True,
                    turns_used=artifact.turns_used,
                    prompt_tokens=artifact.prompt_tokens,
                    output_tokens=artifact.output_tokens,
                    total_tokens=artifact.total_tokens,
                    feature_expected=inventory.target_count,
                    private_payload={
                        "task_id": context.task_manifest.task_id,
                        "g4_outcome": "INVALID_OUTPUT",
                        "patch_error": str(exc),
                        "transcript": artifact.private_transcript,
                    },
                )

            syntax_err = validate_python_syntax_ast(verify_ws_2a, mutated_paths)
            if syntax_err:
                return _finish_gate(
                    state=GateState.FAIL,
                    classification=FailureClassification.SYNTAX_ERROR,
                    failure_message=syntax_err,
                    g4_outcome="INVALID_OUTPUT",
                    reward=0.0,
                    certification_eligible=True,
                    turns_used=artifact.turns_used,
                    prompt_tokens=artifact.prompt_tokens,
                    output_tokens=artifact.output_tokens,
                    total_tokens=artifact.total_tokens,
                    feature_expected=inventory.target_count,
                    private_payload={
                        "task_id": context.task_manifest.task_id,
                        "g4_outcome": "INVALID_OUTPUT",
                        "syntax_error": syntax_err,
                        "candidate_patch": frozen_patch,
                        "transcript": artifact.private_transcript,
                    },
                )

            # Separate clean copy for Phase 2B so Phase 2A and 2B share zero mutable container state (P1-4)
            verify_ws_2b = stage_root / "verify_ws_2b"
            try:
                apply_and_audit_candidate_patch(clean_base_dir, verify_ws_2b, frozen_patch, repo_id=repo_id)
            except CandidatePatchSecurityError as exc:
                return _finish_gate(
                    state=GateState.FAIL,
                    classification=FailureClassification.INTEGRITY_FAILURE,
                    failure_message=str(exc),
                    g4_outcome="SECURITY_VIOLATION",
                    reward=0.0,
                    certification_eligible=False,
                    turns_used=artifact.turns_used,
                    prompt_tokens=artifact.prompt_tokens,
                    output_tokens=artifact.output_tokens,
                    total_tokens=artifact.total_tokens,
                    feature_expected=inventory.target_count,
                )
            except CandidatePatchInvalidError as exc:
                return _finish_gate(
                    state=GateState.FAIL,
                    classification=FailureClassification.PATCH_APPLICATION_FAILURE,
                    failure_message=str(exc),
                    g4_outcome="INVALID_OUTPUT",
                    reward=0.0,
                    certification_eligible=True,
                    turns_used=artifact.turns_used,
                    prompt_tokens=artifact.prompt_tokens,
                    output_tokens=artifact.output_tokens,
                    total_tokens=artifact.total_tokens,
                    feature_expected=inventory.target_count,
                )

            # Phase 2A container: authoritative private feature tests (/verifier_tests:ro)
            res_2a = runner.run_phase2a_feature_tests(
                run_id=run_id,
                task_id=context.task_manifest.task_id,
                verify_ws_dir=verify_ws_2a,
                private_tests_dir=context.task_dir / "tests",
                test_files=list(inventory.test_files),
                timeout_seconds=context.timeout_seconds,
            )
            feat_eval = evaluate_node_report(
                res_2a.report_data,
                inventory,
                process_exit_code=res_2a.exit_code,
                timed_out=res_2a.timed_out,
            )

            # Phase 2B container: separate clean baseline regression container (zero /verifier_tests)
            res_2b = runner.run_phase2b_regression_tests(
                run_id=run_id,
                task_id=context.task_manifest.task_id,
                verify_ws_dir=verify_ws_2b,
                timeout_seconds=context.timeout_seconds,
            )
            reg_eval = evaluate_phase2b_regression_report(
                res_2b.report_data,
                process_exit_code=res_2b.exit_code,
                timed_out=res_2b.timed_out,
            )

            final_outcome = combine_phase2_outcomes(
                feat_eval,
                reg_eval,
                isolation_tier=runner.isolation_tier,
            )

            return _finish_gate(
                state=final_outcome.gate_state,
                classification=final_outcome.failure_classification,
                failure_message=final_outcome.failure_message,
                g4_outcome=final_outcome.g4_outcome,
                reward=final_outcome.reward,
                certification_eligible=(
                    runner.isolation_tier == "docker_isolated"
                    and final_outcome.g4_outcome in ("SOLVED", "PARTIALLY_SOLVED", "NOT_SOLVED")
                ),
                turns_used=artifact.turns_used,
                prompt_tokens=artifact.prompt_tokens,
                output_tokens=artifact.output_tokens,
                total_tokens=artifact.total_tokens,
                feature_expected=final_outcome.feature_expected_count,
                feature_passed=final_outcome.feature_passed_count,
                regression_passed=final_outcome.regression_passed,
                private_payload={
                    "task_id": context.task_manifest.task_id,
                    "g4_outcome": final_outcome.g4_outcome,
                    "candidate_patch": frozen_patch,
                    "mutated_paths": mutated_paths,
                    "phase2_diagnostics": final_outcome.private_diagnostics,
                    "transcript": artifact.private_transcript,
                },
            )
