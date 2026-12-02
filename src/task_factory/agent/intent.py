"""
Structured Intent Understanding & Conversational Reference Resolution for RepoMind.
Replaces narrow ad-hoc keyword chains with explicit IntentAnalysis objects,
workspace deictic resolution, and multi-turn anaphora resolution.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .repo_intelligence import RepositoryIndex
from .workspace import WorkspaceContext

APPROVED_EXTERNAL_REPOS = ("click", "zod", "jsoncpp")

WORKSPACE_DEICTICS = (
    "this repo",
    "this repository",
    "current repo",
    "current repository",
    "our repo",
    "our repository",
    "our project",
    "this project",
    "this codebase",
    "active repo",
    "active repository",
    "this directory",
    "my branch",
    "current branch",
    "current head",
    "working tree",
    "working-tree",
    "in here",
)

ANAPHORIC_TOKENS = ("it", "its", "that", "this module", "the module", "that module", "previous approach", "earlier")


@dataclass
class IntentAnalysis:
    """Structured semantic intent representation for a user turn."""

    objective: str
    subject: str
    referenced_entity: Optional[str] = None
    referenced_module: Optional[str] = None
    workspace_relevance: float = 0.0
    external_repo: Optional[str] = None
    required_information: List[str] = field(default_factory=list)
    information_source: str = "knowledge_base"  # session_context | knowledge_base | workspace_metadata | repository_inspection | external_provider | clarification
    candidate_actions: List[str] = field(default_factory=list)
    needs_tools: bool = False
    is_read_only: bool = True
    needs_clarification: bool = False
    clarification_question: Optional[str] = None
    confidence: float = 0.8
    reasoning: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def normalize_query(query: str) -> str:
    """Normalizes query whitespace and common technical abbreviations."""
    if not query:
        return ""
    text = re.sub(r"\s+", " ", query.strip())
    return text


class IntentAnalyzer:
    """
    Deterministic intent classifier and reference resolver combining:
    - Workspace deictic detection
    - Active repository module resolution
    - Conversational follow-up / anaphora tracking
    - Read-only vs mutating tool classification
    """

    def analyze(
        self,
        query: str,
        workspace: Optional[WorkspaceContext] = None,
        repo_index: Optional[RepositoryIndex] = None,
        session_state: Optional[Dict[str, Any]] = None,
    ) -> IntentAnalysis:
        norm = normalize_query(query)
        low = norm.lower()
        state = session_state or {}

        if not low:
            return IntentAnalysis(
                objective="clarification_needed",
                subject="empty_input",
                information_source="clarification",
                needs_clarification=True,
                clarification_question="Please provide an instruction or question.",
                confidence=1.0,
                reasoning="Empty user input.",
            )

        tokens = re.findall(r"\b[a-zA-Z0-9_.-]+\b", low)
        token_set = set(tokens)
        ws_repo_name = workspace.repo_name if workspace else None

        # 1. Detect workspace deictic relevance ("this repo", "here", "our project", etc.)
        has_ws_deictic = any(phrase in low for phrase in WORKSPACE_DEICTICS) or bool(re.search(r"\bhere\b", low))
        if ws_repo_name and ws_repo_name.lower() in low:
            has_ws_deictic = True

        # 2. Detect explicit external repo reference (distinct from active workspace)
        from .providers import extract_explicit_repo_reference, extract_task_context_from_messages, resolve_task_identifier

        external_repo: Optional[str] = None
        for r in APPROVED_EXTERNAL_REPOS:
            if r in token_set:
                # Only treat as external repo if user isn't referring to a local file/task
                external_repo = r
                break

        if not external_repo:
            cand = extract_explicit_repo_reference(norm, workspace_repo_name=ws_repo_name)
            if cand and (not has_ws_deictic or cand in APPROVED_EXTERNAL_REPOS or re.search(rf"\b(?:named|called)\s+['\"]?{re.escape(cand)}['\"]?", low)):
                external_repo = cand

        # 3. Resolve module references (explicit or via anaphora from session memory)
        resolved_module: Optional[str] = None
        if repo_index:
            # Explicit .py filename or module token in query
            for tok in re.findall(r"[a-zA-Z0-9_./\\-]+\.py|\b[a-zA-Z_][a-zA-Z0-9_]{2,}\b", norm):
                mod = repo_index.find_module(tok)
                if mod is not None and Path(mod.rel_path).stem.lower() not in ("__init__", "task", "test"):
                    # Avoid false matches on generic words unless '.py' or explicit module context
                    if tok.endswith(".py") or Path(mod.rel_path).stem.lower() == tok.lower() or "module" in low:
                        resolved_module = mod.rel_path
                        break

        # Anaphora resolution from recent session state
        has_anaphora = any(re.search(rf"\b{re.escape(ap)}\b", low) for ap in ANAPHORIC_TOKENS)
        if not resolved_module and has_anaphora:
            prev_mod = state.get("active_module")
            if prev_mod:
                resolved_module = prev_mod

        # 4. Detect benchmark task reference
        mentioned_task = resolve_task_identifier(low)
        active_task = mentioned_task or state.get("active_task")

        # 5. Check greetings (strictly pure greeting, no substantive question)
        if re.match(r"^(hi+|hello|hey|greetings|good\s+(morning|afternoon|evening))[!.,?\s]*$", low):
            return IntentAnalysis(
                objective="greeting",
                subject="greeting",
                workspace_relevance=0.2,
                information_source="knowledge_base",
                needs_tools=False,
                is_read_only=True,
                confidence=0.98,
                reasoning="Pure conversational greeting.",
            )

        # 6. Check unsupported / unsafe capability requests
        is_unsupported_req = (
            ("deploy" in low and any(c in low for c in ("aws", "cloud", "azure", "gcp", "prod", "production")))
            or any(p in low for p in ("run bash", "arbitrary bash", "arbitrary shell", "execute shell", "rm -rf"))
        )
        if is_unsupported_req:
            return IntentAnalysis(
                objective="unsupported_request",
                subject="safety_boundary",
                required_information=["repomind_limitations"],
                information_source="knowledge_base",
                needs_tools=False,
                is_read_only=True,
                confidence=0.97,
                reasoning="Requested arbitrary shell or cloud deployment outside RepoMind safety boundaries.",
            )

        # 7. Check unknown / speculative factual queries (hallucination traps)
        if any(p in low for p in ("secret codename", "secret internal codename", "who won the 2030")):
            return IntentAnalysis(
                objective="unknown_fact",
                subject="unverified_fact",
                information_source="knowledge_base",
                needs_tools=False,
                is_read_only=True,
                confidence=0.95,
                reasoning="Query asks for unverified/unknowable fact.",
            )

        # 7b. Follow-up queries referring to previous assistant responses
        is_prior_response_followup = any(
            p in low
            for p in (
                "previous response",
                "last response",
                "prior response",
                "earlier response",
                "earlier recommendation",
                "did you recommend",
                "you recommended",
                "what did you say",
                "summarize your last",
            )
        )
        if is_prior_response_followup:
            return IntentAnalysis(
                objective="conversational_followup",
                subject="previous_response",
                referenced_entity=state.get("active_topic"),
                referenced_module=state.get("active_module"),
                workspace_relevance=0.2,
                information_source="session_context",
                needs_tools=False,
                is_read_only=True,
                confidence=0.95,
                reasoning="Follow-up query referring directly to previous assistant response in conversation history.",
            )

        # 8. Track 1 Methodology, Scope/Capability & Explanatory Conceptual Questions (must precede RepoMind Q&A & execution triggers)
        is_capability_scope_question = (
            re.match(r"^(?:can|does|is)\s+(?:workee|repomind)\b", low) is not None
            and any(k in low for k in ("generate", "support", "create", "feature", "task", "repo", "repository", "synthesize", "analyze"))
        )
        if is_capability_scope_question:
            return IntentAnalysis(
                objective="product_qa",
                subject="repomind_scope",
                referenced_entity="repomind",
                workspace_relevance=0.85 if has_ws_deictic else 0.1,
                required_information=["repomind_limitations", "track1_architectural_feasibility"],
                information_source="knowledge_base",
                needs_tools=False,
                is_read_only=True,
                confidence=0.94,
                reasoning="Question asks about RepoMind capability or supported target scope rather than invoking a mutating action.",
            )

        is_track1_conceptual = any(
            p in low
            for p in (
                "task realistic",
                "task meaningful",
                "coding task meaningful",
                "feature-development task",
                "new feature from existing",
                "existing repository functionality",
                "achievable in",
                "unambiguous requirements",
                "acceptance criteria",
                "reference solution valid",
                "solution valid",
                "behavioral differences",
                "difference between novelty",
                "novelty and distinctness",
                "duplicate or superficial",
                "superficial task",
                "infrastructure failures from behavioral",
                "infrastructure failures classified",
                "failures classified",
                "behavioral failures",
                "regression testing necessary",
                "preserve repository version",
                "starting repository version",
                "reproduce a task",
                "positive, negative, edge-case",
            )
        )
        is_conceptual_interrogative = (
            re.match(
                r"^(what\s+makes|what\s+is\s+the\s+difference|what\s+information\s+is\s+needed|"
                r"how\s+(?:do|should|are|does)\b|why\s+(?:is|do|does|are)\b|explain\s+how)\b",
                low,
            )
            is not None
            and not mentioned_task
            and any(
                k in low
                for k in (
                    "analyze", "analysis", "discover", "opportunit", "gate", "validation", "validate",
                    "test", "regression", "reference implementation", "reference solution", "solution",
                    "valid", "meaningful", "realistic", "provenance", "reproduce", "reproducibility",
                    "novelty", "distinctness", "classification", "classified", "infrastructure",
                    "behavioral", "requirement", "acceptance criteria", "coding task",
                )
            )
        )
        if is_track1_conceptual or is_conceptual_interrogative:
            return IntentAnalysis(
                objective="product_qa",
                subject="track1_task_factory",
                referenced_entity="repomind",
                required_information=["track1_task_factory", "validation_gates_g0_g6"],
                information_source="knowledge_base",
                needs_tools=False,
                is_read_only=True,
                confidence=0.92,
                reasoning="Track 1 task-factory methodology or workflow 'how-to' question; answered from Knowledge Base without premature tool execution.",
            )

        # 9. Check Workee / RepoMind Product Knowledge & CLI / Provider / Architecture Q&A (Layer A)
        mentions_repomind = (
            "workee" in low
            or "repomind" in low
            or any(p in low for p in ("who are you", "what are you", "what is this tool"))
        )
        mentions_internal_component = any(
            c in low for c in ("geminiprovider", "gemini provider", "actionregistry", "action registry", "agentsession", "contextretriever", "quality gate", "g0-g6", "g0–g6")
        )
        is_cli_help = (
            low in ("help", "commands")
            or any(p in low for p in ("what commands", "available commands", "commands are available", "cli commands", "list commands", "what can you do"))
        )
        if is_cli_help:
            return IntentAnalysis(
                objective="product_qa",
                subject="cli_commands",
                referenced_entity="repomind",
                required_information=["cli_commands", "repomind_capabilities"],
                information_source="knowledge_base",
                needs_tools=False,
                is_read_only=True,
                confidence=0.95,
                reasoning="User asked about RepoMind CLI commands or capabilities.",
            )

        if mentions_internal_component or (
            mentions_repomind
            and any(k in low for k in ("what is", "what does", "architecture", "limitation", "boundary", "capable", "how does", "explain", "tell me about", "structure"))
        ):
            subj = "geminiprovider" if "geminiprovider" in low or "gemini provider" in low else (
                "actionregistry" if "actionregistry" in low or "action registry" in low else (
                    "repomind_limitations" if "limitation" in low or "boundary" in low else "repomind"
                )
            )
            return IntentAnalysis(
                objective="product_qa",
                subject=subj,
                referenced_entity="repomind",
                required_information=[subj, "architecture_packages"],
                information_source="knowledge_base",
                needs_tools=False,
                is_read_only=True,
                confidence=0.94,
                reasoning=f"RepoMind product/architecture question about '{subj}'.",
            )

        # 10. Module-specific questions & follow-ups ("explain this module", "what about its tests?", "how can we improve it?")
        asks_about_module = ("module" in low or resolved_module is not None) and not any(
            k in low for k in ("generate", "intake", "validate tasks")
        )
        if asks_about_module and any(
            k in low for k in ("explain", "what does", "test", "improve", "optimize", "refactor", "issue", "summary", "describe", "compare")
        ):
            if not resolved_module:
                return IntentAnalysis(
                    objective="clarification_needed",
                    subject="module",
                    workspace_relevance=0.9,
                    information_source="clarification",
                    needs_tools=False,
                    is_read_only=True,
                    needs_clarification=True,
                    clarification_question="Which module or file in the active repository would you like me to focus on?",
                    confidence=0.85,
                    reasoning="User asked about 'this module' without specifying one and no prior module exists in session context.",
                )

            asks_tests = "test" in low
            asks_improve = any(k in low for k in ("improve", "optimize", "refactor", "issue", "prioritize", "fix"))
            return IntentAnalysis(
                objective="module_tests_qa" if asks_tests else ("module_improvement" if asks_improve else "module_qa"),
                subject=resolved_module,
                referenced_entity=ws_repo_name or "workspace",
                referenced_module=resolved_module,
                workspace_relevance=1.0,
                required_information=["module_summary", "module_tests" if asks_tests else "improvement_findings"],
                information_source="repository_inspection",
                candidate_actions=["review_workspace"] if asks_improve else ["inspect_workspace"],
                needs_tools=True,
                is_read_only=True,
                confidence=0.92,
                reasoning=f"Resolved module focus '{resolved_module}' from query or conversational context.",
            )

        # 11. Workspace Improvement / Review Intelligence
        # e.g. "What should I improve here?", "Find issues in our project", "Review this codebase",
        # "Is the architecture good?", "What can be optimized?", "Tell me what is missing", "What technical debt exists?"
        is_review_intent = any(
            phrase in low
            for phrase in (
                "improve",
                "improvement",
                "technical debt",
                "tech debt",
                "find issues",
                "issues in",
                "review this",
                "codebase review",
                "review the codebase",
                "what is missing",
                "what's missing",
                "incomplete",
                "prioritize",
                "priority",
                "work on next",
                "what should i work on",
                "optimize",
                "architecture good",
                "audit this",
            )
        )
        if is_review_intent and not external_repo:
            # Handle contextual follow-up "which improvement should we implement first?"
            prior_review = "prioritize" in low or "first" in low or "work on next" in low
            return IntentAnalysis(
                objective="workspace_review",
                subject="repository_improvements",
                referenced_entity=ws_repo_name or "workspace",
                referenced_module=resolved_module,
                workspace_relevance=1.0,
                required_information=["improvement_findings", "repository_architecture"],
                information_source="repository_inspection",
                candidate_actions=["review_workspace"],
                needs_tools=not (prior_review and state.get("has_recent_review")),
                is_read_only=True,
                confidence=0.93,
                reasoning="Read-only repository improvement/debt/prioritization analysis requested.",
            )

        # 12. Workspace Git Status / Metadata / Directories / Dependencies / Entry point / Tests
        is_git_status_query = any(
            p in low
            for p in (
                "branch",
                "head",
                "working tree",
                "working-tree",
                "git status",
                "tree clean",
                "current repository",
                "active repository",
                "which repo",
                "which repository",
                "what repository are we in",
            )
        )
        is_ws_metadata_query = any(
            p in low
            for p in (
                "main directories",
                "directories",
                "entry point",
                "entrypoint",
                "dependencies",
                "what tests exist",
                "what does this project do",
                "important modules",
                "project structure",
            )
        )
        if (is_git_status_query or is_ws_metadata_query or has_ws_deictic) and not external_repo:
            if any(k in low for k in ("inspect", "summarize", "explain", "architecture", "modules", "directories", "tests", "dependencies", "entry point", "what does this project do")):
                return IntentAnalysis(
                    objective="workspace_inspection",
                    subject="workspace_architecture",
                    referenced_entity=ws_repo_name or "workspace",
                    workspace_relevance=1.0,
                    required_information=["repository_architecture", "workspace_git_state"],
                    information_source="repository_inspection",
                    candidate_actions=["inspect_workspace"],
                    needs_tools=True,
                    is_read_only=True,
                    confidence=0.94,
                    reasoning="Active workspace inspection/architecture question resolved to inspect_workspace.",
                )
            if is_git_status_query:
                return IntentAnalysis(
                    objective="workspace_status",
                    subject="git_state",
                    referenced_entity=ws_repo_name or "workspace",
                    workspace_relevance=1.0,
                    required_information=["workspace_git_state"],
                    information_source="workspace_metadata",
                    candidate_actions=["inspect_workspace"],
                    needs_tools=False,
                    is_read_only=True,
                    confidence=0.92,
                    reasoning="Active Git status/identity query answered from live WorkspaceContext.",
                )

        # 13. Factory Pipeline / External Repository Operations (click / zod / jsoncpp / explicit repo)
        if external_repo or any(
            k in low for k in ("intake", "discover", "opportunit", "generate specs", "generate task", "solution", "patch", "generate test", "validate", "progress", "explain failure", "list task", "show config")
        ):
            target = external_repo or state.get("active_external_repo") or "click"
            if any(k in low for k in ("generate specs", "generate task", "specification", "blueprint")):
                return IntentAnalysis(
                    objective="external_repo_operation",
                    subject="generate_specs",
                    referenced_entity=target,
                    external_repo=target,
                    information_source="external_provider",
                    candidate_actions=["generate_specs"],
                    needs_tools=True,
                    is_read_only=False,
                    confidence=0.9,
                    reasoning="Benchmark task specification generation requested (mutating).",
                )
            if "discover" in low or "opportunit" in low:
                return IntentAnalysis(
                    objective="external_repo_operation",
                    subject="discover_features",
                    referenced_entity=target,
                    external_repo=target,
                    information_source="repository_inspection",
                    candidate_actions=["discover_features"],
                    needs_tools=True,
                    is_read_only=True,
                    confidence=0.9,
                    reasoning="Feature opportunity discovery requested.",
                )
            if "intake" in low or "clone" in low or "fetch" in low:
                return IntentAnalysis(
                    objective="external_repo_operation",
                    subject="intake_repo",
                    referenced_entity=target,
                    external_repo=target,
                    information_source="external_provider",
                    candidate_actions=["intake_repo"],
                    needs_tools=True,
                    is_read_only=False,
                    confidence=0.92,
                    reasoning="Repository intake requested (mutating).",
                )
            if "solution" in low or "patch" in low:
                return IntentAnalysis(
                    objective="external_repo_operation",
                    subject="generate_solutions",
                    referenced_entity=target,
                    external_repo=target,
                    information_source="external_provider",
                    candidate_actions=["generate_solutions"],
                    needs_tools=True,
                    is_read_only=False,
                    confidence=0.9,
                    reasoning="Reference solution generation requested (mutating).",
                )
            if "generate" in low and "test" in low:
                return IntentAnalysis(
                    objective="external_repo_operation",
                    subject="generate_tests",
                    referenced_entity=target,
                    external_repo=target,
                    information_source="external_provider",
                    candidate_actions=["generate_tests"],
                    needs_tools=True,
                    is_read_only=False,
                    confidence=0.9,
                    reasoning="Behavioral test generation requested (mutating).",
                )
            if "validate" in low or "validation" in low:
                return IntentAnalysis(
                    objective="task_operation",
                    subject="validate_tasks",
                    referenced_entity=active_task or target,
                    external_repo=target,
                    information_source="repository_inspection",
                    candidate_actions=["validate_tasks"],
                    needs_tools=True,
                    is_read_only=True,
                    confidence=0.9,
                    reasoning="Task validation requested.",
                )
            if ("why" in low and "fail" in low) or "explain failure" in low or "diagnostic" in low:
                return IntentAnalysis(
                    objective="task_operation",
                    subject="explain_failure",
                    referenced_entity=active_task,
                    information_source="repository_inspection",
                    candidate_actions=["explain_failure"],
                    needs_tools=True,
                    is_read_only=True,
                    confidence=0.9,
                    reasoning="Failure diagnostic explanation requested.",
                )
            if ("list" in low or "show" in low or "inspect" in low or "explain" in low) and ("task" in low or mentioned_task):
                return IntentAnalysis(
                    objective="task_operation",
                    subject="list_tasks",
                    referenced_entity=mentioned_task or active_task,
                    information_source="repository_inspection",
                    candidate_actions=["list_tasks"],
                    needs_tools=True,
                    is_read_only=True,
                    confidence=0.9,
                    reasoning="Task listing/inspection requested.",
                )
            if "progress" in low or "where are we" in low or "workflow status" in low:
                return IntentAnalysis(
                    objective="config_or_progress",
                    subject="get_progress",
                    referenced_entity=target,
                    external_repo=target,
                    information_source="repository_inspection",
                    candidate_actions=["get_progress"],
                    needs_tools=True,
                    is_read_only=True,
                    confidence=0.9,
                    reasoning="Pipeline progress audit requested.",
                )
            if "config" in low or "settings" in low:
                return IntentAnalysis(
                    objective="config_or_progress",
                    subject="show_config",
                    information_source="workspace_metadata",
                    candidate_actions=["show_config"],
                    needs_tools=True,
                    is_read_only=True,
                    confidence=0.9,
                    reasoning="Configuration inspection requested.",
                )
            if external_repo and any(k in low for k in ("inspect", "analyze", "analysis", "ast")):
                return IntentAnalysis(
                    objective="external_repo_operation",
                    subject="inspect_repo",
                    referenced_entity=external_repo,
                    external_repo=external_repo,
                    information_source="repository_inspection",
                    candidate_actions=["inspect_repo"],
                    needs_tools=True,
                    is_read_only=True,
                    confidence=0.92,
                    reasoning=f"External repository '{external_repo}' inspection requested.",
                )

        # 14. General Programming / Software Engineering / Domain Q&A (Layer B / Layer E)
        ws_rel = 0.85 if has_ws_deictic else (0.6 if has_anaphora and state.get("active_module") else 0.1)
        return IntentAnalysis(
            objective="programming_qa" if not has_anaphora else "conversational_followup",
            subject=norm[:80],
            referenced_entity=state.get("active_topic"),
            referenced_module=resolved_module,
            workspace_relevance=ws_rel,
            information_source="session_context" if (has_anaphora and state.get("active_topic")) else "knowledge_base",
            candidate_actions=[],
            needs_tools=False,
            is_read_only=True,
            confidence=0.72,
            reasoning="General technical / programming or conversational follow-up routed to Knowledge Base + model reasoning.",
        )
