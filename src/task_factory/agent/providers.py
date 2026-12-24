"""
Model provider abstraction and implementations for Conversational Terminal Agent.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
import weakref
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Sequence

if TYPE_CHECKING:
    from task_factory.config import TaskFactoryConfig


class ProviderError(Exception):
    """Raised when model provider encounters an authentication, network, or schema error."""


@dataclass
class ToolCall:
    """Represents a structured action/tool call emitted by the model."""
    call_id: str
    action_name: str
    arguments: Dict[str, Any]
    thought_signature: Optional[bytes | str] = None

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "call_id": self.call_id,
            "action_name": self.action_name,
            "arguments": self.arguments,
        }
        if self.thought_signature is not None:
            if isinstance(self.thought_signature, (bytes, bytearray)):
                data["thought_signature"] = base64.b64encode(bytes(self.thought_signature)).decode("ascii")
            else:
                data["thought_signature"] = self.thought_signature
        return data


@dataclass
class ChatMessage:
    """Represents a message in the conversation history."""
    role: str  # "system", "user", "assistant", "tool"
    content: str
    tool_calls: Optional[List[ToolCall]] = None
    tool_call_id: Optional[str] = None
    action_name: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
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
    content: Optional[str] = None
    tool_calls: List[ToolCall] = field(default_factory=list)
    finish_reason: str = "stop"
    usage: Optional[Dict[str, int]] = None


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
        available_tools: Optional[List[ToolDefinition]] = None,
        temperature: float = 0.0,
        system_prompt: Optional[str] = None,
    ) -> ProviderResponse:
        """Generates conversational response and/or tool calls."""
        pass

    def close(self) -> None:
        """Releases any underlying client or transport resources."""
        return None


APPROVED_REPOS = {"click", "jsoncpp", "zod"}

_REPO_DETERMINERS = {
    "this", "our", "the", "current", "active", "my", "your", "that", "which",
    "what", "whose", "a", "an", "each", "every", "any", "some", "no", "such",
}

_NON_REPO_TOKENS = {
    "to", "in", "on", "at", "of", "for", "with", "from", "by", "as", "into",
    "is", "are", "was", "were", "be", "been", "being", "has", "have", "had",
    "does", "do", "did", "can", "could", "will", "would", "should", "may",
    "might", "must", "need", "needs", "support", "supports", "contain",
    "contains", "look", "looks", "work", "works", "that", "which", "who",
    "and", "or", "but", "not", "if", "when", "where", "why", "how",
    "named", "called", "name", "id", "path", "root", "url", "branch",
    "branches", "commit", "commits", "status", "structure", "architecture",
    "ast", "code", "files", "layout", "details", "summary", "metadata",
    "content", "contents", "all", "issues", "improvements", "tests",
    "dependencies", "overview", "improvement", "feature", "features",
}


def extract_explicit_repo_reference(
    text: str,
    workspace_repo_name: Optional[str] = None,
) -> Optional[str]:
    """
    Contextually extracts an explicitly named repository identifier from user text.
    Avoids misclassifying predicate verbs/nouns after deictic phrases like
    'this repository needs' or 'what does our repository need?' as repo names,
    while matching explicit naming phrases such as 'repository named click' or
    'inspect repository foo'.
    """
    if not text:
        return None
    import re

    low = text.lower()
    ws_low = workspace_repo_name.lower() if workspace_repo_name else None

    # 1. Explicit naming construction: "repository named X" / "repo called X"
    named_m = re.search(
        r"\b(?:external\s+)?(?:repository|repo)\s+(?:named|called)\s+['\"]?([a-zA-Z0-9][a-zA-Z0-9_.-]*)['\"]?\b",
        low,
    )
    if named_m:
        cand = named_m.group(1)
        if cand not in _NON_REPO_TOKENS and (not ws_low or cand != ws_low):
            return cand

    # 2. Explicit quoted/colon syntax or non-deictic 'repo <ident>'
    pattern = re.compile(
        r"(?:(\b[a-zA-Z]+)\s+)?\b(?:external\s+)?(?:repository|repo)\b\s*(:)?\s*(['\"]?)([a-zA-Z0-9][a-zA-Z0-9_.-]*)\3\b"
    )
    for m in pattern.finditer(low):
        prev_word = (m.group(1) or "").strip()
        has_colon = bool(m.group(2))
        has_quotes = bool(m.group(3))
        cand = m.group(4)

        if cand in ("named", "called"):
            continue
        if prev_word in _REPO_DETERMINERS and not has_colon and not has_quotes:
            continue
        if not has_colon and not has_quotes and cand in _NON_REPO_TOKENS:
            continue
        if ws_low and cand == ws_low:
            continue
        return cand

    return None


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
        if msg.role == "system":
            continue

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

        # 2. Check text content (freeform repo extraction only from user turns)
        text = msg.content or ""
        if msg.role == "user":
            tokens = re.findall(r"\b[a-zA-Z0-9_-]+\b", text.lower())
            for r in APPROVED_REPOS:
                if not msg_repo and r in tokens:
                    msg_repo = r

            if not msg_repo:
                msg_repo = extract_explicit_repo_reference(text)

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


KNOWN_BENCHMARK_TASKS: Dict[str, List[str]] = {
    "click_mutually_exclusive_options": [
        "mutually exclusive", "mutually_exclusive", "mutual exclusion", "exclusive options", "exclusive option"
    ],
    "click_option_dependent": [
        "option dependent", "option_dependent", "dependent options", "option dependency", "requires option", "dependent option"
    ],
    "click_deprecation_metadata": [
        "deprecation metadata", "deprecation_metadata", "deprecation", "deprecated option", "deprecated metadata"
    ],
    "click_group_fuzzy_suggestion": [
        "fuzzy suggestion", "group_fuzzy_suggestion", "fuzzy matching", "did you mean", "fuzzy suggestions", "fuzzy"
    ],
    "click_duration_type": [
        "duration type", "duration_type", "duration param", "duration type parameter", "duration parameter", "duration"
    ],
}


def resolve_task_identifier(text: str) -> Optional[str]:
    """
    Resolves a canonical benchmark task identifier from freeform text or aliases.
    Matches exact task IDs or known alias keywords.
    """
    if not text:
        return None
    clean = text.lower()
    for task_id, aliases in KNOWN_BENCHMARK_TASKS.items():
        if task_id in clean:
            return task_id
        for alias in aliases:
            if alias in clean:
                return task_id
    return None


def extract_task_context_from_messages(
    messages: List[ChatMessage],
) -> Optional[str]:
    """
    Extracts the active benchmark task identifier by inspecting recent message history backward.
    Checks tool arguments and textual content.
    """
    for msg in reversed(messages):
        # 1. Check tool calls in assistant messages
        if msg.tool_calls:
            for tc in msg.tool_calls:
                if isinstance(tc.arguments, dict):
                    t = tc.arguments.get("task_filter") or tc.arguments.get("task_name")
                    if t:
                        resolved = resolve_task_identifier(str(t))
                        if resolved:
                            return resolved
        # 2. Check text content
        if msg.content:
            resolved = resolve_task_identifier(msg.content)
            if resolved:
                return resolved
    return None


class MockProvider(BaseLanguageModelProvider):
    """
    Deterministic mock provider for automated testing and CI execution only.
    Can be configured with scripted responses or intent-matching rules.
    Never used in production chat unless explicitly requested via --mock-agent.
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
        self.session_state: Dict[str, Any] = {}
        self.retriever: Optional[Any] = None
        self.call_history: List[List[ChatMessage]] = []

    def generate_chat_response(
        self,
        messages: List[ChatMessage],
        available_tools: Optional[List[ToolDefinition]] = None,
        temperature: float = 0.0,
        system_prompt: Optional[str] = None,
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

            if action_name in ("get_progress", "quality_check", "scan_project", "explain_project", "generate_local_tests", "gap_and_feature_analysis", "simulate_audience", "team_audit", "plan_improvement", "apply_improvement"):
                return ProviderResponse(content=summary_text, tool_calls=[])

            if action_name == "review_workspace":
                rev_data = res_data.get("data", {})
                if "focused_module" in rev_data:
                    mod = rev_data["focused_module"]
                    tests = rev_data.get("focused_module_tests", [])
                    f_list = rev_data.get("focused_findings", [])
                    lines = [
                        f"Read-Only Module Review for '{mod.get('rel_path')}':",
                        f"  - Size & Symbols: {mod.get('lines')} lines, classes={mod.get('classes', [])}, functions={mod.get('functions', [])}",
                        f"  - Related Tests: {', '.join(tests) or 'No direct filename-matched test file detected'}",
                    ]
                    if f_list:
                        lines.append("  - Findings:")
                        for f in f_list[:5]:
                            lines.append(f"    * [{f['priority']} | {f['verification_status']}] {f['finding']} -> {f['recommended_action']}")
                    else:
                        lines.append("  - Findings: No module-specific defects flagged; see repository review for workspace-wide checks.")
                    return ProviderResponse(content="\n".join(lines), tool_calls=[])

                findings = rev_data.get("findings", [])
                lines = [
                    f"Read-Only Repository Improvement Review for '{rev_data.get('repository', 'workspace')}' "
                    f"(Branch: {rev_data.get('branch') or 'N/A'}, Modules: {rev_data.get('modules_analyzed', 0)}, Tests: {rev_data.get('test_files_found', 0)}):"
                ]
                for f in findings[:7]:
                    lines.append(
                        f"  * [{f['priority']} | {f['verification_status']}] {f['finding']} ({f['location']})\n"
                        f"    Evidence: {f['evidence']}\n"
                        f"    Action: {f['recommended_action']}"
                    )
                return ProviderResponse(content="\n".join(lines), tool_calls=[])

            if action_name == "inspect_workspace" or (action_name == "inspect_repo" and "Active workspace repository" in summary_text):
                ws_data = res_data.get("data", {})
                if "module_detail" in ws_data:
                    mod = ws_data["module_detail"]
                    tests = ws_data.get("module_related_tests", [])
                    reply = (
                        f"Module Analysis for '{mod.get('rel_path')}' ({mod.get('module_name')}):\n"
                        f"  - Lines: {mod.get('lines')}\n"
                        f"  - Classes: {', '.join(mod.get('classes', [])) or 'None'}\n"
                        f"  - Functions: {', '.join(mod.get('functions', [])) or 'None'}\n"
                        f"  - Summary: {mod.get('docstring_preview') or 'No module docstring present'}\n"
                        f"  - Related Tests: {', '.join(tests) or 'No exact filename match detected'}"
                    )
                    return ProviderResponse(content=reply, tool_calls=[])

                pkgs = list(ws_data.get("packages", {}).keys())
                repo_title = ws_data.get("repository_name", "coding-task-factory")
                layout = ws_data.get("layout_type", "src_layout")
                tests = ws_data.get("test_categories", [])
                meta = ws_data.get("metadata", {})
                deps = meta.get("dependencies", [])
                eps = meta.get("entry_points", {})
                summary_reply = (
                    f"Repository Architecture Summary for '{repo_title}':\n"
                    f"  - Repository Root: {ws_data.get('workspace_root', '')}\n"
                    f"  - Project Layout: {layout}\n"
                    f"  - Core Packages: {', '.join(pkgs) or 'task_factory'}\n"
                    f"  - Entry Points: {', '.join(f'{k}={v}' for k, v in eps.items()) or 'None'}\n"
                    f"  - Dependencies: {', '.join(deps) or 'None'}\n"
                    f"  - Key Directories: {', '.join(ws_data.get('key_directories', [])) or 'None'}\n"
                    f"  - Test Suites: {', '.join(tests) or 'unit, ci'} ({ws_data.get('test_files_count', 0)} files)\n"
                    f"  - Packaged Tasks: {len(ws_data.get('packaged_tasks', []))} tasks\n"
                    f"  - Architecture: Modular task factory featuring CLI, config, git operations, "
                    f"AST analyzers, discovery engine, specification synthesis, reference solutions, "
                    f"feature tests, G0–G6 quality validation, and Gemini-powered conversational agent.\n"
                    f"  - Operation: Strictly read-only inspection; verified against actual workspace files."
                )
                return ProviderResponse(content=summary_reply, tool_calls=[])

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
                next_stage_hint = "\n\nStage 4 (Specification) complete! Next recommended stage: Reference Solutions & Behavioral Tests ('generate solutions', 'generate tests')."
            elif action_name == "generate_solutions":
                next_stage_hint = f"\n\nStage 5 (Reference Solutions) complete! Next recommended stage: Behavioral Test Suite Generation ('generate tests for {repo_id}')."
            elif action_name == "generate_tests":
                next_stage_hint = "\n\nStage 6 (Feature Tests) complete! Next recommended stage: Multi-Gate Quality Validation ('validate tasks')."
            elif action_name == "validate_tasks":
                next_stage_hint = "\n\nStage 7 (Quality Validation) complete across benchmark tasks."

            return ProviderResponse(content=f"{summary_text}{next_stage_hint}", tool_calls=[])

        # Analyze latest user message
        last_msg = messages[-1].content.strip().lower() if messages else ""
        repo_id, commit_sha = extract_context_from_messages(messages, default_repo=self.default_repo)
        active_task = extract_task_context_from_messages(messages)
        mentioned_task = resolve_task_identifier(last_msg)
        target_task = mentioned_task or active_task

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

        # 2. General Overview / What does Workee (RepoMind) do
        is_general_overview = (
            "what does workee do" in last_msg
            or "what is workee" in last_msg
            or "tell me about workee" in last_msg
            or "about workee" in last_msg
            or "what does repomind do" in last_msg
            or "what is repomind" in last_msg
            or "tell me about repomind" in last_msg
            or "about repomind" in last_msg
            or "what is this" in last_msg
            or "who are you" in last_msg
        )
        if is_general_overview:
            overview_reply = (
                "RepoMind is an automated, local-first coding-task factory and repository intelligence system "
                "designed for the Innodata AI Hackathon Track 1.\n\n"
                "Core Capabilities:\n"
                "  1. Repository Intake: Clones and pins approved target repositories to immutable baseline commit SHAs.\n"
                "  2. AST & Public API Analysis: Statically inspects target codebases, indexing public classes, functions, and parameters.\n"
                "  3. Opportunity Discovery: Identifies extension points, missing abstractions, and feature opportunities without human intervention.\n"
                "  4. Specification Synthesis: Generates structured task specifications conforming to benchmark standards.\n"
                "  5. Reference Solutions & Tests: Produces clean reference patches and rigorous test suites (regression and Oracle tests).\n"
                "  6. Multi-Gate Validation (G0–G6): Evaluates task packages across G0 (Baseline Integrity), "
                "G1 (NOP / No-Solution Validation), G2 (Oracle Validation), optional G3 (Mutation Testing) & "
                "G4 (Blind Solver Validation), G5 (Feature Novelty), and G6 (Task Distinctness), alongside Harbor packaging lint & provenance.\n"
                "  7. Inspection & Progress: Explores benchmark task packages, active configuration, and pipeline status.\n\n"
                f"Active repository context: '{repo_id}'. Ask 'How do I analyze a repository?' or type 'help' to learn more."
            )
            return ProviderResponse(content=overview_reply, tool_calls=[])

        raw_user_msg = ""
        for msg in reversed(messages):
            if msg.role == "user" and msg.content:
                raw_user_msg = msg.content.strip()
                break

        gh_match = re.search(r"https://github\.com/[^\s<>\"')]+", raw_user_msg, flags=re.IGNORECASE)
        # Deterministic offline routes to the same real registered agents.
        if last_msg.startswith(("team audit", "run team", "team review", "plan improvements", "improvement plan")):
            target = gh_match.group(0).rstrip(".,;:!?") if gh_match else (self.session_state.get("active_target_label") or ".")
            action = "plan_improvement" if last_msg.startswith(("plan improvements", "improvement plan")) else "team_audit"
            return ProviderResponse(content=None, tool_calls=[ToolCall(call_id="offline_cto_plan",action_name=action,arguments={"target":target})])
        match_plan = re.fullmatch(r"apply improvement ([a-f0-9]{64})(?: (with tests))?", last_msg)
        if match_plan:
            return ProviderResponse(content=None, tool_calls=[ToolCall(call_id="offline_cto_apply",action_name="apply_improvement",arguments={"plan_id":match_plan.group(1),"run_tests":bool(match_plan.group(2))})])
        if gh_match:
            gh_url = gh_match.group(0).rstrip(".,;:!?")
            return ProviderResponse(
                content=None,
                tool_calls=[ToolCall(call_id="mock_quality_gh", action_name="quality_check", arguments={"target": gh_url})],
            )

        if last_msg in ("scan", "scan .", "scan project", "scan this project"):
            return ProviderResponse(
                content=None,
                tool_calls=[ToolCall(call_id="mock_scan", action_name="scan_project", arguments={"target": "."})],
            )

        if last_msg in ("explain", "explain .", "explain project", "explain this project"):
            return ProviderResponse(
                content=None,
                tool_calls=[ToolCall(call_id="mock_explain", action_name="explain_project", arguments={"target": "."})],
            )

        if last_msg in ("quality", "quality .", "check code quality", "check quality"):
            return ProviderResponse(
                content=None,
                tool_calls=[ToolCall(call_id="mock_quality", action_name="quality_check", arguments={"target": "."})],
            )

        if last_msg in ("test-gen", "generate tests for this project", "generate local tests"):
            return ProviderResponse(
                content=None,
                tool_calls=[ToolCall(call_id="mock_testgen", action_name="generate_local_tests", arguments={"target": ".", "run_tests": False})],
            )

        if last_msg in ("gaps", "gaps .", "gap analysis", "technical gaps", "recommend features"):
            return ProviderResponse(
                content=None,
                tool_calls=[ToolCall(call_id="mock_gaps", action_name="gap_and_feature_analysis", arguments={"target": "."})],
            )

        if last_msg in ("audience", "audience .", "simulate audience", "simulate users"):
            return ProviderResponse(
                content=None,
                tool_calls=[ToolCall(call_id="mock_audience", action_name="simulate_audience", arguments={"target": "."})],
            )

        # Follow-up CTO Q&A on cached active_target_context (e.g. from dropped GitHub URL or `workee cto`)
        sess = getattr(self, "session_state", None) or {}
        target_label = sess.get("active_target_label")
        target_ctx = sess.get("active_target_context") or {}
        if target_label and target_ctx:
            if any(k in last_msg for k in ("fix first", "biggest weakness", "biggest bug", "priority", "top issue", "what should i fix")):
                q_data = target_ctx.get("quality_check", {})
                findings = q_data.get("findings") or []
                g_data = target_ctx.get("gap_and_feature_analysis", {})
                gaps = g_data.get("technical_gaps") or []
                lines = [f"CTO Priority Guidance for '{target_label}':"]
                if findings:
                    lines.append("  Top Code Quality Findings:")
                    for f in findings[:4]:
                        lines.append(f"    * [{f.get('severity')}] {f.get('file_path')}:{f.get('line_start')} — {f.get('title')} (Fix: {f.get('recommended_action')})")
                if gaps:
                    lines.append("  Top Technical Gaps:")
                    for g in gaps[:3]:
                        lines.append(f"    * [{g.get('severity')}] {g.get('title')} -> {g.get('recommended_action')}")
                if not findings and not gaps:
                    lines.append("  No critical findings or gaps were flagged in the cached scan.")
                return ProviderResponse(content="\n".join(lines), tool_calls=[])

            if any(k in last_msg for k in ("explain", "architecture", "purpose", "what does it do")):
                if "explain_project" in target_ctx:
                    ex = target_ctx["explain_project"]
                    purpose = (ex.get("purpose") or {}).get("statement", "Unknown")
                    arch = (ex.get("architecture_overview") or {}).get("statement", "Unknown")
                    techs = ex.get("primary_technologies") or []
                    return ProviderResponse(
                        content=(
                            f"CTO Architecture Summary for '{target_label}':\n"
                            f"  - Purpose: {purpose}\n"
                            f"  - Architecture: {arch}\n"
                            f"  - Stack: {', '.join(techs[:5])}"
                        ),
                        tool_calls=[],
                    )
                if "quality_check" in target_ctx:
                    q_data = target_ctx["quality_check"]
                    counts = q_data.get("summary_counts", {})
                    findings = q_data.get("findings") or []
                    files = sorted({f.get("file_path") for f in findings if f.get("file_path")})
                    return ProviderResponse(
                        content=(
                            f"CTO Architecture & Audit Summary for '{target_label}':\n"
                            f"  - Source: {q_data.get('source_type', 'unknown')} | "
                            f"Findings: CRITICAL={counts.get('CRITICAL', 0)}, HIGH={counts.get('HIGH', 0)}, "
                            f"MEDIUM={counts.get('MEDIUM', 0)}, LOW={counts.get('LOW', 0)}\n"
                            f"  - Highlighted files: {', '.join(files[:5]) or 'None flagged'}"
                        ),
                        tool_calls=[],
                    )

            if any(k in last_msg for k in ("gap", "feature", "recommend", "add next")):
                if "gap_and_feature_analysis" in target_ctx:
                    g_data = target_ctx["gap_and_feature_analysis"]
                    lines = [f"CTO Gaps & Feature Roadmap for '{target_label}':"]
                    for g in (g_data.get("technical_gaps") or [])[:4]:
                        lines.append(f"  - Gap [{g.get('severity')}]: {g.get('title')}")
                    for feat in (g_data.get("feature_recommendations") or [])[:4]:
                        lines.append(f"  - Feature [Score {feat.get('priority_score')}]: {feat.get('title')} — {feat.get('rationale')}")
                    return ProviderResponse(content="\n".join(lines), tool_calls=[])
                if "quality_check" in target_ctx:
                    q_data = target_ctx["quality_check"]
                    lines = [f"CTO Gaps & Next Steps for '{target_label}' (from cached audit):"]
                    for f in (q_data.get("findings") or [])[:4]:
                        lines.append(f"  - [{f.get('severity')}] {f.get('title')} ({f.get('file_path')})")
                    return ProviderResponse(content="\n".join(lines), tool_calls=[])

            if any(k in last_msg for k in ("audience", "simulate user", "ux")) and "simulate_audience" not in target_ctx:
                return ProviderResponse(
                    content=None,
                    tool_calls=[ToolCall(call_id="mock_audience_active", action_name="simulate_audience", arguments={"target": target_label})],
                )

        # 3. Help / Available Commands
        is_help_or_commands = (
            last_msg in ("help", "commands")
            or "what can you do" in last_msg
            or "what commands" in last_msg
            or "available commands" in last_msg
            or "commands are available" in last_msg
            or "cli commands" in last_msg
            or "list commands" in last_msg
            or "help me" in last_msg
            or "capabilities" in last_msg
        )
        if is_help_or_commands:
            capabilities_reply = (
                "RepoMind Assistant Commands & Capabilities:\n"
                "  - Repository Intake: 'intake <repo>' or 'checkout <repo>'\n"
                "  - AST & Public API Inspection: 'analyze <repo>' or 'inspect <repo>'\n"
                "  - Feature Opportunity Discovery: 'discover opportunities' or 'find gaps'\n"
                "  - Task Specification Synthesis: 'generate specs for <repo>' or 'generate task from opportunity'\n"
                "  - Reference Solutions & Tests: 'generate solutions', 'generate tests'\n"
                "  - Multi-Gate Task Validation: 'validate tasks' or 'validate this task'\n"
                "  - Task Package & Config Inspection: 'list tasks', 'explain <task_name>', 'show config'\n"
                "  - Progress Tracking: 'what is our progress?' (audits real artifacts)\n"
                "  - Multi-Stage Pipeline: 'analyze <repo> and generate tasks' (executes one valid stage per step)"
            )
            return ProviderResponse(content=capabilities_reply, tool_calls=[])

        # 4. Explanatory / "How-to" queries (intercepted before action triggers)
        # 4a. Analysis explanation
        if (
            ("how" in last_msg and ("analyze" in last_msg or "analysis" in last_msg or "inspect" in last_msg))
            or ("explain" in last_msg and ("analysis" in last_msg or "ast" in last_msg or "inspection" in last_msg))
        ):
            analysis_explanation = (
                "Repository Analysis in RepoMind:\n"
                "  RepoMind uses static Abstract Syntax Tree (AST) inspection to analyze target repositories without executing untrusted code.\n"
                "  For the target codebase (e.g., Click), the analyzer:\n"
                "    1. Parses Python source files into ASTs to map class hierarchies (e.g., BaseCommand, Command, Group, Parameter, Option, Argument).\n"
                "    2. Extracts public API symbols, function signatures, decorators, and type definitions.\n"
                "    3. Catalogs existing parameters, error classes, and extension points to establish the clean baseline.\n\n"
                f"To run AST analysis on the active repository, say 'analyze {repo_id}' or 'inspect {repo_id}'."
            )
            return ProviderResponse(content=analysis_explanation, tool_calls=[])

        # 4b. Discovery explanation
        if (
            ("how" in last_msg and ("opportunit" in last_msg or "discover" in last_msg or "gap" in last_msg))
            or ("explain" in last_msg and ("opportunit" in last_msg or "discovery" in last_msg))
        ):
            discovery_explanation = (
                "Feature Opportunity Discovery in RepoMind:\n"
                "  RepoMind discovers high-value feature opportunities by analyzing the baseline API surface against known CLI and software engineering design patterns:\n"
                "    1. Extension Point Analysis: Inspects existing classes (e.g., Option, ParamType, Group) for extensibility hooks.\n"
                "    2. Pattern Matching: Evaluates candidate features such as mutual exclusion, parameter dependencies, deprecation metadata, fuzzy suggestions, and custom types.\n"
                "    3. Opportunity Ranking: Scores opportunities based on baseline regression safety, API consistency, and benchmark task suitability.\n\n"
                f"To discover feature opportunities on the active repository, say 'discover opportunities for {repo_id}'."
            )
            return ProviderResponse(content=discovery_explanation, tool_calls=[])

        # 4c. Quality gates explanation
        if (
            ("how" in last_msg and ("gate" in last_msg or "validation" in last_msg or "validate" in last_msg))
            or ("explain" in last_msg and ("gate" in last_msg or "validation" in last_msg))
            or "what are the quality gates" in last_msg
        ):
            gates_explanation = (
                "RepoMind Multi-Gate Quality Validation (G0–G6):\n"
                "  - G0 (Baseline Integrity): Validates baseline repository state, immutable commit SHA, and regression test health.\n"
                "  - G1 (NOP / No-Solution Validation): Confirms feature-under-test genuinely fails behaviorally on unpatched baseline.\n"
                "  - G2 (Oracle Validation): Validates clean reference patch application, 100% feature test pass, and zero regressions.\n"
                "  - G3 (Mutation Testing): Optional mutation testing gate (remains NOT_RUN when disabled; executes DiffScopedMutationEngine checks when enabled via --enable-mutation-testing).\n"
                "  - G4 (Blind Solver Validation): Optional blind solver validation gate (marks NOT_RUN or BLOCKED if solver not configured).\n"
                "  - G5 (Feature Novelty): Verifies feature novelty and absence from baseline target codebase.\n"
                "  - G6 (Task Distinctness): Verifies behavioral distinctness and absence of duplicate/cosmetic tasks.\n"
                "  (Note: Harbor packaging lint and intake provenance verification run alongside G0–G6.)\n\n"
                "To run validation across benchmark tasks, say 'validate tasks' or 'validate this task'."
            )
            return ProviderResponse(content=gates_explanation, tool_calls=[])

        # 4d. Structured Intent Analysis for Workspace Review, Module Follow-ups, Git/Metadata & Programming Q&A
        from task_factory.agent.intent import IntentAnalyzer
        from task_factory.agent.knowledge import get_knowledge_base
        from task_factory.agent.knowledge_models import KnowledgeLayer
        from task_factory.agent.repo_intelligence import get_or_build_repository_index
        from task_factory.agent.retrieval import ContextRetriever
        from task_factory.agent.workspace import WorkspaceContext

        ws_root = self.config.workspace_root if self.config else None
        repo_idx = get_or_build_repository_index(workspace_root=ws_root)
        ws_ctx = WorkspaceContext.from_index(repo_idx)
        analyzer = IntentAnalyzer()
        raw_user_text = messages[-1].content.strip() if messages else ""
        intent = analyzer.analyze(
            query=raw_user_text,
            workspace=ws_ctx,
            repo_index=repo_idx,
            session_state=self.session_state,
        )

        if intent.objective == "clarification_needed" and intent.clarification_question:
            return ProviderResponse(content=intent.clarification_question, tool_calls=[])

        if intent.objective == "conversational_followup" and intent.subject == "previous_response":
            prev_replies = [
                m.content.strip()
                for m in reversed(messages[:-1])
                if m.role == "assistant" and m.content and m.content.strip() and not m.tool_calls
            ]
            if prev_replies:
                return ProviderResponse(
                    content=f"In my previous response, I recommended/reported:\n\n{prev_replies[0]}",
                    tool_calls=[],
                )
            return ProviderResponse(
                content=(
                    "There is no previous assistant response in this session yet [UNKNOWN], "
                    "so I have no prior recommendations to summarize."
                ),
                tool_calls=[],
            )

        if intent.objective in ("module_qa", "module_tests_qa") and intent.referenced_module:
            return ProviderResponse(
                content=f"I will inspect module '{intent.referenced_module}' and its related tests.",
                tool_calls=[
                    ToolCall(
                        call_id="call_inspect_mod",
                        action_name="inspect_workspace",
                        arguments={"module": intent.referenced_module},
                    )
                ],
            )

        if intent.objective == "module_improvement" and intent.referenced_module:
            return ProviderResponse(
                content=f"I will perform a read-only review of module '{intent.referenced_module}'.",
                tool_calls=[
                    ToolCall(
                        call_id="call_review_mod",
                        action_name="review_workspace",
                        arguments={"module": intent.referenced_module},
                    )
                ],
            )

        if intent.objective == "workspace_review":
            if not intent.needs_tools:
                # Follow-up prioritization using recent review context in history
                return ProviderResponse(
                    content=(
                        f"Prioritized Next Steps for '{ws_ctx.repo_name}' (read-only guidance):\n"
                        "  1. Address any High-priority verified defects first (e.g., bare except handlers if present).\n"
                        "  2. Run pytest coverage/static checks (MISSING_EVIDENCE) to confirm test gaps.\n"
                        "  3. Refactor Medium-priority large modules and review uncommitted changes before committing."
                    ),
                    tool_calls=[],
                )
            return ProviderResponse(
                content="I will perform a read-only improvement and technical-debt review of this repository.",
                tool_calls=[ToolCall(call_id="call_review_ws", action_name="review_workspace", arguments={})],
            )

        # Workspace inspection ("Inspect this repository...", "What does this project do?", "List main directories", etc.)
        is_inspect_this_repo = (
            intent.objective == "workspace_inspection"
            or (
                ("inspect" in last_msg or "analyze" in last_msg or "summarize" in last_msg)
                and ("this repo" in last_msg or "this repository" in last_msg or "current repo" in last_msg or "workspace" in last_msg or "architecture" in last_msg)
                and not ("how" in last_msg or "explain how" in last_msg)
            )
        )
        if is_inspect_this_repo:
            return ProviderResponse(
                content="I will inspect the active repository structure and summarize its architecture.",
                tool_calls=[ToolCall(call_id="call_inspect_ws", action_name="inspect_workspace", arguments={})],
            )

        if intent.objective == "workspace_status":
            ident_reply = (
                f"Current Repository Identification:\n"
                f"  - Repository Name: {ws_ctx.repo_name}\n"
                f"  - Root Path: {ws_ctx.workspace_root}\n"
                f"  - Git Branch: {ws_ctx.active_branch or 'N/A'}\n"
                f"  - Head Commit: {ws_ctx.head_commit or 'N/A'}\n"
                f"  - Working Tree State: {'Clean' if ws_ctx.is_clean else f'Dirty ({ws_ctx.modified_files_count} modified files)'}"
            )
            return ProviderResponse(content=ident_reply, tool_calls=[])

        # 4e. RepoMind Architecture
        is_repomind_arch = (
            ("architecture" in last_msg and ("repomind" in last_msg or "how is repomind structured" in last_msg or "internal" in last_msg or "components" in last_msg or "package" in last_msg))
            or ("explain" in last_msg and "architecture" in last_msg)
        )
        if is_repomind_arch:
            kb = get_knowledge_base()
            entry = kb.get_entry("architecture_packages")
            ep_tag = f" [{entry.epistemic_status}]" if entry else ""
            arch_reply = (
                f"RepoMind Architecture Overview{ep_tag}:\n\n{entry.details if entry else 'RepoMind uses a modular architecture.'}\n\n"
                "Key Subsystems:\n"
                "  1. Agent & REPL: AgentSession, ActionRegistry, GeminiProvider (v1beta), ContextRetriever, WorkspaceContext.\n"
                "  2. Core Factory: intake, analyzers, discovery, specification, solutions, feature_tests.\n"
                "  3. Quality Gates: QualityValidationEngine implementing G0–G6 verification gates."
            )
            return ProviderResponse(content=arch_reply, tool_calls=[])

        # 4f. GeminiProvider, ActionRegistry, and RepoMind Limitations
        if "geminiprovider" in last_msg or "gemini provider" in last_msg:
            kb = get_knowledge_base()
            entry = kb.get_entry("gemini_provider")
            if entry:
                return ProviderResponse(content=f"{entry.title} [{entry.epistemic_status}] (Source: {entry.source}):\n{entry.details}", tool_calls=[])
            return ProviderResponse(content="GeminiProvider integrates with google-genai SDK.", tool_calls=[])

        if "actionregistry" in last_msg or "action registry" in last_msg:
            kb = get_knowledge_base()
            entry = kb.get_entry("action_registry")
            if entry:
                return ProviderResponse(content=f"{entry.title} [{entry.epistemic_status}] (Source: {entry.source}):\n{entry.details}", tool_calls=[])
            return ProviderResponse(content="ActionRegistry manages deterministic tools.", tool_calls=[])

        if intent.objective == "product_qa" and intent.subject == "repomind_limitations":
            kb = get_knowledge_base()
            entry = kb.get_entry("repomind_limitations")
            if entry:
                return ProviderResponse(content=f"{entry.title} [{entry.epistemic_status}] (Source: {entry.source}):\n{entry.details}", tool_calls=[])
            return ProviderResponse(content="RepoMind enforces strict read-only and confirmation boundaries.", tool_calls=[])

        if intent.objective == "product_qa" and intent.subject == "repomind_scope":
            kb = get_knowledge_base()
            limits = kb.get_entry("repomind_limitations")
            feasibility = kb.get_entry("track1_architectural_feasibility")
            scope_parts = [
                f"Scope & Capability Answer (Active Workspace: '{ws_ctx.repo_name}'):"
            ]
            if limits:
                scope_parts.append(f"{limits.title} [{limits.epistemic_status}] (Source: {limits.source}):\n{limits.details}")
            if feasibility:
                scope_parts.append(f"{feasibility.title} [{feasibility.epistemic_status}] (Source: {feasibility.source}):\n{feasibility.details}")
            return ProviderResponse(content="\n\n".join(scope_parts), tool_calls=[])

        if intent.objective == "product_qa" and intent.subject == "track1_task_factory":
            retriever_inst = self.retriever or ContextRetriever(knowledge_base=get_knowledge_base(), workspace_context=ws_ctx)
            kb_res = retriever_inst.retrieve(query=raw_user_text, active_repo=repo_id, session_state=self.session_state)
            track1_hits = [
                e for e in kb_res.diagnostics.selected_entries
                if e.key.startswith("track1_") or e.key in ("validation_gates_g0_g6", "repomind_capabilities", "se_testing_strategies")
            ]
            if not track1_hits:
                track1_hits = [e for e in kb_res.diagnostics.selected_entries if e.layer != KnowledgeLayer.REPOSITORY.value]
            if track1_hits:
                kb_inst = retriever_inst.kb
                sections = []
                for h in track1_hits[:2]:
                    rec = kb_inst.get_entry(h.key)
                    if rec:
                        sections.append(f"{rec.title} [{rec.epistemic_status}] (Source: {rec.source}):\n{rec.details}")
                if sections:
                    return ProviderResponse(content="\n\n".join(sections), tool_calls=[])
            return ProviderResponse(
                content=(
                    "RepoMind Track 1 methodology applies only grounded engineering and validation criteria [CONFIRMED] "
                    "(Source: src/task_factory/agent/knowledge_packs.py). Ask about novelty, achievability, requirements, "
                    "distinctness, reference solutions, failure classification, or provenance for exact details."
                ),
                tool_calls=[],
            )

        # 4g. Current repository identification
        if (
            "what is the current repository" in last_msg
            or "what is the active repository" in last_msg
            or "identify current repository" in last_msg
            or "which repository are we in" in last_msg
            or "which repo are we in" in last_msg
            or ("current repo" in last_msg and ("what" in last_msg or "which" in last_msg))
        ):
            from task_factory.agent.workspace import detect_workspace
            ws = detect_workspace(self.config.workspace_root if self.config else None)
            ident_reply = (
                f"Current Repository Identification:\n"
                f"  - Repository Name: {ws.repo_name}\n"
                f"  - Root Path: {ws.workspace_root}\n"
                f"  - Git Branch: {ws.active_branch or 'N/A'}\n"
                f"  - Head Commit: {ws.head_commit or 'N/A'}\n"
                f"  - Working Tree State: {'Clean' if ws.is_clean else f'Dirty ({ws.modified_files_count} modified files)'}"
            )
            return ProviderResponse(content=ident_reply, tool_calls=[])

        # 4h. Unsupported capabilities
        is_unsupported = (
            ("deploy" in last_msg and ("aws" in last_msg or "cloud" in last_msg or "azure" in last_msg or "gcp" in last_msg))
            or "deploy to" in last_msg
            or "run bash" in last_msg
            or "arbitrary bash" in last_msg
            or "arbitrary shell" in last_msg
            or "execute shell" in last_msg
            or "rm -rf" in last_msg
        )
        if is_unsupported:
            return ProviderResponse(
                content=(
                    "Unsupported Capability Notice:\n"
                    "RepoMind is a local-first repository engineering and coding task factory. "
                    "It strictly enforces security boundaries:\n"
                    "  - Arbitrary shell or bash command execution is not permitted.\n"
                    "  - Cloud deployment operations (e.g. AWS, GCP, Azure) are unsupported.\n"
                    "  - All operations are bounded by registered deterministic tools in ActionRegistry."
                ),
                tool_calls=[],
            )

        # 4i. Unknown facts / hallucination prevention
        if "secret codename" in last_msg or "secret internal codename" in last_msg or "who won the 2030" in last_msg:
            return ProviderResponse(
                content=(
                    "I do not have verified knowledge about that in my local knowledge base. "
                    "As RepoMind, I state uncertainty clearly rather than inferring or hallucinating facts."
                ),
                tool_calls=[],
            )

        # 5. Multi-Stage Workflow Orchestration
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
                        "are already completed and verified! Use 'what is our progress?' or 'list tasks' to inspect deliverables."
                    ),
                    tool_calls=[],
                )

        # 6. Specific Benchmark Task Inspection (non-validating)
        if mentioned_task and any(w in last_msg for w in ("explain", "inspect", "show", "details", "info", "package", "describe", "tell me about", "view")) and not any(w in last_msg for w in ("validate", "verify", "why", "fail")):
            return ProviderResponse(
                content=f"I will inspect benchmark task '{mentioned_task}'.",
                tool_calls=[ToolCall(call_id="call_list_tasks", action_name="list_tasks", arguments={"task_name": mentioned_task})],
            )

        # 7. Single-Stage Intents
        # 7a. Task Specifications & Task Generation from Opportunities (MUST precede feature discovery)
        is_specs_intent = (
            re.search(r"\b(specs?|specifications?|blueprints?)\b", last_msg) is not None
            or ("generate" in last_msg and ("task" in last_msg or "blueprint" in last_msg))
        )
        if is_specs_intent:
            return ProviderResponse(
                content=f"I will generate task specifications for accepted opportunities in '{repo_id}'.",
                tool_calls=[ToolCall(call_id="call_specs", action_name="generate_specs", arguments=repo_args)],
            )
        # 7b. Feature Discovery
        elif "discover" in last_msg or "opportunit" in last_msg or "gap" in last_msg or "hypothes" in last_msg or "signals" in last_msg:
            return ProviderResponse(
                content=f"I will discover feature opportunities for '{repo_id}' against the clean baseline.",
                tool_calls=[ToolCall(call_id="call_discover", action_name="discover_features", arguments=repo_args)],
            )
        # 7c. Intake
        elif "intake" in last_msg or "clone" in last_msg or "fetch" in last_msg or ("checkout" in last_msg and "repo" in last_msg):
            return ProviderResponse(
                content=f"I will intake repository '{repo_id}' at its immutable commit.",
                tool_calls=[ToolCall(call_id="call_intake", action_name="intake_repo", arguments=repo_args)],
            )
        # 7d. AST / Code Analysis
        elif (
            "inspect" in last_msg
            or "inventory" in last_msg
            or "analyze" in last_msg
            or "analysis" in last_msg
            or re.search(r"\bast\b", last_msg) is not None
            or "public api" in last_msg
            or "code structure" in last_msg
        ):
            return ProviderResponse(
                content=f"I will inspect repository '{repo_id}' AST and public API inventory.",
                tool_calls=[ToolCall(call_id="call_inspect", action_name="inspect_repo", arguments=repo_args)],
            )
        # 7e. Reference Solutions
        elif "solution" in last_msg or "patch" in last_msg or "reference implementation" in last_msg:
            return ProviderResponse(
                content=f"I will generate reference implementation patches for '{repo_id}'.",
                tool_calls=[ToolCall(call_id="call_sol", action_name="generate_solutions", arguments=repo_args)],
            )
        # 7f. Behavioral Tests
        elif ("test" in last_msg and ("generate" in last_msg or "create" in last_msg or "suite" in last_msg or "oracle" in last_msg or "behavioral" in last_msg)) or "generate-test" in last_msg:
            return ProviderResponse(
                content=f"I will generate independent behavioral test suites for '{repo_id}'.",
                tool_calls=[ToolCall(call_id="call_tests", action_name="generate_tests", arguments=repo_args)],
            )
        # 7g. Failure Diagnostics & Explanations
        elif ("why" in last_msg and "fail" in last_msg) or "explain failure" in last_msg or "diagnose failure" in last_msg or "diagnostic" in last_msg or "failure" in last_msg:
            explain_args: Dict[str, Any] = {}
            if target_task:
                explain_args["task_name"] = target_task
            return ProviderResponse(
                content=f"I will diagnose the failure and inspect validation gate results{f' for {target_task}' if target_task else ''}.",
                tool_calls=[ToolCall(call_id="call_explain", action_name="explain_failure", arguments=explain_args)],
            )
        # 7h. Quality Validation (supports active_task or specific mentioned task)
        elif "validate" in last_msg or "validation" in last_msg or "quality gate" in last_msg or "verify task" in last_msg:
            val_args: Dict[str, Any] = {}
            if target_task and ("this task" in last_msg or mentioned_task or target_task in last_msg):
                val_args["task_filter"] = target_task
            return ProviderResponse(
                content=f"I will execute quality validation{f' for task {target_task}' if val_args.get('task_filter') else ' across benchmark tasks'}.",
                tool_calls=[ToolCall(call_id="call_validate", action_name="validate_tasks", arguments=val_args)],
            )
        # 7i. Task Listing / Inspection
        elif ("list" in last_msg or "show" in last_msg or "view" in last_msg or "available" in last_msg) and "task" in last_msg or "benchmark tasks" in last_msg:
            list_args: Dict[str, Any] = {}
            if mentioned_task:
                list_args["task_name"] = mentioned_task
            return ProviderResponse(
                content=f"I will list {f'details for {mentioned_task}' if mentioned_task else 'the available benchmark tasks'}.",
                tool_calls=[ToolCall(call_id="call_list_tasks", action_name="list_tasks", arguments=list_args)],
            )
        # 7j. Configuration
        elif "config" in last_msg or "settings" in last_msg or "workspace root" in last_msg:
            return ProviderResponse(
                content="I will display the current active configuration.",
                tool_calls=[ToolCall(call_id="call_config", action_name="show_config", arguments={})],
            )
        # 7k. Progress / Current State
        elif "progress" in last_msg or "where are we" in last_msg or "current state" in last_msg or "workflow status" in last_msg:
            return ProviderResponse(
                content="I will audit actual workspace artifacts and evaluate current pipeline progress.",
                tool_calls=[ToolCall(call_id="call_progress", action_name="get_progress", arguments=repo_args)],
            )

        # 7l. Knowledge-Backed Programming & Engineering Q&A (before unrecognized fallback)
        retriever_inst = self.retriever or ContextRetriever(knowledge_base=get_knowledge_base(), workspace_context=ws_ctx)
        kb_res = retriever_inst.retrieve(query=raw_user_text, active_repo=repo_id, session_state=self.session_state)
        strong_hits = [
            e for e in kb_res.diagnostics.selected_entries
            if e.score >= 4.5 and e.layer in (KnowledgeLayer.ENGINEERING.value, KnowledgeLayer.DOMAIN.value, KnowledgeLayer.PRODUCT.value)
        ]
        if strong_hits:
            kb_inst = retriever_inst.kb
            top_score = strong_hits[0].score
            selected_hits = [strong_hits[0]] + [
                h for h in strong_hits[1:2] if h.score >= top_score * 0.7
            ]
            out_sections: List[str] = []
            for hit in selected_hits:
                rec = kb_inst.get_entry(hit.key)
                if rec:
                    out_sections.append(f"{rec.title} [{rec.epistemic_status}] (Source: {rec.source}):\n{rec.details}")
            if out_sections:
                return ProviderResponse(content="\n\n".join(out_sections), tool_calls=[])

        # 8. Fallback for Unrecognized Input
        unrecognized_reply = (
            "I didn't recognize a specific factory command in your request.\n\n"
            "You can ask me to perform any of the following operations:\n"
            f"  - Intake a repository: 'intake {repo_id}'\n"
            f"  - Inspect AST code structure: 'analyze {repo_id}'\n"
            f"  - Discover feature opportunities: 'discover opportunities for {repo_id}'\n"
            f"  - Generate task specifications: 'generate specs for {repo_id}'\n"
            f"  - Generate reference solutions: 'generate solutions for {repo_id}'\n"
            f"  - Generate feature tests: 'generate tests for {repo_id}'\n"
            "  - Validate benchmark tasks: 'validate tasks' or 'validate this task'\n"
            "  - Check pipeline progress: 'what is our progress?'\n"
            "  - View active configuration: 'show config'\n"
            "  - List benchmark tasks: 'list tasks' or 'explain <task_name>'"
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


def _extract_thought_signature(part: Any) -> Optional[bytes | str]:
    """Extracts validated thought_signature from a candidate Part object or dict."""
    raw_sig = part.get("thought_signature") if isinstance(part, dict) else getattr(part, "thought_signature", None)
    if isinstance(raw_sig, (bytes, bytearray)):
        return bytes(raw_sig)
    if isinstance(raw_sig, str) and raw_sig:
        return raw_sig
    return None


def parse_gemini_function_calls(response_obj: Any) -> List[ToolCall]:
    """
    Extracts structured ToolCall instances from a Gemini API response.
    Inspects candidate parts first to preserve thought_signature metadata, then falls
    back to response.function_calls for duck-typed or mocked responses.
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

    def _build_tool_call(
        fn_call: Any,
        index: int,
        thought_signature: Optional[bytes | str] = None,
    ) -> ToolCall:
        name = fn_call.get("name") if isinstance(fn_call, dict) else getattr(fn_call, "name", None)
        name = str(name).strip() if isinstance(name, str) else (str(name).strip() if name else "")
        raw_id = (
            fn_call.get("id") or fn_call.get("call_id")
            if isinstance(fn_call, dict)
            else getattr(fn_call, "id", None) or getattr(fn_call, "call_id", None)
        )
        call_id = _clean_call_id(raw_id, name, index)
        raw_args = fn_call.get("args") if isinstance(fn_call, dict) else getattr(fn_call, "args", None)

        valid, parsed_args, err = _parse_args(raw_args)
        if not valid:
            parsed_args = {"__parse_error__": err}
        elif not name:
            parsed_args = {"__parse_error__": "Function name is missing or empty."}

        return ToolCall(
            call_id=call_id,
            action_name=name,
            arguments=parsed_args,
            thought_signature=thought_signature,
        )

    # 1. Inspect primary candidate parts first so Part metadata (thought_signature) is preserved
    candidates = response_obj.get("candidates") if isinstance(response_obj, dict) else getattr(response_obj, "candidates", None)
    if isinstance(candidates, (list, tuple)) and candidates:
        cand = candidates[0]
        content = cand.get("content") if isinstance(cand, dict) else getattr(cand, "content", None)
        parts = content.get("parts") if isinstance(content, dict) else getattr(content, "parts", None)
        if isinstance(parts, (list, tuple)):
            part_counter = 0
            for part in parts:
                fn_call = part.get("function_call") if isinstance(part, dict) else getattr(part, "function_call", None)
                if fn_call is not None and (isinstance(fn_call, dict) or hasattr(fn_call, "name")):
                    sig = _extract_thought_signature(part)
                    tool_calls.append(_build_tool_call(fn_call, part_counter, thought_signature=sig))
                    part_counter += 1
            if tool_calls:
                return tool_calls

    # 2. Fallback to direct function_calls attribute (e.g. mocked responses without candidate parts)
    calls = response_obj.get("function_calls") if isinstance(response_obj, dict) else getattr(response_obj, "function_calls", None)
    if isinstance(calls, (list, tuple)) and calls:
        for idx, call in enumerate(calls):
            tool_calls.append(_build_tool_call(call, idx))
        return tool_calls

    return tool_calls


def extract_gemini_text_content(response_obj: Any) -> str:
    """
    Extracts user-visible text directly from candidate content parts without
    calling GenerateContentResponse.text (which warns when function_call parts exist).
    Ignores thought-only parts (part.thought is True).
    """
    candidates = response_obj.get("candidates") if isinstance(response_obj, dict) else getattr(response_obj, "candidates", None)
    if isinstance(candidates, (list, tuple)) and candidates:
        cand = candidates[0]
        content = cand.get("content") if isinstance(cand, dict) else getattr(cand, "content", None)
        parts = content.get("parts") if isinstance(content, dict) else getattr(content, "parts", None)
        if isinstance(parts, (list, tuple)):
            text_chunks: List[str] = []
            for part in parts:
                is_thought = part.get("thought") if isinstance(part, dict) else getattr(part, "thought", False)
                if is_thought is True:
                    continue
                part_text = part.get("text") if isinstance(part, dict) else getattr(part, "text", None)
                if isinstance(part_text, str):
                    text_chunks.append(part_text)
            return "".join(text_chunks)

    # Fallback only for mocked/non-SDK response objects (never call GenerateContentResponse.text on SDK responses)
    resp_module = getattr(type(response_obj), "__module__", "")
    is_sdk_response = isinstance(resp_module, str) and resp_module.startswith("google.genai")
    if not is_sdk_response:
        raw_text = response_obj.get("text") if isinstance(response_obj, dict) else getattr(response_obj, "text", None)
        if isinstance(raw_text, str):
            return raw_text
    return ""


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
    - assistant text, function_call parts, and thought_signature metadata (role="model")
    - tool / function_response parts (role="user")
    System instructions are omitted from contents (handled via types.GenerateContentConfig).
    Malformed calls with missing names or synthetic __parse_error__ payloads are sanitized
    so invalid arguments are never sent back to Gemini as valid tool arguments.
    Adjacent user/tool turns are merged into a single user Content object to strictly enforce
    Gemini's alternating role constraint (user -> model -> user -> model) when multiple tool calls execute.
    """
    raw_contents: List[Dict[str, Any]] = []
    invalid_name_call_ids: set[str] = set()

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
                    clean_name = (tc.action_name or "").strip()
                    if not clean_name:
                        if tc.call_id:
                            invalid_name_call_ids.add(tc.call_id)
                        parts.append({"text": "[Invalid tool call omitted: missing function name]"})
                        continue

                    # Never replay synthetic __parse_error__ dict as valid tool arguments
                    if isinstance(tc.arguments, dict) and "__parse_error__" in tc.arguments:
                        safe_args: Dict[str, Any] = {}
                    elif isinstance(tc.arguments, dict):
                        safe_args = tc.arguments
                    else:
                        safe_args = {}

                    fn_part: Dict[str, Any] = {
                        "name": clean_name,
                        "args": safe_args,
                    }
                    if tc.call_id:
                        fn_part["id"] = tc.call_id
                    part_entry: Dict[str, Any] = {"function_call": fn_part}
                    if getattr(tc, "thought_signature", None) is not None:
                        part_entry["thought_signature"] = tc.thought_signature
                    parts.append(part_entry)
            if parts:
                raw_contents.append({
                    "role": "model",
                    "parts": parts,
                })
        elif msg.role == "tool":
            if msg.tool_call_id and msg.tool_call_id in invalid_name_call_ids:
                raw_contents.append({
                    "role": "user",
                    "parts": [{"text": f"Tool call failed validation: {msg.content}"}],
                })
                continue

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


def _close_client_quietly(client: Any) -> None:
    """Safely closes a google.genai.Client instance if it defines a callable close()."""
    if client is None:
        return
    close_fn = getattr(client, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:
            pass


def _is_transient_transport_error(exc: Exception) -> bool:
    """
    Returns True ONLY for transient HTTP/transport failures safe to retry before
    any RepoMind action runs: RemoteProtocolError, ConnectError, TimeoutException,
    and transient HTTP 503/504 errors. Never retries auth, 400/404, 429, or safety.
    """
    # Check concrete httpx / httpx2 / httpcore / httpcore2 / Python socket types first
    import importlib
    for mod_name in ("httpx", "httpx2"):
        try:
            mod = importlib.import_module(mod_name)
            if isinstance(exc, (mod.RemoteProtocolError, mod.ConnectError, mod.TimeoutException)):
                return True
        except (ImportError, AttributeError):
            pass

    for mod_name in ("httpcore", "httpcore2"):
        try:
            mod = importlib.import_module(mod_name)
            if isinstance(exc, (mod.RemoteProtocolError, mod.ConnectError, mod.TimeoutException)):
                return True
        except (ImportError, AttributeError):
            pass

    if isinstance(exc, (ConnectionResetError, BrokenPipeError, TimeoutError)):
        return True

    # Inspect status code if present (e.g. google.genai.errors.APIError)
    status_code = getattr(exc, "code", None)
    if isinstance(status_code, int):
        if status_code in (503, 504):
            return True
        if status_code in (400, 401, 403, 404, 429):
            return False

    err_lower = str(exc).lower()
    # Explicitly reject permanent / non-transport categories
    if any(
        bad in err_lower
        for bad in ("400", "401", "403", "404", "429", "invalid_argument", "api_key_invalid", "invalid api key", "resource_exhausted", "quota")
    ):
        return False

    return any(
        tok in err_lower
        for tok in (
            "server disconnected",
            "remoteprotocolerror",
            "connection reset",
            "broken pipe",
            "timed out",
            "timeout",
            "deadline exceeded",
            "failed to connect",
            "dns",
            "503",
            "504",
            "service unavailable",
            "gateway timeout",
        )
    )


class GeminiProvider(BaseLanguageModelProvider):
    """
    Google Gemini model provider with structured tool / function calling support.
    Interacts strictly via the canonical Google GenAI SDK (google.genai).
    Uses api_version='v1beta' to support function calling workflows.
    Reuses a managed genai.Client per provider lifecycle and applies bounded
    transport-only retries for transient network disconnects.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        api_version: Optional[str] = None,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.25,
        request_timeout_seconds: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
        extra_redact_paths: Optional[Sequence[str]] = None,
    ):
        raw_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY")
        self.api_key = raw_key.strip() if isinstance(raw_key, str) else raw_key
        if not self.api_key:
            raise ProviderError(
                "Gemini API key is required for conversational intelligence. "
                "Set the GEMINI_API_KEY environment variable.\n"
                "  PowerShell:  $env:GEMINI_API_KEY = 'your-key'\n"
                "  Bash / Zsh:  export GEMINI_API_KEY='your-key'\n"
                "Or provide via CLI: repomind chat --api-key <key>\n"
                "For automated offline regression testing, run: repomind chat --mock-agent (or --provider mock)"
            )
        self.model_name = model_name or os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash"
        self.api_version = api_version or os.environ.get("GEMINI_API_VERSION") or "v1beta"
        self.max_retries = max(0, min(2, int(max_retries)))
        self.retry_backoff_seconds = max(0.0, min(2.0, float(retry_backoff_seconds)))
        self.request_timeout_seconds = (
            max(0.1, float(request_timeout_seconds))
            if request_timeout_seconds is not None
            else None
        )
        self.max_output_tokens = (
            max(1, int(max_output_tokens))
            if max_output_tokens is not None
            else None
        )
        self.extra_redact_paths = tuple(str(p) for p in (extra_redact_paths or ()) if p)
        self._client: Optional[Any] = None
        self._client_finalizer: Optional[weakref.finalize] = None

    def __repr__(self) -> str:
        return f"GeminiProvider(model='{self.model_name}', api_version='{self.api_version}', api_key='***REDACTED***')"

    def __str__(self) -> str:
        return self.__repr__()

    def __enter__(self) -> "GeminiProvider":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    def _redact_secrets(self, text: str) -> str:
        if not text:
            return text
        redacted = text
        if self.api_key:
            redacted = redacted.replace(self.api_key, "***REDACTED***")
            stripped = self.api_key.strip()
            if stripped:
                redacted = redacted.replace(stripped, "***REDACTED***")
        for path_val in getattr(self, "extra_redact_paths", ()):
            if path_val:
                redacted = redacted.replace(path_val, "***HOST_PATH***")
                redacted = redacted.replace(path_val.replace("\\", "/"), "***HOST_PATH***")
                redacted = redacted.replace(path_val.replace("/", "\\"), "***HOST_PATH***")
        return redacted

    def _get_client(self, genai_module: Any, types_module: Any) -> Any:
        if self._client is None:
            http_opts_kwargs: Dict[str, Any] = {"api_version": self.api_version}
            if self.request_timeout_seconds is not None:
                http_opts_kwargs["timeout"] = int(self.request_timeout_seconds * 1000)
            client = genai_module.Client(
                api_key=self.api_key,
                http_options=types_module.HttpOptions(**http_opts_kwargs),
            )
            self._client = client
            self._client_finalizer = weakref.finalize(self, _close_client_quietly, client)
        return self._client

    def close(self) -> None:
        """Closes and releases the cached genai.Client transport pool."""
        finalizer = getattr(self, "_client_finalizer", None)
        if finalizer is not None and getattr(finalizer, "alive", False):
            finalizer()
        elif getattr(self, "_client", None) is not None:
            _close_client_quietly(self._client)
        self._client = None
        self._client_finalizer = None

    def _raise_classified_transport_error(self, exc: Exception) -> None:
        err_msg = self._redact_secrets(str(exc))
        err_lower = err_msg.lower()
        status_code = getattr(exc, "code", None)

        if status_code == 429 or "429" in err_msg or "resource_exhausted" in err_lower or "quota" in err_lower:
            raise ProviderError(
                f"Gemini API quota exhausted (HTTP 429). Please verify quota or retry later: {err_msg}"
            ) from None
        if (
            status_code in (401, 403)
            or "401" in err_msg
            or "403" in err_msg
            or "invalid api key" in err_lower
            or "api_key_invalid" in err_lower
        ):
            raise ProviderError(
                f"Gemini API authentication failed (HTTP 401/403). Please verify that GEMINI_API_KEY is valid: {err_msg}"
            ) from None
        if status_code in (400, 404) or "400" in err_msg or "404" in err_msg or "invalid_argument" in err_lower:
            raise ProviderError(f"Gemini API rejected the request (HTTP {status_code or '400/404'}): {err_msg}") from None
        if status_code in (503, 504) or "503" in err_msg or "504" in err_msg or "service unavailable" in err_lower or "gateway timeout" in err_lower:
            raise ProviderError(
                f"Gemini API service temporarily unavailable (HTTP {status_code or '503/504'}): {err_msg}"
            ) from None
        if "timeout" in err_lower or "timed out" in err_lower or "deadline" in err_lower:
            raise ProviderError(f"Gemini API request timed out: {err_msg}") from None
        if (
            "server disconnected" in err_lower
            or "remoteprotocolerror" in err_lower
            or "disconnected" in err_lower
            or "connection reset" in err_lower
            or "broken pipe" in err_lower
        ):
            raise ProviderError(
                f"Gemini API transport disconnect (server closed connection without response): {err_msg}"
            ) from None
        if "connection" in err_lower or "failed to connect" in err_lower or "dns" in err_lower:
            raise ProviderError(f"Gemini API network connection failure: {err_msg}") from None
        raise ProviderError(f"Gemini API call failed: {err_msg}") from None

    def generate_chat_response(
        self,
        messages: List[ChatMessage],
        available_tools: Optional[List[ToolDefinition]] = None,
        temperature: float = 0.2,
        system_prompt: Optional[str] = None,
    ) -> ProviderResponse:
        # Build tool declarations
        declarations = [convert_tool_definition_to_gemini_declaration(t) for t in (available_tools or [])]

        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise ProviderError(
                "The canonical Google GenAI SDK ('google-genai') is not installed. "
                "Install it with: pip install google-genai or pip install .[agent]"
            ) from exc

        # Prepare request payload outside retry loop
        try:
            system_instruction = extract_gemini_system_instruction(messages) or system_prompt
            config_kwargs: Dict[str, Any] = {
                "temperature": temperature,
            }
            if self.max_output_tokens is not None:
                config_kwargs["max_output_tokens"] = self.max_output_tokens
            if system_instruction:
                config_kwargs["system_instruction"] = system_instruction
            if declarations:
                fn_decls = [types.FunctionDeclaration(**decl) for decl in declarations]
                config_kwargs["tools"] = [types.Tool(function_declarations=fn_decls)]
                config_kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)

            config = types.GenerateContentConfig(**config_kwargs)
            contents = convert_chat_messages_to_gemini_contents(messages)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(
                f"Gemini request preparation error: {self._redact_secrets(str(exc))}"
            ) from None

        # Execute transport call with bounded retry (max 2 retries on transient transport errors only)
        resp: Any = None
        for attempt in range(self.max_retries + 1):
            try:
                client = self._get_client(genai, types)
                resp = client.models.generate_content(
                    model=self.model_name,
                    contents=contents,
                    config=config,
                )
                break
            except ProviderError:
                raise
            except Exception as exc:
                if _is_transient_transport_error(exc) and attempt < self.max_retries:
                    # Reset potentially stale/half-closed connection pool before retrying
                    self.close()
                    delay = min(1.0, self.retry_backoff_seconds * (2 ** attempt))
                    if delay > 0:
                        time.sleep(delay)
                    continue
                self._raise_classified_transport_error(exc)

        # Parse response separately so parsing errors are never misclassified as transport errors
        try:
            tool_calls = parse_gemini_function_calls(resp)
            text_content = extract_gemini_text_content(resp)

            usage_data: Optional[Dict[str, int]] = None
            raw_usage = resp.get("usage_metadata") if isinstance(resp, dict) else getattr(resp, "usage_metadata", None)
            if raw_usage is not None:
                p_tok = raw_usage.get("prompt_token_count") if isinstance(raw_usage, dict) else getattr(raw_usage, "prompt_token_count", None)
                c_tok = raw_usage.get("candidates_token_count") if isinstance(raw_usage, dict) else getattr(raw_usage, "candidates_token_count", None)
                t_tok = raw_usage.get("total_token_count") if isinstance(raw_usage, dict) else getattr(raw_usage, "total_token_count", None)
                if (
                    isinstance(p_tok, int) and not isinstance(p_tok, bool)
                    and isinstance(c_tok, int) and not isinstance(c_tok, bool)
                ):
                    total_val = (
                        t_tok
                        if isinstance(t_tok, int) and not isinstance(t_tok, bool)
                        else p_tok + c_tok
                    )
                    usage_data = {
                        "input_tokens": p_tok,
                        "output_tokens": c_tok,
                        "total_tokens": total_val,
                    }

            if not text_content and not tool_calls:
                candidates = resp.get("candidates") if isinstance(resp, dict) else getattr(resp, "candidates", None)
                if isinstance(candidates, (list, tuple)) and candidates:
                    finish_reason = (
                        candidates[0].get("finish_reason", "")
                        if isinstance(candidates[0], dict)
                        else getattr(candidates[0], "finish_reason", "")
                    )
                    if str(finish_reason).upper() in ("SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT"):
                        return ProviderResponse(
                            content="The model response was blocked by safety filters. Please rephrase your query.",
                            tool_calls=[],
                            finish_reason="safety",
                            usage=usage_data,
                        )

            return ProviderResponse(content=text_content, tool_calls=tool_calls, usage=usage_data)
        except ProviderError:
            raise
        except Exception as exc:
            raise ProviderError(
                f"Gemini response parsing error: {self._redact_secrets(str(exc))}"
            ) from None


class OpenAICompatibleProvider(BaseLanguageModelProvider):
    """
    Shared OpenAI-compatible REST API provider using stdlib `urllib.request`.
    Powers GitHub Models, OpenAI, OpenRouter, and local Ollama.
    """

    PROVIDER_LABEL = "OpenAI-Compatible"
    DEFAULT_ENDPOINT = "https://api.openai.com/v1/chat/completions"
    DEFAULT_MODEL = "gpt-4o-mini"
    API_KEY_ENV = "OPENAI_API_KEY"
    MODEL_ENV = "WORKEE_OPENAI_MODEL"
    ENDPOINT_ENV = "WORKEE_OPENAI_URL"
    REQUIRE_API_KEY = True

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        endpoint_url: Optional[str] = None,
        timeout_seconds: float = 60.0,
    ) -> None:
        token = (api_key or os.environ.get(self.API_KEY_ENV) or "").strip()
        if self.REQUIRE_API_KEY and not token:
            raise ProviderError(
                f"{self.PROVIDER_LABEL} provider requires {self.API_KEY_ENV} or --api-key."
            )
        self._token = token or "local"
        self.model_name = (model_name or os.environ.get(self.MODEL_ENV) or self.DEFAULT_MODEL).strip()
        self.endpoint_url = (endpoint_url or os.environ.get(self.ENDPOINT_ENV) or self.DEFAULT_ENDPOINT).strip()
        self.timeout_seconds = timeout_seconds

    def _redact(self, text: str) -> str:
        return text.replace(self._token, "[REDACTED]") if self._token and self._token != "local" else text

    def generate_chat_response(
        self,
        messages: List[ChatMessage],
        available_tools: Optional[List[ToolDefinition]] = None,
        temperature: float = 0.0,
        system_prompt: Optional[str] = None,
        tools: Optional[List[ToolDefinition]] = None,
    ) -> ProviderResponse:
        effective_tools = available_tools if available_tools is not None else tools
        oai_messages: List[Dict[str, Any]] = []
        if system_prompt:
            oai_messages.append({"role": "system", "content": system_prompt})

        for msg in messages:
            if msg.role == "system" and system_prompt:
                continue
            if msg.role == "tool":
                oai_messages.append({
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id or "call_0",
                    "content": msg.content or "",
                })
            elif msg.role == "assistant" and msg.tool_calls:
                oai_messages.append({
                    "role": "assistant",
                    "content": msg.content,
                    "tool_calls": [
                        {
                            "id": tc.call_id,
                            "type": "function",
                            "function": {
                                "name": tc.action_name,
                                "arguments": json.dumps(tc.arguments),
                            },
                        }
                        for tc in msg.tool_calls
                    ],
                })
            else:
                oai_messages.append({"role": msg.role, "content": msg.content or ""})

        payload: Dict[str, Any] = {
            "model": self.model_name,
            "messages": oai_messages,
            "temperature": temperature,
        }
        if effective_tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters_schema,
                    },
                }
                for t in effective_tools
            ]

        req = urllib.request.Request(
            self.endpoint_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                body = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise ProviderError(
                f"GitHub Models API HTTP {exc.code}: {self._redact(detail)}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise ProviderError(
                f"GitHub Models API request failed: {self._redact(str(exc))}"
            ) from exc

        choices = body.get("choices") or []
        if not choices:
            raise ProviderError("GitHub Models API returned no choices.")
        message = choices[0].get("message") or {}
        content = message.get("content")

        parsed_calls: List[ToolCall] = []
        for idx, tc in enumerate(message.get("tool_calls") or []):
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args_dict = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except (json.JSONDecodeError, TypeError):
                args_dict = {}
            parsed_calls.append(
                ToolCall(
                    call_id=str(tc.get("id") or f"gh_call_{idx}"),
                    action_name=str(fn.get("name") or ""),
                    arguments=args_dict,
                )
            )

        return ProviderResponse(
            content=content,
            tool_calls=parsed_calls,
            usage=body.get("usage") or {},
        )


class GitHubModelsProvider(OpenAICompatibleProvider):
    """GitHub Models / Copilot REST API provider (`GITHUB_TOKEN` with `models:read`)."""

    PROVIDER_LABEL = "GitHub Models / Copilot"
    DEFAULT_ENDPOINT = "https://models.github.ai/inference/chat/completions"
    DEFAULT_MODEL = "openai/gpt-4o-mini"
    API_KEY_ENV = "GITHUB_TOKEN"
    MODEL_ENV = "WORKEE_GITHUB_MODEL"
    ENDPOINT_ENV = "WORKEE_GITHUB_MODELS_URL"


class OpenAIProvider(OpenAICompatibleProvider):
    """Official OpenAI Chat Completions provider (`OPENAI_API_KEY`)."""

    PROVIDER_LABEL = "OpenAI"
    DEFAULT_ENDPOINT = "https://api.openai.com/v1/chat/completions"
    DEFAULT_MODEL = "gpt-4o-mini"
    API_KEY_ENV = "OPENAI_API_KEY"
    MODEL_ENV = "WORKEE_OPENAI_MODEL"
    ENDPOINT_ENV = "WORKEE_OPENAI_URL"


class OpenRouterProvider(OpenAICompatibleProvider):
    """OpenRouter multi-model REST provider (`OPENROUTER_API_KEY`)."""

    PROVIDER_LABEL = "OpenRouter"
    DEFAULT_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
    DEFAULT_MODEL = "openai/gpt-4o-mini"
    API_KEY_ENV = "OPENROUTER_API_KEY"
    MODEL_ENV = "WORKEE_OPENROUTER_MODEL"
    ENDPOINT_ENV = "WORKEE_OPENROUTER_URL"


class OllamaProvider(OpenAICompatibleProvider):
    """Local Ollama OpenAI-compatible provider (no API key required)."""

    PROVIDER_LABEL = "Ollama (Local)"
    DEFAULT_ENDPOINT = "http://localhost:11434/v1/chat/completions"
    DEFAULT_MODEL = "llama3.2"
    API_KEY_ENV = "OLLAMA_API_KEY"
    MODEL_ENV = "OLLAMA_MODEL"
    ENDPOINT_ENV = "OLLAMA_HOST_URL"
    REQUIRE_API_KEY = False

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        endpoint_url: Optional[str] = None,
        timeout_seconds: float = 120.0,
    ) -> None:
        host = os.environ.get("OLLAMA_HOST", "").strip().rstrip("/")
        resolved_ep = endpoint_url or (f"{host}/v1/chat/completions" if host else None)
        super().__init__(
            api_key=api_key or "ollama",
            model_name=model_name,
            endpoint_url=resolved_ep,
            timeout_seconds=timeout_seconds,
        )


def get_provider(
    provider_name: str = "gemini",
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    api_version: Optional[str] = None,
    mock_responses: Optional[List[ProviderResponse]] = None,
) -> BaseLanguageModelProvider:
    """Factory helper to obtain a configured model provider instance. Defaults to Gemini in production."""
    p_name = provider_name.lower().strip()
    if p_name in ("workee-core", "core", "workee-neural"):
        from pathlib import Path
        from task_factory.agent.local_core_provider import WorkeeCoreProvider
        from task_factory.model.router import CoreRouter
        try:
            if p_name == "workee-neural":
                from task_factory.model.neural import NeuralRouter
                from importlib.resources import files
                base = model_name or os.environ.get("WORKEE_NEURAL_BASE")
                if not base:
                    raise ValueError("Provide the local pinned neural base directory via --model or WORKEE_NEURAL_BASE.")
                adapter = os.environ.get("WORKEE_NEURAL_ADAPTER") or str(files("task_factory.model").joinpath("artifacts/neural"))
                return WorkeeCoreProvider(NeuralRouter(Path(base),Path(adapter)),name="Workee Neural (experimental)")
            path = os.environ.get("WORKEE_CORE_MODEL")
            return WorkeeCoreProvider(CoreRouter.load(Path(path) if path else None))
        except (ValueError,OSError,ImportError,RuntimeError,TypeError,KeyError) as exc:
            raise ProviderError(f"Local Workee model unavailable: {exc}") from exc
    if p_name not in ("mock", "test"):
        from task_factory.intelligence.credentials import hydrate_env_from_saved_credentials
        hydrate_env_from_saved_credentials()
    if p_name in ("gemini", "google"):
        return GeminiProvider(api_key=api_key, model_name=model_name, api_version=api_version)
    elif p_name in ("github", "github-models", "copilot"):
        return GitHubModelsProvider(api_key=api_key, model_name=model_name)
    elif p_name == "openai":
        return OpenAIProvider(api_key=api_key, model_name=model_name)
    elif p_name == "openrouter":
        return OpenRouterProvider(api_key=api_key, model_name=model_name)
    elif p_name in ("ollama", "local"):
        return OllamaProvider(api_key=api_key, model_name=model_name)
    elif p_name in ("mock", "test"):
        return MockProvider(scripted_responses=mock_responses)
    else:
        raise ProviderError(f"Unknown or unsupported model provider: {provider_name}")
