"""
Deterministic Action Registry for Conversational Terminal Agent.
Maps conversational agent requests to underlying factory core services.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from task_factory.analyzers import ClickAnalyzer
from task_factory.config import TaskFactoryConfig, load_config
from task_factory.discovery import DiscoveryEngine
from task_factory.errors import TaskFactoryError
from task_factory.feature_tests import FeatureTestGenerator, FeatureTestRunner, FeatureTestValidator
from task_factory.intake import RepositoryIntakeService
from task_factory.models import validate_commit_sha
from task_factory.registry import get_approved_repository
from task_factory.solutions import ReferenceSolutionEngine
from task_factory.specification import TaskSpecificationEngine
from task_factory.validation import QualityValidationEngine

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


class ActionRegistry:
    """
    Central registry of deterministic actions that can be called by the conversational agent.
    Never executes arbitrary commands. Enforces confirmation policy on mutations.
    """

    def __init__(self, config: Optional[TaskFactoryConfig] = None):
        self.config = config or load_config()

    def get_tool_definitions(self) -> List[ToolDefinition]:
        """Returns tool schema definitions for the model provider."""
        return [
            ToolDefinition(
                name="inspect_repo",
                description="Inspects repository AST, modules, classes, and public API symbols without mutating files.",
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
                description="Lists packaged benchmark tasks and their metadata.",
                parameters_schema={
                    "type": "object",
                    "properties": {
                        "tasks_dir": {"type": "string", "description": "Optional custom tasks directory path"},
                    },
                },
            ),
            ToolDefinition(
                name="show_config",
                description="Shows the active configuration and directory settings.",
                parameters_schema={"type": "object", "properties": {}},
            ),
        ]

    def requires_confirmation(self, action_name: str) -> bool:
        """Determines if an action modifies state and requires explicit confirmation."""
        return action_name in (
            "generate_specs",
            "generate_solutions",
            "generate_tests",
        )

    def execute_action(self, action_name: str, arguments: Dict[str, Any]) -> ActionResult:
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
        """Validates arguments against required keys, unexpected keys, and types."""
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
            if expected_type == "string" and not isinstance(val, str):
                return f"Argument '{key}' must be a string, got {type(val).__name__}"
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

    def _action_inspect_repo(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        repo_def = get_approved_repository(repo_id)
        if repo_def.id != "click":
            raise ActionExecutionError(f"Inspection for '{repo_def.id}' is not yet implemented.")

        checkout_dir = self.config.intake_dir / repo_def.id
        if not checkout_dir.is_dir():
            raise ActionExecutionError(
                f"Checkout directory not found at {checkout_dir}. Please run intake first."
            )

        analyzer = ClickAnalyzer()
        res = analyzer.analyze(checkout_dir=checkout_dir, repo_id=repo_def.id, commit_sha=commit_sha)

        summary = (
            f"Repository '{repo_id}' at {commit_sha[:8]} inspected: "
            f"{res.summary['total_modules']} modules, {res.summary['public_symbols_count']} public symbols, "
            f"{res.summary['extension_points_count']} extension points."
        )
        return ActionResult(action_name="inspect_repo", success=True, summary=summary, data=res.to_dict())

    def _action_discover_features(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        repo_def = get_approved_repository(repo_id)
        checkout_dir = self.config.intake_dir / repo_def.id
        if not checkout_dir.is_dir():
            raise ActionExecutionError(f"Checkout not found at {checkout_dir}. Run intake first.")

        analyzer = ClickAnalyzer()
        analysis_result = analyzer.analyze(checkout_dir=checkout_dir, repo_id=repo_def.id, commit_sha=commit_sha)

        engine = DiscoveryEngine(checkout_dir=checkout_dir)
        report = engine.discover(analysis_result)

        accepted_count = report.counts_by_status.get("ACCEPTED", 0)
        summary = (
            f"Discovery completed for '{repo_id}': {accepted_count} accepted opportunities "
            f"out of {report.total_hypotheses_evaluated} evaluated."
        )
        return ActionResult(action_name="discover_features", success=True, summary=summary, data=report.to_dict())

    def _action_generate_specs(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        repo_def = get_approved_repository(repo_id)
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

        output_path = self.config.workspace_root / "task_specs" / repo_def.id / commit_sha / "task_specs.json"
        summary = f"Generated {report.specifications_generated_count} task specifications saved to {output_path}."
        return ActionResult(action_name="generate_specs", success=True, summary=summary, data=report.to_dict())

    def _action_generate_solutions(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        repo_def = get_approved_repository(repo_id)
        checkout_dir = self.config.intake_dir / repo_def.id
        spec_path = self.config.workspace_root / "task_specs" / repo_def.id / commit_sha / "task_specs.json"

        if not spec_path.is_file():
            raise ActionExecutionError(f"Task specification file not found at {spec_path}. Run generate_specs first.")

        spec_data = json.loads(spec_path.read_text(encoding="utf-8"))
        intake_service = RepositoryIntakeService(base_workspace_dir=self.config.intake_dir)
        engine = ReferenceSolutionEngine(intake_service=intake_service)

        report, _ = engine.generate_solutions(
            spec_report=spec_data,
            checkout_dir=checkout_dir,
            expected_repo_id=repo_def.id,
            expected_commit_sha=commit_sha,
        )

        summary = (
            f"Generated {report.solutions_generated_count} reference solutions "
            f"({report.solutions_validated_count} validated cleanly)."
        )
        return ActionResult(action_name="generate_solutions", success=True, summary=summary, data=report.to_dict())

    def _action_generate_tests(self, args: Dict[str, Any]) -> ActionResult:
        repo_id, commit_sha = self._resolve_repo_and_sha(args)
        repo_def = get_approved_repository(repo_id)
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

        summary = f"Generated {len(suites)} feature test suites covering {sum(len(s.cases) for s in suites)} test cases."
        return ActionResult(action_name="generate_tests", success=True, summary=summary, data={"suites": [s.to_dict() for s in suites]})

    def _action_validate_tasks(self, args: Dict[str, Any]) -> ActionResult:
        task_filter = args.get("task_filter")
        fast_baseline = args.get("fast_baseline", False)

        engine = QualityValidationEngine(
            workspace_root=self.config.workspace_root,
            tasks_dir=self.config.tasks_dir,
            intake_dir=self.config.intake_dir / "click",
            python_bin=self.config.python_bin,
            timeout_seconds=self.config.timeout_seconds,
        )

        report = engine.validate_all(
            task_filter=task_filter,
            options={"fast_baseline": fast_baseline},
        )

        status = report.summary.get("overall_status", "UNKNOWN")
        passed = report.summary.get("passed_tasks_count", 0)
        total = report.summary.get("total_tasks_evaluated", 0)
        summary = f"Validation completed: {status} ({passed}/{total} tasks passed)."

        return ActionResult(action_name="validate_tasks", success=(status == "ALL_PASSED"), summary=summary, data=report.to_dict())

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

        engine = QualityValidationEngine(workspace_root=self.config.workspace_root, tasks_dir=tasks_dir)
        manifests = engine.discover_benchmark_tasks()

        summary = f"Discovered {len(manifests)} benchmark task packages in {tasks_dir}."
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
