"""
Model provider abstraction and implementations for Conversational Terminal Agent.
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional


class ProviderError(Exception):
    """Raised when model provider encounters an authentication, network, or schema error."""


@dataclass
class ToolCall:
    """Represents a structured action/tool call emitted by the model."""
    call_id: str
    action_name: str
    arguments: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ChatMessage:
    """Represents a message in the conversation history."""
    role: str  # "system", "user", "assistant", "tool"
    content: str
    tool_calls: Optional[List[ToolCall]] = None
    tool_call_id: Optional[str] = None
    action_name: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "role": self.role,
            "content": self.content,
        }
        if self.tool_calls:
            d["tool_calls"] = [tc.to_dict() for tc in self.tool_calls]
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        if self.action_name:
            d["action_name"] = self.action_name
        return d


@dataclass
class ProviderResponse:
    """Response returned from model provider."""
    content: str
    tool_calls: List[ToolCall] = field(default_factory=list)
    finish_reason: str = "stop"


@dataclass
class ToolDefinition:
    """Definition of a callable action tool."""
    name: str
    description: str
    parameters_schema: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class BaseLanguageModelProvider(ABC):
    """Abstract base class for all language model providers."""

    @abstractmethod
    def generate_chat_response(
        self,
        messages: List[ChatMessage],
        available_tools: List[ToolDefinition],
        temperature: float = 0.0,
    ) -> ProviderResponse:
        """Generates conversational response and/or tool calls."""
        pass


APPROVED_REPOS = {"click", "jsoncpp", "zod"}


def extract_context_from_messages(
    messages: List[ChatMessage],
    default_repo: str = "click",
) -> tuple[str, Optional[str]]:
    """
    Extracts the active repository ID and commit SHA by inspecting recent message history.
    Searches user messages and tool calls backward from the most recent.
    Prevents cross-repository commit leakage when the user switches repositories.
    """
    detected_repo: Optional[str] = None
    detected_commit: Optional[str] = None
    repo_msg_index: Optional[int] = None
    commit_msg_index: Optional[int] = None

    import re

    for rev_idx, msg in enumerate(reversed(messages)):
        msg_repo: Optional[str] = None
        msg_commit: Optional[str] = None

        # 1. Check if tool calls in assistant messages had arguments
        if msg.tool_calls:
            for tc in msg.tool_calls:
                if isinstance(tc.arguments, dict):
                    if not msg_repo and tc.arguments.get("repo_id"):
                        msg_repo = tc.arguments["repo_id"]
                    if not msg_commit and tc.arguments.get("commit_sha"):
                        msg_commit = tc.arguments["commit_sha"]

        # 2. Check text content
        text = msg.content or ""
        tokens = re.findall(r"\b[a-zA-Z0-9_-]+\b", text.lower())
        for r in APPROVED_REPOS:
            if not msg_repo and r in tokens:
                msg_repo = r

        # Look for explicit 40-char commit SHA
        sha_matches = re.findall(r"\b[0-9a-fA-F]{40}\b", text)
        if not msg_commit and sha_matches:
            msg_commit = sha_matches[0]

        if not detected_repo and msg_repo:
            detected_repo = msg_repo
            repo_msg_index = rev_idx

        if not detected_commit and msg_commit:
            detected_commit = msg_commit
            commit_msg_index = rev_idx

    # If the detected commit occurred in a message older than the repository switch,
    # it belongs to the previous repository and must not bleed across.
    if detected_repo and detected_commit and repo_msg_index is not None and commit_msg_index is not None:
        if commit_msg_index > repo_msg_index:
            detected_commit = None

    return detected_repo or default_repo, detected_commit


class MockProvider(BaseLanguageModelProvider):
    """
    Deterministic mock provider for automated tests and offline execution.
    Can be configured with scripted responses or intent-matching rules.
    """

    def __init__(
        self,
        scripted_responses: Optional[List[ProviderResponse]] = None,
        custom_rule_matcher: Optional[Callable[[List[ChatMessage]], Optional[ProviderResponse]]] = None,
        default_repo: str = "click",
        config: Optional[TaskFactoryConfig] = None,
    ):
        self.scripted_responses: List[ProviderResponse] = scripted_responses or []
        self.custom_rule_matcher = custom_rule_matcher
        self.default_repo = default_repo
        self.config = config
        self.call_history: List[List[ChatMessage]] = []

    def generate_chat_response(
        self,
        messages: List[ChatMessage],
        available_tools: List[ToolDefinition],
        temperature: float = 0.0,
    ) -> ProviderResponse:
        self.call_history.append(list(messages))

        if self.custom_rule_matcher:
            matched = self.custom_rule_matcher(messages)
            if matched is not None:
                return matched

        if self.scripted_responses:
            return self.scripted_responses.pop(0)

        # If the last message is from a tool, return conversational summary and next stage
        if messages and messages[-1].role == "tool":
            last_tool = messages[-1]
            try:
                res_data = json.loads(last_tool.content)
                summary_text = res_data.get("summary", "Tool executed successfully.")
                action_name = res_data.get("action_name", "")
                success = res_data.get("success", True)
            except Exception:
                summary_text = "Tool executed."
                action_name = ""
                success = True

            if not success:
                return ProviderResponse(
                    content=f"Operation was not completed: {summary_text}\nPipeline execution stopped to prevent dependent errors.",
                    tool_calls=[],
                )

            if action_name == "get_progress":
                return ProviderResponse(content=summary_text, tool_calls=[])

            # Recommend next logical stage after successful tool execution
            repo_id, _ = extract_context_from_messages(messages, default_repo=self.default_repo)
            next_stage_hint = ""
            if action_name == "intake_repo":
                next_stage_hint = f"\n\nStage 1 (Intake) complete! Next recommended stage: Static AST Analysis ('analyze {repo_id}')."
            elif action_name == "inspect_repo":
                next_stage_hint = f"\n\nStage 2 (AST Analysis) complete! Next recommended stage: Feature Opportunity Discovery ('discover opportunities for {repo_id}')."
            elif action_name == "discover_features":
                next_stage_hint = f"\n\nStage 3 (Discovery) complete! Next recommended stage: Task Specification Generation ('generate specs for {repo_id}')."
            elif action_name == "generate_specs":
                next_stage_hint = f"\n\nStage 4 (Specification) complete! Next recommended stage: Reference Solutions & Behavioral Tests ('generate solutions', 'generate tests')."
            elif action_name == "generate_solutions":
                next_stage_hint = f"\n\nStage 5 (Reference Solutions) complete! Next recommended stage: Behavioral Test Suite Generation ('generate tests for {repo_id}')."
            elif action_name == "generate_tests":
                next_stage_hint = f"\n\nStage 6 (Feature Tests) complete! Next recommended stage: Multi-Gate Quality Validation ('validate tasks')."
            elif action_name == "validate_tasks":
                next_stage_hint = "\n\nStage 7 (Quality Validation) complete across benchmark tasks."

            return ProviderResponse(content=f"{summary_text}{next_stage_hint}", tool_calls=[])

        # Analyze latest user message
        last_msg = messages[-1].content.strip().lower() if messages else ""
        repo_id, commit_sha = extract_context_from_messages(messages, default_repo=self.default_repo)
        repo_args: Dict[str, Any] = {"repo_id": repo_id}
        if commit_sha:
            repo_args["commit_sha"] = commit_sha

        import re

        # 1. Greetings
        if re.search(r"^(hi+|hello|hey|greetings|good\s+(morning|afternoon|evening))\b", last_msg):
            greeting_reply = (
                "Hello! I am RepoMind, your repository intelligence and coding task factory assistant.\n\n"
                "I can help you orchestrate the complete benchmark task engineering lifecycle:\n"
                "  1. Intake: Clone/fetch approved repositories at immutable commits ('intake click')\n"
                "  2. Analysis: Inspect repository AST and public API surface ('analyze click')\n"
                "  3. Discovery: Identify feature opportunities and capability gaps ('discover opportunities')\n"
                "  4. Specifications: Generate structured benchmark task blueprints ('generate specs')\n"
                "  5. Solutions & Tests: Synthesize reference patches and test suites ('generate solutions', 'generate tests')\n"
                "  6. Quality Validation: Execute G0–G6 quality gates ('validate tasks')\n"
                "  7. Inspection: View tasks and active configuration ('list tasks', 'show config')\n\n"
                f"Active repository context is currently '{repo_id}'. What would you like to do?"
            )
            return ProviderResponse(content=greeting_reply, tool_calls=[])

        # 2. General Help / Capabilities
        if last_msg in ("help", "commands") or "what can you do" in last_msg or "how does this work" in last_msg or "capabilities" in last_msg:
            capabilities_reply = (
                "RepoMind Assistant Commands & Capabilities:\n"
                "  - Repository Intake: 'intake <repo>' or 'checkout <repo>'\n"
                "  - AST & Public API Inspection: 'analyze <repo>' or 'inspect <repo>'\n"
                "  - Feature Opportunity Discovery: 'discover opportunities' or 'find gaps'\n"
                "  - Task Specification Synthesis: 'generate specs for <repo>'\n"
                "  - Reference Solutions & Tests: 'generate solutions', 'generate tests'\n"
                "  - Multi-Gate Task Validation: 'validate tasks' or 'run validation'\n"
                "  - Task Package & Config Inspection: 'list tasks', 'show config'\n"
                "  - Progress Tracking: 'what is our progress?' (audits real artifacts)\n"
                "  - Multi-Stage Pipeline: 'analyze <repo> and generate tasks' (executes one valid stage per step)"
            )
            return ProviderResponse(content=capabilities_reply, tool_calls=[])

        # 3. Multi-Stage Workflow Orchestration
        is_multi_stage = (
            ("generate" in last_msg and "task" in last_msg and ("analysis" in last_msg or "analyze" in last_msg or "inspect" in last_msg))
            or ("complete" in last_msg and ("pipeline" in last_msg or "factory" in last_msg or "workflow" in last_msg))
            or ("run" in last_msg and ("pipeline" in last_msg or "factory" in last_msg or "workflow" in last_msg))
            or ("process" in last_msg and ("repo" in last_msg or "repository" in last_msg) and "task" in last_msg)
        )
        if is_multi_stage:
            from task_factory.config import load_config
            from .progress import evaluate_pipeline_progress

            cfg = self.config or load_config()
            progress = evaluate_pipeline_progress(cfg, repo_id=repo_id, commit_sha=commit_sha)

            # Advance exactly one stage based on actual artifact completion:
            s1, s2, s3, s4, s5, s6, s7 = progress.stages

            if s1.status != "DONE":
                if s1.status == "PENDING":
                    pipeline_intro = (
                        f"Starting multi-stage pipeline for '{repo_id}' at commit {commit_sha[:8] if commit_sha else 'pinned'}.\n"
                        "Prerequisite Check: Stage 1 (Repository Intake) is pending.\n"
                        f"Executing Stage 1: Intake & Git checkout."
                    )
                    return ProviderResponse(
                        content=pipeline_intro,
                        tool_calls=[ToolCall(call_id="call_intake", action_name="intake_repo", arguments=repo_args)],
                    )
                else:
                    return ProviderResponse(
                        content=f"Multi-stage pipeline cannot proceed: Stage 1 (Repository Intake) is invalid: {s1.details}. Please run 'intake {repo_id}' to repair it.",
                        tool_calls=[],
                    )
            elif s2.status != "DONE":
                if s2.status == "UNSUPPORTED":
                    return ProviderResponse(
                        content=f"Multi-stage pipeline stopped: Static AST analysis for repository '{repo_id}' is unsupported.",
                        tool_calls=[],
                    )
                else:
                    pipeline_intro = (
                        f"Stage 1 (Intake) is satisfied. Advancing multi-stage pipeline for '{repo_id}'.\n"
                        "Executing Stage 2: Static AST Code Analysis & Public API inventory."
                    )
                    return ProviderResponse(
                        content=pipeline_intro,
                        tool_calls=[ToolCall(call_id="call_inspect", action_name="inspect_repo", arguments=repo_args)],
                    )
            elif s3.status != "DONE":
                if s3.status == "UNSUPPORTED":
                    return ProviderResponse(
                        content=f"Multi-stage pipeline stopped: Feature discovery for repository '{repo_id}' is unsupported.",
                        tool_calls=[],
                    )
                else:
                    pipeline_intro = (
                        f"Stage 2 (AST Analysis) is satisfied. Advancing multi-stage pipeline for '{repo_id}'.\n"
                        "Executing Stage 3: Feature Opportunity Discovery."
                    )
                    return ProviderResponse(
                        content=pipeline_intro,
                        tool_calls=[ToolCall(call_id="call_discover", action_name="discover_features", arguments=repo_args)],
                    )
            elif s4.status != "DONE":
                pipeline_intro = (
                    f"Stage 3 (Discovery) is satisfied. Advancing multi-stage pipeline for '{repo_id}'.\n"
                    "Executing Stage 4: Task Specification Generation (requires confirmation)."
                )
                return ProviderResponse(
                    content=pipeline_intro,
                    tool_calls=[ToolCall(call_id="call_specs", action_name="generate_specs", arguments=repo_args)],
                )
            elif s5.status != "DONE":
                pipeline_intro = (
                    f"Stage 4 (Specifications) is satisfied. Advancing multi-stage pipeline for '{repo_id}'.\n"
                    "Executing Stage 5: Reference Solution Generation (requires confirmation)."
                )
                return ProviderResponse(
                    content=pipeline_intro,
                    tool_calls=[ToolCall(call_id="call_sol", action_name="generate_solutions", arguments=repo_args)],
                )
            elif s6.status != "DONE":
                pipeline_intro = (
                    f"Stage 5 (Solutions) is satisfied. Advancing multi-stage pipeline for '{repo_id}'.\n"
                    "Executing Stage 6: Feature Test Suite Generation (requires confirmation)."
                )
                return ProviderResponse(
                    content=pipeline_intro,
                    tool_calls=[ToolCall(call_id="call_tests", action_name="generate_tests", arguments=repo_args)],
                )
            elif s7.status != "DONE":
                pipeline_intro = (
                    f"Stage 6 (Tests) is satisfied. Advancing multi-stage pipeline for '{repo_id}'.\n"
                    "Executing Stage 7: Quality Validation Gates (G0–G6)."
                )
                return ProviderResponse(
                    content=pipeline_intro,
                    tool_calls=[ToolCall(call_id="call_validate", action_name="validate_tasks", arguments={})],
                )
            else:
                return ProviderResponse(
                    content=(
                        f"All pipeline stages for '{repo_id}' at commit {commit_sha[:8] if commit_sha else 'pinned'} "
                        "are already completed and verified! Use 'what is our progress?' or 'tasks list' to inspect deliverables."
                    ),
                    tool_calls=[],
                )

        # 4. Single-Stage Intents with Expanded Vocabulary
        # A. Intake
        if "intake" in last_msg or "clone" in last_msg or "fetch" in last_msg or ("checkout" in last_msg and "repo" in last_msg):
            return ProviderResponse(
                content=f"I will intake repository '{repo_id}' at its immutable commit.",
                tool_calls=[ToolCall(call_id="call_intake", action_name="intake_repo", arguments=repo_args)],
            )
        # B. AST / Code Analysis
        elif "inspect" in last_msg or "inventory" in last_msg or "analyze" in last_msg or "analysis" in last_msg or "ast" in last_msg or "public api" in last_msg or "code structure" in last_msg:
            return ProviderResponse(
                content=f"I will inspect repository '{repo_id}' AST and public API inventory.",
                tool_calls=[ToolCall(call_id="call_inspect", action_name="inspect_repo", arguments=repo_args)],
            )
        # C. Feature Discovery
        elif "discover" in last_msg or "opportunit" in last_msg or "gap" in last_msg or "hypothes" in last_msg or "signals" in last_msg:
            return ProviderResponse(
                content=f"I will discover feature opportunities for '{repo_id}' against the clean baseline.",
                tool_calls=[ToolCall(call_id="call_discover", action_name="discover_features", arguments=repo_args)],
            )
        # D. Task Specifications
        elif "spec" in last_msg or "blueprint" in last_msg:
            return ProviderResponse(
                content=f"I will generate task specifications for accepted opportunities in '{repo_id}'.",
                tool_calls=[ToolCall(call_id="call_specs", action_name="generate_specs", arguments=repo_args)],
            )
        # E. Reference Solutions
        elif "solution" in last_msg or "patch" in last_msg or "reference implementation" in last_msg:
            return ProviderResponse(
                content=f"I will generate reference implementation patches for '{repo_id}'.",
                tool_calls=[ToolCall(call_id="call_sol", action_name="generate_solutions", arguments=repo_args)],
            )
        # F. Behavioral Tests
        elif ("test" in last_msg and ("generate" in last_msg or "create" in last_msg or "suite" in last_msg or "oracle" in last_msg or "behavioral" in last_msg)) or "generate-test" in last_msg:
            return ProviderResponse(
                content=f"I will generate independent behavioral test suites for '{repo_id}'.",
                tool_calls=[ToolCall(call_id="call_tests", action_name="generate_tests", arguments=repo_args)],
            )
        # G. Failure Diagnostics & Explanations
        elif ("why" in last_msg and "fail" in last_msg) or "explain failure" in last_msg or "diagnose failure" in last_msg or "diagnostic" in last_msg or "failure" in last_msg:
            return ProviderResponse(
                content="I will diagnose the failure and inspect the validation gate results.",
                tool_calls=[ToolCall(call_id="call_explain", action_name="explain_failure", arguments={})],
            )
        # H. Quality Validation
        elif "validate" in last_msg or "validation" in last_msg or "quality gate" in last_msg or "verify task" in last_msg:
            return ProviderResponse(
                content="I will execute quality validation across benchmark tasks.",
                tool_calls=[ToolCall(call_id="call_validate", action_name="validate_tasks", arguments={})],
            )
        # I. Task Listing
        elif ("list" in last_msg or "show" in last_msg or "view" in last_msg) and "task" in last_msg or "benchmark tasks" in last_msg:
            return ProviderResponse(
                content="I will list the available benchmark tasks.",
                tool_calls=[ToolCall(call_id="call_list_tasks", action_name="list_tasks", arguments={})],
            )
        # J. Configuration
        elif "config" in last_msg or "settings" in last_msg or "workspace root" in last_msg:
            return ProviderResponse(
                content="I will display the current active configuration.",
                tool_calls=[ToolCall(call_id="call_config", action_name="show_config", arguments={})],
            )
        # K. Progress / Current State
        elif "progress" in last_msg or "where are we" in last_msg or "current state" in last_msg or "workflow status" in last_msg:
            return ProviderResponse(
                content="I will audit actual workspace artifacts and evaluate current pipeline progress.",
                tool_calls=[ToolCall(call_id="call_progress", action_name="get_progress", arguments=repo_args)],
            )

        # 5. Fallback for Unrecognized Input
        unrecognized_reply = (
            "I didn't recognize a specific factory command in your request.\n\n"
            "You can ask me to perform any of the following operations:\n"
            f"  - Intake a repository: 'intake {repo_id}'\n"
            f"  - Inspect AST code structure: 'analyze {repo_id}'\n"
            f"  - Discover feature opportunities: 'discover opportunities for {repo_id}'\n"
            f"  - Generate task specifications: 'generate specs for {repo_id}'\n"
            f"  - Generate reference solutions: 'generate solutions for {repo_id}'\n"
            f"  - Generate feature tests: 'generate tests for {repo_id}'\n"
            "  - Validate benchmark tasks: 'validate tasks'\n"
            "  - Check pipeline progress: 'what is our progress?'\n"
            "  - View active configuration: 'show config'\n"
            "  - List benchmark tasks: 'list tasks'"
        )
        return ProviderResponse(content=unrecognized_reply, tool_calls=[])

        # 5. Fallback for Unrecognized Input
        unrecognized_reply = (
            "I didn't recognize a specific factory command in your request.\n\n"
            "You can ask me to perform any of the following operations:\n"
            f"  - Intake a repository: 'intake {repo_id}'\n"
            f"  - Statically analyze code: 'analyze {repo_id}' or 'inspect {repo_id}'\n"
            f"  - Discover feature opportunities: 'discover opportunities for {repo_id}'\n"
            f"  - Generate task blueprints: 'generate specs for {repo_id}'\n"
            f"  - Generate reference patches & tests: 'generate solutions', 'generate tests'\n"
            "  - Validate benchmark tasks: 'validate tasks'\n"
            "  - Check status or configuration: 'progress', 'list tasks', 'show config'\n"
            f"  - Run the full pipeline: 'analyze {repo_id} and generate tasks'"
        )
        return ProviderResponse(content=unrecognized_reply, tool_calls=[])


def convert_tool_definition_to_gemini_declaration(tool_def: ToolDefinition) -> Dict[str, Any]:
    """
    Converts a ToolDefinition to a canonical Gemini-compatible FunctionDeclaration mapping.
    Compatible with both google-genai and google.generativeai function call specifications.
    """
    # Gemini function declarations expect: name, description, parameters schema
    return {
        "name": tool_def.name,
        "description": tool_def.description,
        "parameters": tool_def.parameters_schema,
    }


def parse_gemini_function_calls(response_obj: Any) -> List[ToolCall]:
    """
    Extracts structured ToolCall instances from a Gemini API response.
    Handles response.function_calls, candidate parts, and dict responses cleanly.
    Rejects missing function names, invalid JSON, and non-object arguments.
    Enforces non-empty, strictly unique call IDs across a response turn.
    """
    tool_calls: List[ToolCall] = []
    seen_call_ids: set[str] = set()

    def _clean_call_id(raw_id: Any, action_name: str, index: int) -> str:
        base_id = str(raw_id).strip() if raw_id is not None else ""
        if not base_id:
            base_id = f"call_{action_name or 'action'}_{index}"
        candidate_id = base_id
        suffix = 1
        while candidate_id in seen_call_ids:
            candidate_id = f"{base_id}_{suffix}"
            suffix += 1
        seen_call_ids.add(candidate_id)
        return candidate_id

    # Helper to parse arguments safely
    def _parse_args(args: Any) -> tuple[bool, Dict[str, Any], Optional[str]]:
        if args is None:
            return True, {}, None
        if isinstance(args, str):
            clean_str = args.strip()
            if not clean_str:
                return True, {}, None
            try:
                parsed = json.loads(clean_str)
            except Exception as e:
                return False, {}, f"Invalid JSON in function arguments: {e}"
            if not isinstance(parsed, dict):
                return False, {}, f"Function arguments must be a JSON object, got {type(parsed).__name__}"
            return True, parsed, None
        if isinstance(args, dict):
            return True, dict(args), None
        return False, {}, f"Function arguments must be a dictionary or JSON object, got {type(args).__name__}"

    # 1. Direct function_calls attribute (e.g. google.genai response.function_calls)
    calls = getattr(response_obj, "function_calls", None)
    if calls:
        for idx, call in enumerate(calls):
            name = getattr(call, "name", None) or (call.get("name") if isinstance(call, dict) else "")
            name = str(name).strip() if name else ""
            raw_id = getattr(call, "id", None) or getattr(call, "call_id", None) or (call.get("id") if isinstance(call, dict) else None)
            call_id = _clean_call_id(raw_id, name, idx)
            raw_args = getattr(call, "args", None) if not isinstance(call, dict) else call.get("args")

            valid, parsed_args, err = _parse_args(raw_args)
            if not valid:
                parsed_args = {"__parse_error__": err}
            elif not name:
                parsed_args = {"__parse_error__": "Function name is missing or empty."}

            tool_calls.append(ToolCall(call_id=call_id, action_name=name, arguments=parsed_args))
        return tool_calls

    # 2. Inspect candidates and parts (candidate parts or raw dict response)
    candidates = getattr(response_obj, "candidates", None) or (
        response_obj.get("candidates") if isinstance(response_obj, dict) else []
    ) or []
    part_counter = 0
    for cand in candidates:
        content = getattr(cand, "content", None) or (cand.get("content") if isinstance(cand, dict) else None)
        parts = getattr(content, "parts", None) or (content.get("parts") if isinstance(content, dict) else []) or []
        for part in parts:
            fn_call = getattr(part, "function_call", None) or (part.get("function_call") if isinstance(part, dict) else None)
            if fn_call:
                name = getattr(fn_call, "name", None) or (fn_call.get("name") if isinstance(fn_call, dict) else "")
                name = str(name).strip() if name else ""
                raw_id = getattr(fn_call, "id", None) or (fn_call.get("id") if isinstance(fn_call, dict) else None)
                call_id = _clean_call_id(raw_id, name, part_counter)
                part_counter += 1
                raw_args = getattr(fn_call, "args", None) if not isinstance(fn_call, dict) else fn_call.get("args")

                valid, parsed_args, err = _parse_args(raw_args)
                if not valid:
                    parsed_args = {"__parse_error__": err}
                elif not name:
                    parsed_args = {"__parse_error__": "Function name is missing or empty."}

                tool_calls.append(ToolCall(call_id=call_id, action_name=name, arguments=parsed_args))

    return tool_calls


def extract_gemini_system_instruction(messages: List[ChatMessage]) -> Optional[str]:
    """
    Extracts system instructions from message history.
    Preserves instructions separately from conversation content for canonical SDK configuration.
    """
    parts = [m.content for m in messages if m.role == "system" and m.content and m.content.strip()]
    return "\n\n".join(parts) if parts else None


def convert_chat_messages_to_gemini_contents(messages: List[ChatMessage]) -> List[Dict[str, Any]]:
    """
    Converts internal ChatMessage list to canonical Gemini Content dicts.
    Preserves:
    - user text (role="user")
    - assistant text and function_call parts (role="model")
    - tool / function_response parts (role="user")
    System instructions are omitted from contents (handled via types.GenerateContentConfig).
    Adjacent user/tool turns are merged into a single user Content object to strictly enforce
    Gemini's alternating role constraint (user -> model -> user -> model) when multiple tool calls execute.
    """
    raw_contents: List[Dict[str, Any]] = []

    for msg in messages:
        if msg.role == "system":
            # System instructions are passed separately in SDK configuration
            continue
        elif msg.role == "user":
            raw_contents.append({
                "role": "user",
                "parts": [{"text": msg.content}],
            })
        elif msg.role == "assistant":
            parts: List[Dict[str, Any]] = []
            if msg.content:
                parts.append({"text": msg.content})
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    fn_part: Dict[str, Any] = {
                        "name": tc.action_name,
                        "args": tc.arguments,
                    }
                    if tc.call_id:
                        fn_part["id"] = tc.call_id
                    parts.append({"function_call": fn_part})
            if parts:
                raw_contents.append({
                    "role": "model",
                    "parts": parts,
                })
        elif msg.role == "tool":
            response_payload: Dict[str, Any] = {}
            if msg.content:
                try:
                    parsed = json.loads(msg.content)
                    if isinstance(parsed, dict):
                        response_payload = parsed
                    else:
                        response_payload = {"result": parsed}
                except Exception:
                    response_payload = {"output": msg.content}

            action_name = msg.action_name or response_payload.get("action_name", "tool_result")
            fn_resp_part: Dict[str, Any] = {
                "name": action_name,
                "response": response_payload,
            }
            if msg.tool_call_id:
                fn_resp_part["id"] = msg.tool_call_id

            raw_contents.append({
                "role": "user",
                "parts": [{"function_response": fn_resp_part}],
            })

    # Merge adjacent same-role messages (crucial for multi-tool calls in a single turn)
    merged_contents: List[Dict[str, Any]] = []
    for item in raw_contents:
        if merged_contents and merged_contents[-1]["role"] == item["role"]:
            merged_contents[-1]["parts"].extend(item["parts"])
        else:
            merged_contents.append(item)

    return merged_contents


class GeminiProvider(BaseLanguageModelProvider):
    """
    Google Gemini model provider with structured tool / function calling support.
    Interacts strictly via the canonical Google GenAI SDK (google.genai).
    """

    def __init__(self, api_key: Optional[str] = None, model_name: str = "gemini-2.5-flash"):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise ProviderError(
                "Gemini API key is required. Set the GEMINI_API_KEY environment variable."
            )
        self.model_name = model_name

    def __repr__(self) -> str:
        return f"GeminiProvider(model='{self.model_name}', api_key='***REDACTED***')"

    def __str__(self) -> str:
        return self.__repr__()

    def generate_chat_response(
        self,
        messages: List[ChatMessage],
        available_tools: List[ToolDefinition],
        temperature: float = 0.0,
    ) -> ProviderResponse:
        # Build tool declarations
        declarations = [convert_tool_definition_to_gemini_declaration(t) for t in available_tools]

        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise ProviderError(
                "The canonical Google GenAI SDK ('google-genai') is not installed. "
                "Install it with: pip install google-genai"
            ) from exc

        try:
            client = genai.Client(api_key=self.api_key)

            # Extract system instruction for config
            system_instruction = extract_gemini_system_instruction(messages)

            config_kwargs: Dict[str, Any] = {
                "temperature": temperature,
            }
            if system_instruction:
                config_kwargs["system_instruction"] = system_instruction
            if declarations:
                config_kwargs["tools"] = [types.Tool(function_declarations=declarations)]
                config_kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)

            config = types.GenerateContentConfig(**config_kwargs)

            # Convert messages to structured contents
            contents = convert_chat_messages_to_gemini_contents(messages)
            resp = client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=config,
            )

            tool_calls = parse_gemini_function_calls(resp)
            text_content = resp.text if hasattr(resp, "text") and resp.text else ""
            return ProviderResponse(content=text_content, tool_calls=tool_calls)

        except ProviderError:
            raise
        except Exception as exc:
            err_msg = str(exc)
            if self.api_key:
                err_msg = err_msg.replace(self.api_key, "***REDACTED***")
            raise ProviderError(f"Gemini API call failed: {err_msg}") from None


def get_provider(
    provider_name: str = "mock",
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    mock_responses: Optional[List[ProviderResponse]] = None,
) -> BaseLanguageModelProvider:
    """Factory helper to obtain a configured model provider instance."""
    p_name = provider_name.lower().strip()
    if p_name == "mock":
        return MockProvider(scripted_responses=mock_responses)
    elif p_name in ("gemini", "google"):
        return GeminiProvider(api_key=api_key, model_name=model_name or "gemini-2.5-flash")
    else:
        raise ProviderError(f"Unknown or unsupported model provider: {provider_name}")
