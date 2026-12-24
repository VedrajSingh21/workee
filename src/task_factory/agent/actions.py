"""
Deterministic Action Registry for Conversational Terminal Agent.
Maps conversational agent requests to underlying factory core services.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from task_factory.analyzers import ClickAnalyzer, write_analysis_result_atomic
from task_factory.config import TaskFactoryConfig, load_config
from task_factory.discovery import DiscoveryEngine, write_discovery_report_atomic
from task_factory.errors import TaskFactoryError
from task_factory.feature_tests import (
    FeatureTestGenerator,
    FeatureTestValidator,
    serialize_generation_report,
)
from task_factory.intake import RepositoryIntakeService
from task_factory.models import validate_commit_sha
from task_factory.registry import get_approved_repository
from task_factory.solutions import (
    ReferenceSolutionEngine,
    write_solution_bundle_atomic,
    write_solution_report_atomic,
)
from task_factory.specification import (
    TaskSpecificationEngine,
    write_task_specification_report_atomic,
)
from task_factory.validation import QualityValidationEngine, write_validation_report_atomic

from .progress import evaluate_pipeline_progress
from .providers import ToolDefinition


class ActionExecutionError(TaskFactoryError):
    """Raised when an action execution fails or receives invalid arguments."""


@dataclass
class ActionResult:
    """Standardized result of an executed agent action."""
    action_name: str
    success: bool
    summary: str
    data: Dict[str, Any]
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action_name": self.action_name,
            "success": self.success,
            "summary": self.summary,
            "data": self.data,
            "error": self.error,
        }


MAX_ARG_STRING_LENGTH = 4096
MAX_ARG_PAYLOAD_BYTES = 16384


class ActionRegistry:
    """
    Central registry of deterministic actions that can be called by the conversational agent.
    Never executes arbitrary commands. Enforces confirmation policy on mutations.
    """

    def __init__(self, config: Optional[TaskFactoryConfig] = None, *, project_root: Optional[Path] = None, remote_read_only: bool = False,
                 specialist_provider: str = "mock", specialist_key: Optional[str] = None,
                 specialist_model: Optional[str] = None):
        self.config = config or load_config()
        self.project_root = project_root.resolve() if project_root is not None else None
        self.remote_read_only = remote_read_only
        self.specialist_provider = specialist_provider
        self.specialist_key = specialist_key
        self.specialist_model = specialist_model
        self._improvement_plans: Dict[str, Any] = {}

    def get_tool_definitions(self) -> List[ToolDefinition]:
        """Returns tool schema definitions for the model provider."""
        return [
            ToolDefinition(
                name="intake_repo",
                description="Clones or fetches an approved repository at an immutable Git commit SHA into the workspace intake directory.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "repo_id": {"type": "string", "description": "Approved repository ID (e.g. 'click', 'jsoncpp', 'zod'; defaults to config default_repo)"},
                        "commit_sha": {"type": "string", "description": "Exact 40-character hexadecimal Git commit SHA (defaults to pinned_commits)"},
                    },
                },
            ),
            ToolDefinition(
                name="inspect_repo",
                description="Inspects repository AST, modules, classes, and public API symbols without mutating files.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "repo_id": {"type": "string", "description": "Repository ID (e.g. 'click', or current workspace repository; defaults to active repo)"},
                        "commit_sha": {"type": "string", "description": "40-character hexadecimal Git commit SHA"},
                    },
                    "required": ["repo_id"],
                },
            ),
            ToolDefinition(
                name="inspect_workspace",
                description="Inspects the current workspace or repository structure, git state, entry points, dependencies, source modules, and tests without modifying any files.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Optional custom workspace path (defaults to current workspace root)"},
                        "module": {"type": "string", "description": "Optional specific module name or relative file path to inspect in detail"},
                        "detail_level": {"type": "string", "description": "Detail level ('summary' or 'detailed')"},
                    },
                },
            ),
            ToolDefinition(
                name="review_workspace",
                description="Performs a read-only, evidence-grounded improvement and technical-debt review of the active workspace repository.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Optional custom workspace path"},
                        "module": {"type": "string", "description": "Optional specific module to review"},
                    },
                },
            ),
            ToolDefinition(
                name="query_knowledge",
                description="Searches RepoMind's layered local knowledge base for verified product, engineering, or repository facts.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query string"},
                        "layer": {"type": "string", "description": "Optional layer filter (product, engineering, repository, domain, user_retained)"},
                    },
                    "required": ["query"],
                },
            ),
            ToolDefinition(
                name="discover_features",
                description="Discovers capability gaps and feature opportunities against the clean baseline checkout.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "repo_id": {"type": "string", "description": "Approved repository ID (e.g. 'click')"},
                        "commit_sha": {"type": "string", "description": "40-character hexadecimal Git commit SHA"},
                    },
                    "required": ["repo_id"],
                },
            ),
            ToolDefinition(
                name="generate_specs",
                description="Generates structured coding task specifications from accepted discovery opportunities.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "repo_id": {"type": "string", "description": "Approved repository ID (e.g. 'click')"},
                        "commit_sha": {"type": "string", "description": "40-character hexadecimal Git commit SHA"},
                        "overwrite": {"type": "boolean", "description": "Allow overwriting existing specifications"},
                    },
                    "required": ["repo_id"],
                },
            ),
            ToolDefinition(
                name="generate_solutions",
                description="Generates minimal, surgical reference implementation patches from validated task specifications.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "repo_id": {"type": "string", "description": "Approved repository ID (e.g. 'click')"},
                        "commit_sha": {"type": "string", "description": "40-character hexadecimal Git commit SHA"},
                        "overwrite": {"type": "boolean", "description": "Allow overwriting existing solution bundles"},
                    },
                    "required": ["repo_id"],
                },
            ),
            ToolDefinition(
                name="generate_tests",
                description="Generates independent behavioral test suites for validated task specifications.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "repo_id": {"type": "string", "description": "Approved repository ID (e.g. 'click')"},
                        "commit_sha": {"type": "string", "description": "40-character hexadecimal Git commit SHA"},
                        "overwrite": {"type": "boolean", "description": "Allow overwriting existing feature tests"},
                    },
                    "required": ["repo_id"],
                },
            ),
            ToolDefinition(
                name="validate_tasks",
                description="Executes unified quality gates G0–G6 across benchmark tasks.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "task_filter": {"type": "string", "description": "Optional specific task ID or directory to validate"},
                        "fast_baseline": {"type": "boolean", "description": "Run diagnostic fast baseline subset (cannot produce PASS)"},
                        "repo_id": {"type": "string", "description": "Optional repository identifier to isolate validation report"},
                        "commit_sha": {"type": "string", "description": "Optional target commit SHA to isolate validation report"},
                        "overwrite": {"type": "boolean", "description": "Allow overwriting existing validation_report.json files"},
                    },
                },
            ),
            ToolDefinition(
                name="explain_failure",
                description="Analyzes the latest validation report and explains why a specific task failed validation.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "task_name": {"type": "string", "description": "Task name or directory to explain"},
                    },
                },
            ),
            ToolDefinition(
                name="list_tasks",
                description="Lists packaged benchmark tasks, or provides detailed inspection for a specific task.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "tasks_dir": {"type": "string", "description": "Optional custom tasks directory path"},
                        "task_name": {"type": "string", "description": "Optional specific task ID or name to inspect in detail"},
                    },
                },
            ),
            ToolDefinition(
                name="show_config",
                description="Shows the active configuration and directory settings.",
                parameters_schema={"type": "object", "properties": {}},
            ),
            ToolDefinition(
                name="quality_check",
                description=(
                    "Runs report-only code quality, unusual-file/hygiene, and Python AST bug/security analysis "
                    "on a local project folder or a public https://github.com/<owner>/<repo> URL (never modifies files)."
                ),
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "target": {
                            "type": "string",
                            "description": "Local folder path (default '.') or https://github.com/<owner>/<repo> URL",
                        },
                    },
                },
            ),
            ToolDefinition(
                name="scan_project",
                description="Scans a local project directory and returns a structured inventory of languages, manifests, dependencies, and entry points.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local folder path (default '.')"},
                    },
                },
            ),
            ToolDefinition(
                name="explain_project",
                description="Scans a local project directory and produces an evidence-backed explanation of its purpose, stack, architecture, and execution flow.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local folder path (default '.')"},
                    },
                },
            ),
            ToolDefinition(
                name="generate_local_tests",
                description="Generates pytest unit, contract, and negative test cases for a local Python project and optionally runs them in an isolated sandbox.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local folder path (default '.')"},
                        "run_tests": {"type": "boolean", "description": "Run generated tests with pytest (default true)"},
                        "write": {"type": "boolean", "description": "Write test files to disk (default false; requires confirmation)"},
                    },
                },
            ),
            ToolDefinition(
                name="gap_and_feature_analysis",
                description="Runs technical gap analysis and real-world feature discovery on a local project or https://github.com/<owner>/<repo> URL.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local folder path (default '.') or GitHub URL"},
                    },
                },
            ),
            ToolDefinition(
                name="simulate_audience",
                description="Simulates target user personas to evaluate UX, confusing workflows, and adoption barriers (always labeled [SIMULATED]).",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "target": {"type": "string", "description": "Local folder path (default '.') or GitHub URL"},
                    },
                },
            ),
            ToolDefinition(
                name="team_audit",
                description="Run Architect, Security & Quality, Test Engineer and Product & Gap agents once on a local project or public GitHub URL; read-only with no tests executed.",
                parameters_schema={"type":"object","properties":{"target":{"type":"string","description":"Selected local project path or GitHub URL"}}},
            ),
            ToolDefinition(
                name="plan_improvement",
                description="AI CTO creates a read-only exact local improvement plan from team evidence; no files executed or written. Returns plan_id and file diffs.",
                parameters_schema={"type":"object","properties":{"target":{"type":"string"},"max_changes":{"type":"integer"}}},
            ),
            ToolDefinition(
                name="stage_project_change",
                description="Create an INFERRED proposed code edit or new file in memory, based on a prior local CTO plan_id. Use original exact snippet for existing file; omit original to propose a new file only. Does not write. Returns new plan_id for explicit exact review.",
                parameters_schema={"type":"object","properties":{"plan_id":{"type":"string"},"path":{"type":"string"},"original":{"type":"string"},"replacement":{"type":"string"}},"required":["plan_id","path","replacement"]},
            ),
            ToolDefinition(
                name="apply_improvement",
                description="Apply a previously previewed local CTO plan by exact plan_id, only following explicit user review and confirmation. Optional trusted local pytest verification rolls back failed planned changes.",
                parameters_schema={"type":"object","properties":{"plan_id":{"type":"string"},"run_tests":{"type":"boolean"}},"required":["plan_id"]},
            ),
            ToolDefinition(
                name="get_progress",
                description="Audits real workspace artifacts and evaluates pipeline progress truthfully across all factory stages.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "repo_id": {
                            "type": "string",
                            "description": "Target repository identifier (optional; defaults to active repo)",
                        },
                        "commit_sha": {
                            "type": "string",
                            "description": "Target commit SHA (optional; defaults to pinned commit)",
                        },
                    },
                },
            ),
            ToolDefinition(
                name="read_project_file",
                description="Read a bounded line range from a source file inside the permitted workspace (never reads secrets).",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Relative or workspace-confined file path"},
                        "start_line": {"type": "integer", "description": "1-indexed start line (default: 1)"},
                        "end_line": {"type": "integer", "description": "1-indexed end line (default: 150)"},
                    },
                    "required": ["path"],
                },
            ),
            ToolDefinition(
                name="apply_edit",
                description="Apply a surgical text replacement to a file inside the permitted workspace (requires [y/N] confirmation).",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Relative or workspace-confined file path"},
                        "target": {"type": "string", "description": "Exact existing snippet to replace"},
                        "replacement": {"type": "string", "description": "Replacement code snippet"},
                    },
                    "required": ["path", "target", "replacement"],
                },
            ),
            ToolDefinition(
                name="run_project_tests",
                description="Run pytest inside the permitted workspace (shell=False, bounded timeout) and return real pass/fail output.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Project root path (default: '.')"},
                        "test_target": {"type": "string", "description": "Optional specific test file/node relative to project root"},
                    },
                },
            ),
        ]

    def _validation_report_targets(self, args: Dict[str, Any]) -> tuple[Path, Path]:
        """Returns global and isolated validation_report.json target paths."""
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        output_file = (self.config.workspace_root / "validation" / "validation_report.json").resolve()
        isolated_file = (self.config.workspace_root / "validation" / repo_id / commit_sha / "validation_report.json").resolve()
        return output_file, isolated_file

    def has_existing_validation_report(self, args: Optional[Dict[str, Any]] = None) -> bool:
        """Returns True if any target validation_report.json already exists on disk."""
        try:
            output_file, isolated_file = self._validation_report_targets(args or {})
            return output_file.exists() or isolated_file.exists()
        except Exception:
            fallback_output = (self.config.workspace_root / "validation" / "validation_report.json").resolve()
            return fallback_output.exists()

    def requires_confirmation(self, action_name: str, arguments: Optional[Dict[str, Any]] = None) -> bool:
        """Determines if an action modifies state and requires explicit confirmation."""
        if action_name in (
            "intake_repo",
            "generate_specs",
            "generate_solutions",
            "generate_tests",
            "apply_edit",
            "run_project_tests",
            "apply_improvement",
        ):
            return True
        if action_name == "generate_local_tests":
            return isinstance(arguments, dict) and bool(arguments.get("write", False) or arguments.get("run_tests", False))
        if action_name == "validate_tasks":
            if isinstance(arguments, dict) and bool(arguments.get("overwrite", False)):
                return True
            return self.has_existing_validation_report(arguments)
        return False

    def confirmation_prompt(self, action_name: str, arguments: Dict[str, Any]) -> str:
        if action_name == "apply_improvement":
            from task_factory.intelligence.improve import format_improvement_report
            report = self._improvement_plans.get(str(arguments.get("plan_id", "")))
            if report is None:
                return "No cached plan; this action will be rejected. [y/N]: "
            return format_improvement_report(report) + ("\nExecute local project pytest after edits?" if arguments.get("run_tests") else "\nApply exact shown changes (static checks only)?") + " [y/N]: "
        return f"Action '{action_name}' will modify factory state with arguments: {arguments}. Proceed? [y/N]: "

    def execute_action(self, action_name: str, arguments: Dict[str, Any], *, user_confirmed: bool = False) -> ActionResult:
        """Executes the requested action deterministically using core factory engines."""
        tool_defs = {t.name: t for t in self.get_tool_definitions()}
        if action_name not in tool_defs:
            return ActionResult(
                action_name=action_name,
                success=False,
                summary=f"Unknown action: {action_name}",
                data={},
                error=f"Action '{action_name}' is not registered in ActionRegistry.",
            )

        if not isinstance(arguments, dict):
            return ActionResult(
                action_name=action_name,
                success=False,
                summary=f"Invalid arguments for {action_name}: arguments must be a dictionary/mapping.",
                data={},
                error="Action arguments must be a JSON object / dictionary.",
            )

        schema = tool_defs[action_name].parameters_schema
        validation_error = self._validate_arguments_against_schema(schema, arguments)
        if validation_error:
            return ActionResult(
                action_name=action_name,
                success=False,
                summary=f"Schema validation failed for {action_name}: {validation_error}",
                data={},
                error=validation_error,
            )

        if action_name == "apply_improvement" and not user_confirmed:
            return ActionResult(action_name=action_name, success=False, summary="Exact improvement requires explicit interactive user confirmation.", data={}, error="Confirmation required.")
        handler = getattr(self, f"_action_{action_name}", None)
        if not handler:
            return ActionResult(
                action_name=action_name,
                success=False,
                summary=f"Handler missing for registered action: {action_name}",
                data={},
                error=f"No internal handler registered for action '{action_name}'.",
            )

        try:
            return handler(arguments)
        except TaskFactoryError as exc:
            return ActionResult(
                action_name=action_name,
                success=False,
                summary=f"Factory error executing {action_name}: {exc}",
                data={},
                error=str(exc),
            )
        except Exception as exc:
            return ActionResult(
                action_name=action_name,
                success=False,
                summary=f"Unexpected error executing {action_name}: {exc}",
                data={},
                error=str(exc),
            )

    def _validate_arguments_against_schema(self, schema: Dict[str, Any], arguments: Dict[str, Any]) -> Optional[str]:
        """Validates arguments against required keys, unexpected keys, bounded payload sizes, and types."""
        # 1. Total payload size check
        try:
            payload_str = json.dumps(arguments)
            if len(payload_str.encode("utf-8")) > MAX_ARG_PAYLOAD_BYTES:
                return (
                    f"Total argument payload size ({len(payload_str.encode('utf-8'))} bytes) "
                    f"exceeds maximum allowed limit of {MAX_ARG_PAYLOAD_BYTES} bytes."
                )
        except Exception as exc:
            return f"Failed to serialize arguments for size validation: {exc}"

        required = schema.get("required", [])
        for req in required:
            if req not in arguments:
                return f"Missing required argument: '{req}'"

        properties = schema.get("properties", {})
        unexpected = set(arguments.keys()) - set(properties.keys())
        if unexpected:
            return f"Unexpected argument(s) for action: {', '.join(sorted(unexpected))}"

        for key, val in arguments.items():
            expected_type = properties[key].get("type")
            if expected_type == "string":
                if not isinstance(val, str):
                    return f"Argument '{key}' must be a string, got {type(val).__name__}"
                if len(val) > MAX_ARG_STRING_LENGTH:
                    return (
                        f"Argument '{key}' length ({len(val)} chars) "
                        f"exceeds maximum allowed length of {MAX_ARG_STRING_LENGTH} characters."
                    )
            elif expected_type == "boolean" and not isinstance(val, bool):
                return f"Argument '{key}' must be a boolean, got {type(val).__name__}"
            elif expected_type == "integer" and (not isinstance(val, int) or isinstance(val, bool)):
                return f"Argument '{key}' must be an integer, got {type(val).__name__}"
            elif expected_type == "number" and (not isinstance(val, (int, float)) or isinstance(val, bool)):
                return f"Argument '{key}' must be a number, got {type(val).__name__}"

        return None

    # -------------------------------------------------------------------------
    # Action Implementations
    # -------------------------------------------------------------------------

    def _resolve_repo_and_sha(self, args: Dict[str, Any]) -> tuple[str, str]:
        repo_id = args.get("repo_id") or self.config.default_repo
        commit_target = args.get("commit_sha") or self.config.pinned_commits.get(repo_id)
        if not commit_target:
            raise ActionExecutionError(
                f"No commit specified and no pinned commit configured for repository '{repo_id}'."
            )
        validated_sha = validate_commit_sha(commit_target)
        return repo_id, validated_sha

    def _action_intake_repo(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        repo_def = get_approved_repository(repo_id)

        workspace_dir = self.config.intake_dir.resolve()
        service = RepositoryIntakeService(
            base_workspace_dir=workspace_dir,
            repo_root=self.config.workspace_root.parent.resolve(),
        )
        res = service.intake(
            repo_id=repo_def.id,
            commit_sha=commit_sha,
            timeout=self.config.timeout_seconds,
        )

        summary = (
            f"Repository '{repo_def.id}' ({repo_def.owner_name}) successfully taken in at commit {commit_sha[:8]} "
            f"(detached HEAD: {res.provenance.detached_head}, git: {res.provenance.git_version}). "
            f"Checkout: {res.checkout_dir}, Provenance: {res.provenance_file}."
        )
        return ActionResult(
            action_name="intake_repo",
            success=True,
            summary=summary,
            data={
                "repo_id": repo_def.id,
                "repository_id": repo_def.id,
                "commit_sha": res.commit_sha,
                "checkout_path": str(res.checkout_dir),
                "provenance_file": str(res.provenance_file),
                "status": res.provenance.intake_status,
                "intake_status": res.provenance.intake_status,
                "detached_head": res.provenance.detached_head,
            },
        )

    def _resolve_permitted_workspace_path(self, custom_path: Optional[str]) -> Path:
        """
        Resolves an optional workspace path while enforcing strict confinement to the
        active workspace root or its active Git repository root. Rejects '..' traversal,
        external absolute paths, and symlinks resolving outside permitted boundaries.
        """
        if self.remote_read_only:
            raise ActionExecutionError("A GitHub-target CTO session is read-only. Open an explicitly selected local project to use local tools.")
        ws_base = self.project_root or self.config.workspace_root.resolve()
        if not custom_path:
            return ws_base

        raw_str = str(custom_path).strip()
        if not raw_str:
            return ws_base

        if "\x00" in raw_str:
            raise ActionExecutionError("Invalid workspace path: contains null byte.")

        # Never expand an explicit capability to arbitrary ancestor directories
        # (e.g. a host /tmp with a .git marker). A selected local CTO project
        # is its own boundary; legacy default workspace may use its launch repo.
        permitted_roots = [ws_base]
        if self.project_root is None and ws_base == (Path.cwd() / "workspace").resolve():
            launch_root = Path.cwd().resolve()
            if (launch_root / ".git").exists():
                permitted_roots.append(launch_root)

        def _is_within_permitted(candidate: Path) -> bool:
            for root in permitted_roots:
                try:
                    candidate.relative_to(root)
                    return True
                except ValueError:
                    continue
            return False

        raw_path = Path(raw_str)
        candidate_unvalidated = raw_path if raw_path.is_absolute() else (ws_base / raw_path)

        # Resolve symlinks and '..' segments and enforce boundary BEFORE existence checks
        resolved_target = candidate_unvalidated.resolve(strict=False)
        if not _is_within_permitted(resolved_target):
            raise ActionExecutionError(
                f"Access denied: path '{custom_path}' resolves outside the permitted workspace boundary ({ws_base})."
            )

        # Also inspect path prefixes for any symlink component resolving outside permitted boundaries
        curr_check = candidate_unvalidated
        for ancestor in (curr_check, *curr_check.parents):
            if ancestor in permitted_roots:
                break
            if ancestor.is_symlink() and not _is_within_permitted(ancestor.resolve(strict=False)):
                raise ActionExecutionError(
                    f"Access denied: symlink path '{custom_path}' escapes the permitted workspace boundary ({ws_base})."
                )

        if not resolved_target.exists():
            raise ActionExecutionError(f"Workspace path does not exist: {resolved_target}")

        return resolved_target

    def _action_inspect_workspace(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.agent.repo_intelligence import get_or_build_repository_index
        from task_factory.agent.workspace import inspect_workspace_architecture

        ws_root = self._resolve_permitted_workspace_path(args.get("path"))

        data = inspect_workspace_architecture(workspace_root=ws_root)
        target_mod = args.get("module")
        if target_mod:
            idx = get_or_build_repository_index(workspace_root=ws_root)
            mod_summary = idx.find_module(str(target_mod))
            if mod_summary is None:
                return ActionResult(
                    action_name="inspect_workspace",
                    success=False,
                    summary=f"Module '{target_mod}' was not found in repository '{idx.repo_name}'.",
                    data={"available_modules": [m.rel_path for m in idx.modules[:20]]},
                    error=f"Module '{target_mod}' not found.",
                )
            related_tests = idx.find_related_tests(mod_summary)
            data["module_detail"] = mod_summary.to_dict()
            data["module_related_tests"] = related_tests
            summary = (
                f"Module '{mod_summary.rel_path}' ({mod_summary.lines} lines): "
                f"{len(mod_summary.classes)} classes ({', '.join(mod_summary.classes[:5]) or 'none'}), "
                f"{len(mod_summary.functions)} functions; {len(related_tests)} matching test file(s)."
            )
            return ActionResult(action_name="inspect_workspace", success=True, summary=summary, data=data)

        summary = data.get("summary", "Workspace inspected.")
        return ActionResult(
            action_name="inspect_workspace",
            success=True,
            summary=summary,
            data=data,
        )

    def _action_review_workspace(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.agent.repo_intelligence import analyze_repository_improvements, get_or_build_repository_index

        ws_root = self._resolve_permitted_workspace_path(args.get("path"))

        idx = get_or_build_repository_index(workspace_root=ws_root)
        review = analyze_repository_improvements(idx)
        target_mod = args.get("module")
        if target_mod:
            mod_summary = idx.find_module(str(target_mod))
            if mod_summary is None:
                return ActionResult(
                    action_name="review_workspace",
                    success=False,
                    summary=f"Module '{target_mod}' not found in '{idx.repo_name}'.",
                    data={},
                    error=f"Module '{target_mod}' not found.",
                )
            related_tests = idx.find_related_tests(mod_summary)
            mod_findings = [
                f for f in review["findings"]
                if mod_summary.rel_path in f["location"] or mod_summary.rel_path in f["evidence"]
            ]
            review["focused_module"] = mod_summary.to_dict()
            review["focused_module_tests"] = related_tests
            review["focused_findings"] = mod_findings
            summary = (
                f"Read-only review of module '{mod_summary.rel_path}' ({mod_summary.lines} lines): "
                f"{len(mod_findings)} targeted finding(s), {len(related_tests)} matching test file(s)."
            )
            return ActionResult(action_name="review_workspace", success=True, summary=summary, data=review)

        return ActionResult(
            action_name="review_workspace",
            success=True,
            summary=review["summary"],
            data=review,
        )

    def _action_query_knowledge(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.agent.knowledge import get_knowledge_base
        from task_factory.agent.knowledge_models import KnowledgeLayer
        from task_factory.agent.retrieval import ContextRetriever
        from task_factory.agent.workspace import detect_workspace

        query = str(args.get("query", "")).strip()
        if not query:
            raise ActionExecutionError("Query string cannot be empty.")

        layer_arg = args.get("layer")
        layer_enum: Optional[KnowledgeLayer] = None
        if layer_arg:
            try:
                layer_enum = KnowledgeLayer(str(layer_arg).strip().lower())
            except ValueError as exc:
                raise ActionExecutionError(f"Invalid knowledge layer '{layer_arg}'.") from exc

        kb = get_knowledge_base()
        retriever = ContextRetriever(knowledge_base=kb, workspace_context=detect_workspace(self.config.workspace_root))
        result = retriever.retrieve(query=query, layer_filter=layer_enum)
        entries_out = [e.to_dict() for e in result.diagnostics.selected_entries]
        summary = f"Retrieved {len(entries_out)} knowledge record(s) (confidence: {result.diagnostics.retrieval_confidence})."
        return ActionResult(
            action_name="query_knowledge",
            success=True,
            summary=summary,
            data={
                "entries": entries_out,
                "context_text": result.context_text,
                "diagnostics": result.diagnostics.to_dict(),
            },
        )

    def _action_inspect_repo(self, args: Dict[str, Any]) -> ActionResult:
        repo_id = args.get("repo_id") or self.config.default_repo
        commit_sha = args.get("commit_sha") or self.config.pinned_commits.get(repo_id, "")

        # Check if repo_id refers to the active workspace repository
        from task_factory.agent.workspace import detect_workspace, inspect_workspace_architecture
        ws = detect_workspace(self.config.workspace_root)
        if repo_id.lower() in ("current", "workspace", "local", ws.repo_name.lower()):
            ws_data = inspect_workspace_architecture(self.config.workspace_root)
            return ActionResult(
                action_name="inspect_repo",
                success=True,
                summary=f"Active workspace repository '{ws.repo_name}' inspected: {ws_data.get('summary', '')}",
                data=ws_data,
            )

        try:
            repo_def = get_approved_repository(repo_id)
        except Exception as exc:
            raise ActionExecutionError(f"Repository '{repo_id}' is not an approved intake repository nor the active workspace repository.") from exc

        if repo_def.id != "click":
            raise ActionExecutionError(f"Inspection for '{repo_def.id}' is not yet implemented.")

        checkout_dir = self.config.intake_dir / repo_def.id
        if not checkout_dir.is_dir():
            raise ActionExecutionError(
                f"Checkout directory not found at {checkout_dir}. Please run intake first."
            )

        analyzer = ClickAnalyzer()
        res = analyzer.analyze(checkout_dir=checkout_dir, repo_id=repo_def.id, commit_sha=commit_sha)

        # Atomically write verified deliverable to workspace
        output_path = (self.config.workspace_root / "analysis" / repo_def.id / commit_sha / "analysis.json").resolve()
        write_analysis_result_atomic(output_path, res)

        summary = (
            f"Repository '{repo_id}' at {commit_sha[:8]} inspected: "
            f"{res.summary['total_modules']} modules, {res.summary['public_symbols_count']} public symbols, "
            f"{res.summary['extension_points_count']} extension points."
        )
        return ActionResult(action_name="inspect_repo", success=True, summary=summary, data=res.to_dict())

    def _action_discover_features(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        repo_def = get_approved_repository(repo_id)
        if repo_def.id != "click":
            raise ActionExecutionError(f"Feature discovery for '{repo_def.id}' is not yet implemented.")

        checkout_dir = self.config.intake_dir / repo_def.id
        if not checkout_dir.is_dir():
            raise ActionExecutionError(f"Checkout not found at {checkout_dir}. Run intake first.")

        analyzer = ClickAnalyzer()
        analysis_result = analyzer.analyze(checkout_dir=checkout_dir, repo_id=repo_def.id, commit_sha=commit_sha)

        engine = DiscoveryEngine(checkout_dir=checkout_dir)
        report = engine.discover(analysis_result)

        # Atomically write verified deliverable to workspace
        output_path = (self.config.workspace_root / "discovery" / repo_def.id / commit_sha / "opportunities.json").resolve()
        write_discovery_report_atomic(output_path, report, overwrite=True)

        accepted_count = report.counts_by_status.get("ACCEPTED", 0)
        summary = (
            f"Discovery completed for '{repo_id}': {accepted_count} accepted opportunities "
            f"out of {report.total_hypotheses_evaluated} evaluated."
        )
        return ActionResult(action_name="discover_features", success=True, summary=summary, data=report.to_dict())

    def _action_generate_specs(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        repo_def = get_approved_repository(repo_id)
        if repo_def.id != "click":
            raise ActionExecutionError(f"Task specification generator for '{repo_def.id}' is not yet implemented.")

        checkout_dir = self.config.intake_dir / repo_def.id
        discovery_path = self.config.workspace_root / "discovery" / repo_def.id / commit_sha / "opportunities.json"

        if not discovery_path.is_file():
            # Run discovery on the fly if needed
            self._action_discover_features(args)

        intake_service = RepositoryIntakeService(base_workspace_dir=self.config.intake_dir)
        engine = TaskSpecificationEngine(checkout_dir=checkout_dir, intake_service=intake_service)
        report = engine.generate_from_report(
            report_input=discovery_path,
            expected_repo_id=repo_def.id,
            expected_commit_sha=commit_sha,
        )

        output_path = (self.config.workspace_root / "task_specs" / repo_def.id / commit_sha / "task_specs.json").resolve()
        write_task_specification_report_atomic(output_path, report, overwrite=True)

        summary = f"Generated {report.specifications_generated_count} task specifications saved to {output_path}."
        return ActionResult(action_name="generate_specs", success=True, summary=summary, data=report.to_dict())

    def _action_generate_solutions(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        repo_def = get_approved_repository(repo_id)
        if repo_def.id != "click":
            raise ActionExecutionError(f"Reference solution generator for '{repo_def.id}' is not yet implemented.")

        checkout_dir = self.config.intake_dir / repo_def.id
        spec_path = self.config.workspace_root / "task_specs" / repo_def.id / commit_sha / "task_specs.json"

        if not spec_path.is_file():
            raise ActionExecutionError(f"Task specification file not found at {spec_path}. Run generate_specs first.")

        spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
        intake_service = RepositoryIntakeService(base_workspace_dir=self.config.intake_dir)
        engine = ReferenceSolutionEngine(intake_service=intake_service)

        report, patches = engine.generate_solutions(
            spec_report=spec_data,
            checkout_dir=checkout_dir,
            expected_repo_id=repo_def.id,
            expected_commit_sha=commit_sha,
        )

        output_dir = (self.config.workspace_root / "solutions" / repo_def.id / commit_sha).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        val_map = {v.task_id: v for v in report.validation_results}
        for solution in report.solutions:
            task_dir = output_dir / solution.task_id
            patch_content = patches[solution.task_id]
            validation = val_map.get(solution.task_id)
            if validation is None:
                raise ActionExecutionError(
                    f"Missing validation result for generated solution '{solution.task_id}'."
                )
            write_solution_bundle_atomic(
                task_dir=task_dir,
                patch_content=patch_content,
                solution=solution,
                validation=validation,
                overwrite=True,
            )
        write_solution_report_atomic(
            target_path=output_dir / "solutions_report.json",
            report=report,
            overwrite=True,
        )

        summary = (
            f"Generated {report.solutions_generated_count} reference solutions "
            f"({report.solutions_validated_count} validated cleanly)."
        )
        return ActionResult(action_name="generate_solutions", success=True, summary=summary, data=report.to_dict())

    def _action_generate_tests(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        repo_def = get_approved_repository(repo_id)
        if repo_def.id != "click":
            raise ActionExecutionError(f"Feature test generator for '{repo_def.id}' is not yet implemented.")

        spec_path = self.config.workspace_root / "task_specs" / repo_def.id / commit_sha / "task_specs.json"

        if not spec_path.is_file():
            raise ActionExecutionError(f"Task specification file not found at {spec_path}. Run generate_specs first.")

        from task_factory.specification.models import TaskSpecification
        spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
        specs = [TaskSpecification.from_dict(s) for s in spec_data.get("specifications", [])]

        generator = FeatureTestGenerator(workspace_root=self.config.workspace_root)
        validator = FeatureTestValidator()
        suites = []
        for s in specs:
            suite = generator.generate_suite_for_specification(s)
            issues = validator.validate_suite(suite, s)
            if issues:
                raise ActionExecutionError(f"Validation failed for suite '{suite.task_id}': {'; '.join(issues)}")
            suites.append(suite)

        output_dir = (self.config.workspace_root / "feature_tests" / repo_def.id / commit_sha).resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        serialize_generation_report(
            suites=suites,
            repository=repo_def.id,
            base_commit=commit_sha,
            output_path=output_dir / "generation_report.json",
        )

        summary = f"Generated {len(suites)} feature test suites covering {sum(len(s.cases) for s in suites)} test cases."
        return ActionResult(action_name="generate_tests", success=True, summary=summary, data={"suites": [s.to_dict() for s in suites]})

    def _action_validate_tasks(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        task_filter = args.get("task_filter")
        fast_baseline = args.get("fast_baseline", False)
        allow_overwrite = bool(args.get("overwrite", False))

        output_file, isolated_file = self._validation_report_targets(args)
        existing_reports = [p for p in (output_file, isolated_file) if p.exists()]
        if existing_reports and not allow_overwrite:
            existing_str = ", ".join(str(p) for p in existing_reports)
            raise ActionExecutionError(
                f"Refusing to overwrite existing validation report(s) ({existing_str}) without explicit confirmation or overwrite=True."
            )

        engine = QualityValidationEngine(
            workspace_root=self.config.workspace_root,
            tasks_dir=self.config.tasks_dir,
            intake_dir=self.config.intake_dir / repo_id,
            python_bin=self.config.python_bin,
            timeout_seconds=self.config.timeout_seconds,
            repo_id=repo_id,
            commit_sha=commit_sha,
        )

        report = engine.validate_all(
            task_filter=task_filter,
            options={"fast_baseline": fast_baseline},
        )

        # 1. Write backward-compatible global validation report
        write_validation_report_atomic(output_file, report, overwrite=allow_overwrite)

        # 2. Write isolated per-repository and per-commit validation report
        write_validation_report_atomic(isolated_file, report, overwrite=allow_overwrite)

        status = report.summary.get("overall_status", "UNKNOWN")
        passed = report.summary.get("passed_tasks_count", 0)
        total = report.summary.get("total_tasks_evaluated", 0)
        summary = f"Validation completed: {status} ({passed}/{total} tasks passed)."

        return ActionResult(action_name="validate_tasks", success=(status == "ALL_PASSED"), summary=summary, data=report.to_dict())

    def _action_get_progress(self, args: Dict[str, Any]) -> ActionResult:
        repo_id = args.get("repo_id") or self.config.default_repo
        commit_sha = args.get("commit_sha") or self.config.pinned_commits.get(repo_id, "")
        report = evaluate_pipeline_progress(self.config, repo_id=repo_id, commit_sha=commit_sha)
        return ActionResult(
            action_name="get_progress",
            success=True,
            summary=report.format_text(),
            data=report.to_dict(),
        )

    def _action_explain_failure(self, args: Dict[str, Any]) -> ActionResult:
        report_path = self.config.workspace_root / "validation" / "validation_report.json"
        if not report_path.is_file():
            return ActionResult(
                action_name="explain_failure",
                success=False,
                summary="No validation report found. Please run task-factory validate first.",
                data={},
            )

        data = json.loads(report_path.read_text(encoding="utf-8"))
        target_task = args.get("task_name")
        failures = []

        for task_res in data.get("task_results", []):
            m = task_res.get("task_manifest", {})
            t_id = m.get("task_id", "")
            t_name = m.get("task_name", "")

            if target_task and target_task not in (t_id, t_name):
                continue

            for gid, gr in task_res.get("gate_results", {}).items():
                if gr.get("state") in ("FAIL", "BLOCKED"):
                    failures.append({
                        "task_id": t_id,
                        "task_name": t_name,
                        "gate_id": gid,
                        "gate_name": gr.get("gate_name"),
                        "state": gr.get("state"),
                        "failure_message": gr.get("failure_message"),
                        "classification": gr.get("failure_classification"),
                    })

        if not failures:
            summary = "No task validation failures found in the latest validation report."
        else:
            summary = f"Found {len(failures)} failure gate results in validation report."

        return ActionResult(action_name="explain_failure", success=True, summary=summary, data={"failures": failures})

    def _action_list_tasks(self, args: Dict[str, Any]) -> ActionResult:
        if args.get("tasks_dir"):
            tasks_dir = Path(args["tasks_dir"]).resolve()
            if not tasks_dir.is_dir():
                raise ActionExecutionError(f"Tasks directory does not exist or is not a directory: {tasks_dir}")
        else:
            tasks_dir = self.config.tasks_dir.resolve()

        task_name = args.get("task_name")
        engine = QualityValidationEngine(workspace_root=self.config.workspace_root, tasks_dir=tasks_dir)

        if task_name:
            manifests = engine.discover_benchmark_tasks(task_filter=task_name)
            if not manifests:
                all_tasks = [m.task_id for m in engine.discover_benchmark_tasks()]
                return ActionResult(
                    action_name="list_tasks",
                    success=False,
                    summary=f"Benchmark task '{task_name}' not found. Available tasks: {', '.join(all_tasks)}.",
                    data={"task_name": task_name, "available_tasks": all_tasks},
                    error=f"Task '{task_name}' not found.",
                )
            m = manifests[0]
            summary = (
                f"Benchmark Task: {m.task_id}\n"
                f"  Name:                   {m.task_name}\n"
                f"  Directory:              {m.task_dir}\n"
                f"  Schema Version:         {m.schema_version}\n"
                f"  Base Commit:            {m.base_commit[:16]}...\n"
                f"  Test Count:             {m.test_count} tests ({', '.join(f'{k}: {v}' for k, v in m.per_file_test_counts.items())})\n"
                f"  Instruction Words:      {m.instruction_word_count}\n"
                f"  Package Hash:           {m.package_hash[:16]}..."
            )
            return ActionResult(
                action_name="list_tasks",
                success=True,
                summary=summary,
                data={"task": m.to_dict()},
            )

        manifests = engine.discover_benchmark_tasks()
        task_lines = [f"  * {m.task_id} ({m.test_count} tests): {m.task_name}" for m in manifests]
        summary = f"Discovered {len(manifests)} benchmark task packages in {tasks_dir}:\n" + "\n".join(task_lines)
        return ActionResult(
            action_name="list_tasks",
            success=True,
            summary=summary,
            data={"tasks": [m.to_dict() for m in manifests]},
        )

    def _action_show_config(self, args: Dict[str, Any]) -> ActionResult:
        cfg_dict = self.config.to_dict()
        summary = (
            f"Config source: {self.config.config_source or 'Default Settings'}, "
            f"Default repo: {self.config.default_repo}, "
            f"Timeout: {self.config.timeout_seconds}s"
        )
        return ActionResult(action_name="show_config", success=True, summary=summary, data=cfg_dict)

    def _action_team_audit(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.intelligence import AgentTeamOrchestrator, format_team_report, is_github_url
        target = str(args.get("target") or ".")
        resolved = target if is_github_url(target) else str(self._resolve_permitted_workspace_path(target))
        report = AgentTeamOrchestrator().run(resolved, provider_name=self.specialist_provider,
                                             api_key=self.specialist_key, model_name=self.specialist_model, run_tests=False)
        return ActionResult(action_name="team_audit", success=True, summary=format_team_report(report), data=report.to_dict())

    def _action_plan_improvement(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.intelligence.github_ingest import is_github_url
        from task_factory.intelligence.improve import CTOImprovementEngine, format_improvement_report
        target = str(args.get("target") or ".")
        resolved = target if is_github_url(target) else str(self._resolve_permitted_workspace_path(target))
        report = CTOImprovementEngine().plan(resolved, max_changes=int(args.get("max_changes",3)))
        if report.team.source_type == "local":
            if len(self._improvement_plans) >= 5:
                self._improvement_plans.pop(next(iter(self._improvement_plans)))
            self._improvement_plans[report.plan_id] = report
        return ActionResult(action_name="plan_improvement", success=True, summary=format_improvement_report(report), data=report.to_dict())

    def _action_stage_project_change(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.intelligence.improve import CTOImprovementEngine, format_improvement_report
        report = self._improvement_plans.get(str(args["plan_id"]))
        if report is None:
            raise ActionExecutionError("Run a local improvement plan first.")
        root = self._resolve_permitted_workspace_path(report.team.target)
        staged = CTOImprovementEngine().stage(root, report, path=args["path"],
                                             original=args.get("original"), replacement=args["replacement"])
        if len(self._improvement_plans) >= 5:
            self._improvement_plans.pop(next(iter(self._improvement_plans)))
        self._improvement_plans[staged.plan_id] = staged
        return ActionResult(action_name="stage_project_change", success=True, summary=format_improvement_report(staged), data=staged.to_dict())

    def _action_apply_improvement(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.intelligence.improve import CTOImprovementEngine, format_improvement_report
        report = self._improvement_plans.pop(str(args["plan_id"]), None)
        if report is None:
            raise ActionExecutionError("No current reviewed local improvement plan; plan again.")
        root = self._resolve_permitted_workspace_path(report.team.target)
        result = CTOImprovementEngine().apply(root, report, confirm=lambda _: True, run_tests=bool(args.get("run_tests",False)))
        return ActionResult(action_name="apply_improvement", success=result.applied and result.status != "ROLLBACK_CONFLICT",
                            summary=format_improvement_report(result), data=result.to_dict())

    def _action_quality_check(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.intelligence import (
            CodeQualityAnalyzer,
            ProjectScanner,
            clone_github_sandbox,
            format_quality_report,
            is_github_url,
        )

        target = str(args.get("target") or ".").strip()
        effective_provider = self.specialist_provider
        scanner = ProjectScanner()
        analyzer = CodeQualityAnalyzer()

        if is_github_url(target):
            with clone_github_sandbox(target) as (repo_dir, _owner, _repo):
                scan_report = scanner.scan(repo_dir)
                report = analyzer.analyze(
                    repo_dir,
                    scan_report,
                    source_type="github",
                    target_label=target,
                    provider_name=effective_provider, api_key=self.specialist_key, model_name=self.specialist_model,
                    run_tests=False,
                )
        else:
            resolved = self._resolve_permitted_workspace_path(target)
            scan_report = scanner.scan(resolved)
            report = analyzer.analyze(
                Path(scan_report.project_root),
                scan_report,
                source_type="local",
                target_label=target,
                provider_name=effective_provider, api_key=self.specialist_key, model_name=self.specialist_model,
                run_tests=False,
            )

        return ActionResult(
            action_name="quality_check",
            success=True,
            summary=format_quality_report(report),
            data=report.to_dict(),
        )

    def _action_scan_project(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.intelligence import ProjectScanner, format_scan_report

        target = str(args.get("target") or ".").strip()
        resolved = self._resolve_permitted_workspace_path(target)
        report = ProjectScanner().scan(resolved)
        return ActionResult(
            action_name="scan_project",
            success=True,
            summary=format_scan_report(report),
            data=report.to_dict(),
        )

    def _action_explain_project(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.intelligence import ProjectExplainer, ProjectScanner, format_explain_report

        target = str(args.get("target") or ".").strip()
        resolved = self._resolve_permitted_workspace_path(target)
        scan_report = ProjectScanner().scan(resolved)
        explanation = ProjectExplainer().explain(scan_report)
        return ActionResult(
            action_name="explain_project",
            success=True,
            summary=format_explain_report(explanation),
            data=explanation.to_dict(),
        )

    def _action_generate_local_tests(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.intelligence import (
            LocalTestGenerator,
            ProjectScanner,
            format_test_gen_report,
        )

        target = str(args.get("target") or ".").strip()
        resolved = self._resolve_permitted_workspace_path(target)
        run_tests = bool(args.get("run_tests", False))
        write_files = bool(args.get("write", False))

        scan_report = ProjectScanner().scan(resolved)
        report = LocalTestGenerator().generate(
            Path(scan_report.project_root),
            scan_report,
            write_files=write_files,
            run_tests=run_tests,
        )
        return ActionResult(
            action_name="generate_local_tests",
            success=report.execution.status not in ("FAILED", "ERROR"),
            summary=format_test_gen_report(report),
            data=report.to_dict(),
        )

    def _action_gap_and_feature_analysis(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.intelligence import (
            CodeQualityAnalyzer,
            GapAndFeatureAnalyzer,
            ProjectScanner,
            clone_github_sandbox,
            format_gaps_report,
            is_github_url,
        )

        target = str(args.get("target") or ".").strip()
        effective_provider = self.specialist_provider
        scanner = ProjectScanner()
        qa = CodeQualityAnalyzer()
        ga = GapAndFeatureAnalyzer()

        if is_github_url(target):
            with clone_github_sandbox(target) as (repo_dir, _owner, _repo):
                scan_report = scanner.scan(repo_dir)
                q_report = qa.analyze(repo_dir, scan_report, source_type="github", target_label=target, provider_name="mock", suggest_fixes=False)
                report = ga.analyze(scan_report, q_report, source_type="github", target_label=target, provider_name=effective_provider, api_key=self.specialist_key, model_name=self.specialist_model)
        else:
            resolved = self._resolve_permitted_workspace_path(target)
            scan_report = scanner.scan(resolved)
            q_report = qa.analyze(Path(scan_report.project_root), scan_report, source_type="local", target_label=target, provider_name="mock", suggest_fixes=False)
            report = ga.analyze(scan_report, q_report, source_type="local", target_label=target, provider_name=effective_provider, api_key=self.specialist_key, model_name=self.specialist_model)

        return ActionResult(
            action_name="gap_and_feature_analysis",
            success=True,
            summary=format_gaps_report(report),
            data=report.to_dict(),
        )

    def _action_simulate_audience(self, args: Dict[str, Any]) -> ActionResult:
        from task_factory.intelligence import (
            CodeQualityAnalyzer,
            GapAndFeatureAnalyzer,
            ProjectScanner,
            SimulatedAudienceEngine,
            clone_github_sandbox,
            format_audience_report,
            is_github_url,
        )

        target = str(args.get("target") or ".").strip()
        effective_provider = self.specialist_provider
        scanner = ProjectScanner()
        qa = CodeQualityAnalyzer()
        ga = GapAndFeatureAnalyzer()
        ae = SimulatedAudienceEngine()

        if is_github_url(target):
            with clone_github_sandbox(target) as (repo_dir, _owner, _repo):
                scan_report = scanner.scan(repo_dir)
                q_report = qa.analyze(repo_dir, scan_report, source_type="github", target_label=target, provider_name="mock", suggest_fixes=False)
                g_report = ga.analyze(scan_report, q_report, source_type="github", target_label=target, provider_name="mock")
                report = ae.evaluate(scan_report, g_report, source_type="github", target_label=target, provider_name=effective_provider, api_key=self.specialist_key, model_name=self.specialist_model)
        else:
            resolved = self._resolve_permitted_workspace_path(target)
            scan_report = scanner.scan(resolved)
            q_report = qa.analyze(Path(scan_report.project_root), scan_report, source_type="local", target_label=target, provider_name="mock", suggest_fixes=False)
            g_report = ga.analyze(scan_report, q_report, source_type="local", target_label=target, provider_name="mock")
            report = ae.evaluate(scan_report, g_report, source_type="local", target_label=target, provider_name=effective_provider, api_key=self.specialist_key, model_name=self.specialist_model)

        return ActionResult(
            action_name="simulate_audience",
            success=True,
            summary=format_audience_report(report),
            data=report.to_dict(),
        )

    @staticmethod
    def _is_sensitive_file(file_path: Path) -> bool:
        name = file_path.name.lower()
        parts = {p.lower() for p in file_path.parts}
        if ".git" in parts:
            return True
        if name == ".env" or name.startswith(".env."):
            return True
        return file_path.suffix.lower() in {".pem", ".key", ".p12", ".pfx", ".jks"}

    def _action_read_project_file(self, args: Dict[str, Any]) -> ActionResult:
        raw_path = str(args.get("path") or "").strip()
        if not raw_path:
            raise ActionExecutionError("read_project_file requires a non-empty 'path'.")
        target_path = self._resolve_permitted_workspace_path(raw_path)
        if not target_path.is_file():
            raise ActionExecutionError(f"File not found: {raw_path}")
        if self._is_sensitive_file(target_path):
            raise ActionExecutionError("Refusing to read sensitive credential/key/git file.")

        start = max(1, int(args.get("start_line") or 1))
        end = max(start, min(start + 199, int(args.get("end_line") or (start + 149))))
        lines = target_path.read_text(encoding="utf-8", errors="replace").splitlines()
        total = len(lines)
        snippet = [
            f"{idx}: {lines[idx - 1]}"
            for idx in range(start, min(end, total) + 1)
        ]
        return ActionResult(
            action_name="read_project_file",
            success=True,
            summary=f"Read {raw_path} lines {start}-{min(end, total)} of {total}.",
            data={
                "path": str(target_path),
                "start_line": start,
                "end_line": min(end, total),
                "total_lines": total,
                "content": "\n".join(snippet),
            },
        )

    def _action_apply_edit(self, args: Dict[str, Any]) -> ActionResult:
        import difflib

        raw_path = str(args.get("path") or "").strip()
        target_text = args.get("target")
        replacement_text = args.get("replacement")
        if not raw_path or not isinstance(target_text, str) or not target_text:
            raise ActionExecutionError("apply_edit requires 'path' and non-empty 'target'.")
        if not isinstance(replacement_text, str):
            raise ActionExecutionError("apply_edit requires string 'replacement'.")

        target_path = self._resolve_permitted_workspace_path(raw_path)
        if not target_path.is_file():
            raise ActionExecutionError(f"File not found: {raw_path}")
        if self._is_sensitive_file(target_path):
            raise ActionExecutionError("Refusing to modify sensitive credential/key/git file.")

        original = target_path.read_text(encoding="utf-8")
        occurrences = original.count(target_text)
        if occurrences == 0:
            raise ActionExecutionError(f"Target snippet not found in '{raw_path}'.")
        if occurrences > 1:
            raise ActionExecutionError(
                f"Target snippet matched {occurrences} times in '{raw_path}'; provide more context."
            )

        updated = original.replace(target_text, replacement_text, 1)
        diff = "".join(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                updated.splitlines(keepends=True),
                fromfile=f"a/{raw_path}",
                tofile=f"b/{raw_path}",
            )
        )
        target_path.write_text(updated, encoding="utf-8")
        if target_path.suffix.lower() == ".py":
            pycache_dir = target_path.parent / "__pycache__"
            if pycache_dir.is_dir():
                for pyc in pycache_dir.glob(f"{target_path.stem}.*.pyc"):
                    pyc.unlink(missing_ok=True)
        return ActionResult(
            action_name="apply_edit",
            success=True,
            summary=f"Applied surgical edit to '{raw_path}'.",
            data={"path": str(target_path), "diff": diff},
        )

    def _action_run_project_tests(self, args: Dict[str, Any]) -> ActionResult:
        import subprocess
        import sys

        raw_path = str(args.get("path") or ".").strip()
        project_root = self._resolve_permitted_workspace_path(raw_path)
        if not project_root.is_dir():
            raise ActionExecutionError(f"Directory not found: {raw_path}")

        cmd = [sys.executable, "-B", "-m", "pytest", "-q"]
        test_target = str(args.get("test_target") or "").strip()
        if test_target:
            resolved_test = self._resolve_permitted_workspace_path(
                str((project_root / test_target) if not Path(test_target).is_absolute() else test_target)
            )
            cmd.append(str(resolved_test))

        try:
            proc = subprocess.run(
                cmd,
                cwd=str(project_root),
                capture_output=True,
                text=True,
                timeout=60,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ActionExecutionError("pytest timed out after 60s.") from exc

        combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        bounded_output = combined[-3000:]
        passed = proc.returncode == 0
        return ActionResult(
            action_name="run_project_tests",
            success=passed,
            summary=(
                f"Tests passed (exit 0) in {project_root}."
                if passed
                else f"Tests failed (exit {proc.returncode}) in {project_root}."
            ),
            data={
                "returncode": proc.returncode,
                "output": bounded_output,
                "project_root": str(project_root),
            },
            error=None if passed else f"pytest exited with code {proc.returncode}",
        )
