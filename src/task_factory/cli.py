"""
Command-line interface for Coding Task Factory.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from task_factory.analyzers import ClickAnalyzer, serialize_analysis_result, write_analysis_result_atomic
from task_factory.config import ConfigurationError, TaskFactoryConfig, load_config, validate_configuration
from task_factory.discovery import DiscoveryEngine, serialize_discovery_report, write_discovery_report_atomic
from task_factory.errors import TaskFactoryError
from task_factory.intake import RepositoryIntakeService
from task_factory.models import validate_commit_sha
from task_factory.registry import get_approved_repository
from task_factory.specification import (
    TaskSpecificationEngine,
    serialize_task_specification_report,
    write_task_specification_report_atomic,
)
from task_factory.solutions import (
    ReferenceSolutionEngine,
    serialize_json_deterministic,
    write_solution_bundle_atomic,
    write_solution_report_atomic,
)
from task_factory.feature_tests import (
    FeatureTestGenerator,
    FeatureTestRunner,
    FeatureTestValidator,
    serialize_generation_report,
    serialize_validation_report,
)
from task_factory.validation import (
    QualityValidationEngine,
    serialize_json_deterministic as serialize_validation_json,
    write_validation_report_atomic,
)


REPOMIND_VERSION = "0.1.0"

REPOMIND_DESCRIPTION = """
╭────────────────────────────────────────────────────────────────────────────╮
│ Workee (RepoMind v0.1.0) — Repository Intelligence & Coding Task Factory   │
╰────────────────────────────────────────────────────────────────────────────╯
Workee (RepoMind) is a unified developer tool for static code analysis,
feature opportunity discovery, specification and solution synthesis, and
multi-gate benchmark validation. It provides both deterministic direct CLI
commands and an interactive conversational AI agent interface.
"""

REPOMIND_EPILOG = """
PRACTICAL EXAMPLES:
  # Conversational AI Agent (interactive REPL)
  repomind
  repomind chat
  repomind chat --provider gemini

  # Direct Repository Intake & AST Analysis
  repomind intake --repo click --commit 934813e4d421071a1b3db3973c02fe2721359a6e
  repomind analyze --repo click
  repomind discover --repo click

  # Task Generation & Quality Validation
  repomind generate-specs --repo click
  repomind generate-solutions --repo click
  repomind generate-tests --repo click
  repomind validate --task click_option_dependent

  # Benchmark Task Operations & Configuration
  repomind tasks list
  repomind tasks info click_option_dependent
  repomind config show
  repomind config validate

CONFIGURATION & AI PROVIDERS:
  Configuration file precedence:
    CLI options > TOML config (config/task_factory.toml or .taskfactory.toml) > Defaults

  Gemini AI Provider setup:
    $env:GEMINI_API_KEY = "your-gemini-api-key"   # PowerShell
    export GEMINI_API_KEY="your-gemini-api-key"   # Bash
    repomind chat --provider gemini

DOCUMENTATION & HELP:
  Run 'repomind help <command>' or 'repomind <command> --help' for command-specific options.
  Documentation: docs/CLI_REFERENCE.md | docs/INSTALLATION.md
"""


def build_parser(prog: str = "repomind") -> argparse.ArgumentParser:
    """Constructs the argument parser for RepoMind CLI."""
    parser = argparse.ArgumentParser(
        prog=prog,
        description=REPOMIND_DESCRIPTION,
        epilog=REPOMIND_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-v", "--version",
        action="version",
        version=f"{prog} {REPOMIND_VERSION}",
        help="Show program version number and exit",
    )
    config_parent = argparse.ArgumentParser(add_help=False)
    config_parent.add_argument(
        "--config-path",
        default=argparse.SUPPRESS,
        help="Path to custom configuration file (optional; defaults to config/task_factory.toml or .taskfactory.toml)",
    )
    parser.add_argument(
        "--config-path",
        default=None,
        help="Path to custom configuration file (optional; defaults to config/task_factory.toml or .taskfactory.toml)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # intake subcommand
    intake_parser = subparsers.add_parser(
        "intake",
        parents=[config_parent],
        help="Clone or fetch an approved repository at an exact immutable commit.",
    )
    intake_parser.add_argument(
        "--repo",
        default=None,
        help="Approved repository ID (defaults to config default_repo, e.g. click)",
    )
    intake_parser.add_argument(
        "--commit",
        default=None,
        help="Exact 40-character hexadecimal Git commit SHA (defaults to pinned_commits from config)",
    )
    intake_parser.add_argument(
        "--workspace",
        default=None,
        help="Custom workspace directory for checkouts (optional; defaults to config intake_dir)",
    )
    intake_parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON",
    )

    # analyze subcommand
    analyze_parser = subparsers.add_parser(
        "analyze",
        parents=[config_parent],
        help="Statically analyze repository AST and public API inventory.",
    )
    analyze_parser.add_argument(
        "--repo",
        default=None,
        help="Approved repository ID (defaults to config default_repo, e.g. click)",
    )
    analyze_parser.add_argument(
        "--commit",
        default=None,
        help="Exact 40-character hexadecimal Git commit SHA (defaults to pinned_commits from config)",
    )
    analyze_parser.add_argument(
        "--workspace",
        default=None,
        help="Custom intake workspace directory for checkouts (optional; defaults to config intake_dir)",
    )
    analyze_parser.add_argument(
        "--output",
        default=None,
        help="Custom output file path for analysis JSON (optional)",
    )
    analyze_parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON to stdout",
    )

    # discover subcommand
    discover_parser = subparsers.add_parser(
        "discover",
        parents=[config_parent],
        help="Discover feature opportunities and capability gaps from repository AST and extension points.",
    )
    discover_parser.add_argument(
        "--repo",
        default=None,
        help="Approved repository ID (defaults to config default_repo, e.g. click)",
    )
    discover_parser.add_argument(
        "--commit",
        default=None,
        help="Exact 40-character hexadecimal Git commit SHA (defaults to pinned_commits from config)",
    )
    discover_parser.add_argument(
        "--workspace",
        default=None,
        help="Custom intake workspace directory for checkouts (optional; defaults to config intake_dir)",
    )
    discover_parser.add_argument(
        "--output",
        default=None,
        help="Custom output file path for discovery report JSON (optional)",
    )
    discover_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow overwriting existing discovery report",
    )
    discover_parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON to stdout",
    )

    # generate-specs subcommand
    specs_parser = subparsers.add_parser(
        "generate-specs",
        parents=[config_parent],
        help="Generate structured, evidence-backed coding task specifications from accepted discovery opportunities.",
    )
    specs_parser.add_argument(
        "--repo",
        default=None,
        help="Approved repository ID (defaults to config default_repo, e.g. click)",
    )
    specs_parser.add_argument(
        "--commit",
        default=None,
        help="Exact 40-character hexadecimal Git commit SHA (defaults to pinned_commits from config)",
    )
    specs_parser.add_argument(
        "--discovery",
        default=None,
        help="Path to discovery report JSON (defaults to workspace/discovery/<repo>/<commit>/opportunities.json)",
    )
    specs_parser.add_argument(
        "--workspace",
        default=None,
        help="Custom intake workspace directory for checkouts (optional; defaults to config intake_dir)",
    )
    specs_parser.add_argument(
        "--output",
        default=None,
        help="Custom output file path for task specifications JSON (optional)",
    )
    specs_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow overwriting existing task specification report",
    )
    specs_parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON to stdout",
    )

    # generate-solutions subcommand
    solutions_parser = subparsers.add_parser(
        "generate-solutions",
        parents=[config_parent],
        help="Generate minimal, reproducible reference implementation patches from validated task specifications.",
    )
    solutions_parser.add_argument(
        "--repo",
        default=None,
        help="Approved repository ID (defaults to config default_repo, e.g. click)",
    )
    solutions_parser.add_argument(
        "--commit",
        default=None,
        help="Exact 40-character hexadecimal Git commit SHA (defaults to pinned_commits from config)",
    )
    solutions_parser.add_argument(
        "--spec-path",
        default=None,
        help="Path to task specifications report JSON (optional)",
    )
    solutions_parser.add_argument(
        "--workspace",
        default=None,
        help="Custom intake workspace directory for checkouts (optional; defaults to config intake_dir)",
    )
    solutions_parser.add_argument(
        "--output-dir",
        default=None,
        help="Custom output directory for solution bundles (optional)",
    )
    solutions_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow overwriting existing solution bundles and reports",
    )
    solutions_parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON to stdout",
    )

    # generate-tests subcommand
    tests_parser = subparsers.add_parser(
        "generate-tests",
        parents=[config_parent],
        help="Generate independent behavioral test suites from validated task specifications.",
    )
    tests_parser.add_argument(
        "--repo",
        default=None,
        help="Approved repository ID (defaults to config default_repo, e.g. click)",
    )
    tests_parser.add_argument(
        "--commit",
        default=None,
        help="Exact 40-character hexadecimal Git commit SHA (defaults to pinned_commits from config)",
    )
    tests_parser.add_argument(
        "--spec-path",
        default=None,
        help="Path to task specifications report JSON (optional)",
    )
    tests_parser.add_argument(
        "--solutions-dir",
        default=None,
        help="Path to solutions directory for post-generation Oracle validation (optional)",
    )
    tests_parser.add_argument(
        "--workspace",
        default=None,
        help="Custom workspace directory for checkouts (optional)",
    )
    tests_parser.add_argument(
        "--output-dir",
        default=None,
        help="Custom output directory for feature test suites (optional)",
    )
    tests_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow overwriting existing feature tests and manifests",
    )
    tests_parser.add_argument(
        "--skip-validation",
        action="store_true",
        help="Skip G1 NOP and G2 Oracle execution validation (optional)",
    )
    tests_parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON to stdout",
    )

    # validate subcommand
    validate_parser = subparsers.add_parser(
        "validate",
        parents=[config_parent],
        help="Execute unified quality gates and validation orchestration across benchmark tasks.",
        description="Execute unified quality gates and validation orchestration across benchmark tasks.",
    )
    validate_parser.add_argument(
        "--task",
        default=None,
        help="Validate a specific task by directory or name (optional; defaults to all benchmark tasks)",
    )
    validate_parser.add_argument(
        "--tasks-dir",
        default=None,
        help="Path to tasks directory (optional; defaults to tasks)",
    )
    validate_parser.add_argument(
        "--workspace",
        default=None,
        help="Custom intake workspace directory for checkouts (optional)",
    )
    validate_parser.add_argument(
        "--output",
        default=None,
        help="Path to output validation report JSON (optional; defaults to workspace/validation/validation_report.json)",
    )
    validate_parser.add_argument(
        "--fast-baseline",
        action="store_true",
        help="Run targeted diagnostic baseline test subset (tests/test_basic.py). DIAGNOSTIC ONLY: marks G0 as SKIPPED and cannot produce an overall task PASS.",
    )
    validate_parser.add_argument(
        "--skip-baseline-regression",
        action="store_true",
        help="Skip baseline regression test execution in G0/G2",
    )
    validate_parser.add_argument(
        "--enable-mutation-testing",
        action="store_true",
        help="Enable diff-scoped G3 mutation testing gate using DiffScopedMutationEngine",
    )
    validate_parser.add_argument(
        "--enable-blind-solver",
        action="store_true",
        help="Enable blind solver validation gate G4 (must fail if no solver or Linux Docker isolation is configured)",
    )
    validate_parser.add_argument(
        "--g4-private-dir",
        default=None,
        help="Separate directory for private G4 evidence (raw candidate patches, solver transcripts, and feature failure logs)",
    )
    validate_parser.add_argument(
        "--g4-image-digest",
        default=None,
        help="Expected pinned sha256 digest of the dedicated G4 Docker image (overrides TASK_FACTORY_G4_IMAGE_DIGEST and provenance manifest)",
    )
    validate_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Allow overwriting existing validation report",
    )
    validate_parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON to stdout",
    )

    # certify-g4 subcommand (Linux Docker runtime certification harness)
    cert_parser = subparsers.add_parser(
        "certify-g4",
        parents=[config_parent],
        help="Run fail-closed Linux Docker runtime certification for G4 Blind Solver.",
        description="Execute reproducible Linux Docker runtime certification checks for G4 Blind Solver.",
    )
    cert_parser.add_argument("--intake-dir", default=None, help="Intake Click repo path")
    cert_parser.add_argument("--dockerfile", default="docker/g4/Dockerfile.g4", help="Approved G4 Dockerfile path")
    cert_parser.add_argument("--image-ref", default="coding-task-factory-g4-base:click-934813e4", help="G4 Docker image tag")
    cert_parser.add_argument("--expected-image-digest", default=None, help="Pinned sha256 digest of built G4 image")
    cert_parser.add_argument("--base-image-digest", default=None, help="Pinned sha256 digest of python base image")
    cert_parser.add_argument("--provenance-path", default=None, help="Path to g4_image_provenance.json")
    cert_parser.add_argument("--build-image", action="store_true", help="Build G4 image before running certification probes")
    cert_parser.add_argument("--output-dir", default=None, help="Output directory for sanitized JSON & Markdown certification reports")
    cert_parser.add_argument("--private-dir", default=None, help="Separate directory for private G4 certification trace logs")
    cert_parser.add_argument("--json", action="store_true", help="Output certification report JSON to stdout")

    # tasks subcommand (list & inspect)
    tasks_parser = subparsers.add_parser(
        "tasks",
        help="List and inspect benchmark tasks and their status.",
        description="List and inspect benchmark tasks and their status.",
    )
    tasks_sub = tasks_parser.add_subparsers(dest="tasks_action", required=True)
    
    tasks_list_parser = tasks_sub.add_parser(
        "list",
        parents=[config_parent],
        help="List all packaged benchmark tasks",
    )
    tasks_list_parser.add_argument(
        "--tasks-dir",
        default=None,
        help="Path to tasks directory (optional; defaults to tasks)",
    )
    tasks_list_parser.add_argument(
        "--json",
        action="store_true",
        help="Output task list as JSON",
    )

    tasks_info_parser = tasks_sub.add_parser(
        "info",
        parents=[config_parent],
        help="Display detailed metadata for a task package",
    )
    tasks_info_parser.add_argument(
        "task_name",
        help="Task ID or directory name (e.g. click_option_dependent)",
    )
    tasks_info_parser.add_argument(
        "--tasks-dir",
        default=None,
        help="Path to tasks directory (optional; defaults to tasks)",
    )
    tasks_info_parser.add_argument(
        "--json",
        action="store_true",
        help="Output task details as JSON",
    )

    # config subcommand (inspect & validate)
    config_parser = subparsers.add_parser(
        "config",
        help="Inspect and validate task factory configuration settings.",
        description="Inspect and validate task factory configuration settings.",
    )
    config_sub = config_parser.add_subparsers(dest="config_action", required=True)
    
    config_show_parser = config_sub.add_parser(
        "show",
        parents=[config_parent],
        help="Show resolved configuration settings",
    )
    config_show_parser.add_argument(
        "--json",
        action="store_true",
        help="Output configuration as JSON",
    )

    config_validate_parser = config_sub.add_parser(
        "validate",
        parents=[config_parent],
        help="Validate configuration and repositories",
    )
    config_validate_parser.add_argument(
        "--json",
        action="store_true",
        help="Output validation status as JSON",
    )

    default_provider = (
        os.environ.get("WORKEE_PROVIDER")
        or os.environ.get("REPOMIND_PROVIDER")
        or "mock"
    ).strip().lower() or "mock"

    # chat subcommand (conversational terminal AI agent)
    chat_parser = subparsers.add_parser(
        "chat",
        parents=[config_parent],
        help="Launch interactive conversational terminal AI agent.",
        description="Launch conversational terminal AI agent in interactive or single-prompt mode.",
    )
    chat_parser.add_argument(
        "-p",
        "--prompt",
        default=None,
        help="Single-turn prompt to execute without starting interactive session",
    )
    chat_parser.add_argument(
        "--provider",
        default=default_provider,
        choices=["mock", "gemini"],
        help="Model provider to use (defaults to 'mock'; set 'gemini' with GEMINI_API_KEY)",
    )
    chat_parser.add_argument(
        "--model",
        default=None,
        help="Gemini model identifier (defaults to 'gemini-2.5-flash' or GEMINI_MODEL env var)",
    )
    chat_parser.add_argument(
        "--mock-agent",
        action="store_true",
        help="Run with deterministic test MockProvider (for testing/CI only)",
    )
    chat_parser.add_argument(
        "--api-key",
        default=None,
        help="API key for model provider (optional; defaults to GEMINI_API_KEY env var)",
    )

    # agent subcommand (backward-compatible alias for chat)
    agent_parser = subparsers.add_parser(
        "agent",
        parents=[config_parent],
        help="Backward-compatible alias for 'chat'.",
        description="Launch conversational terminal AI agent (backward-compatible alias for 'chat').",
    )
    agent_parser.add_argument(
        "-p",
        "--prompt",
        default=None,
        help="Single-turn prompt to execute without starting interactive session",
    )
    agent_parser.add_argument(
        "--provider",
        default=default_provider,
        choices=["mock", "gemini"],
        help="Model provider to use (defaults to 'mock'; set 'gemini' with GEMINI_API_KEY)",
    )
    agent_parser.add_argument(
        "--model",
        default=None,
        help="Gemini model identifier (defaults to 'gemini-2.5-flash' or GEMINI_MODEL env var)",
    )
    agent_parser.add_argument(
        "--mock-agent",
        action="store_true",
        help="Run with deterministic test MockProvider (for testing/CI only)",
    )
    agent_parser.add_argument(
        "--api-key",
        default=None,
        help="API key for model provider (optional; defaults to GEMINI_API_KEY env var)",
    )

    # knowledge subcommand (inspect, search, stats, index, staleness, export)
    kb_parser = subparsers.add_parser(
        "knowledge",
        help="Inspect, search, and maintain RepoMind's local knowledge base and repository index.",
        description="Inspect, search, and maintain RepoMind's local knowledge base and repository index.",
    )
    kb_sub = kb_parser.add_subparsers(dest="knowledge_action", required=True)

    kb_stats_parser = kb_sub.add_parser("stats", parents=[config_parent], help="View knowledge base statistics")
    kb_stats_parser.add_argument("--json", action="store_true", help="Output statistics as JSON")

    kb_list_parser = kb_sub.add_parser("list", parents=[config_parent], help="List knowledge base records")
    kb_list_parser.add_argument("--layer", default=None, help="Filter by layer (product, engineering, repository, domain, user_retained)")
    kb_list_parser.add_argument("--json", action="store_true", help="Output list as JSON")

    kb_search_parser = kb_sub.add_parser("search", parents=[config_parent], help="Search knowledge records with hybrid retrieval")
    kb_search_parser.add_argument("query", help="Search query string")
    kb_search_parser.add_argument("--layer", default=None, help="Filter by layer")
    kb_search_parser.add_argument("--limit", type=int, default=5, help="Maximum entries to return")
    kb_search_parser.add_argument("--json", action="store_true", help="Output search results as JSON")

    kb_inspect_parser = kb_sub.add_parser("inspect", parents=[config_parent], help="Inspect a specific knowledge record by key")
    kb_inspect_parser.add_argument("key", help="Knowledge record key")
    kb_inspect_parser.add_argument("--json", action="store_true", help="Output record details as JSON")

    kb_rebuild_parser = kb_sub.add_parser("rebuild-index", parents=[config_parent], help="Rebuild or refresh the active repository index")
    kb_rebuild_parser.add_argument("--refresh", action="store_true", help="Force full index rebuild")
    kb_rebuild_parser.add_argument("--json", action="store_true", help="Output index summary as JSON")

    kb_stale_parser = kb_sub.add_parser("check-stale", parents=[config_parent], help="Check for stale knowledge records or workspace index")
    kb_stale_parser.add_argument("--json", action="store_true", help="Output staleness diagnostics as JSON")

    kb_export_parser = kb_sub.add_parser("export", parents=[config_parent], help="Export knowledge base records to JSON")
    kb_export_parser.add_argument("output_path", help="Destination JSON file path")
    kb_export_parser.add_argument("--layer", default=None, help="Optional layer filter")

    # scan subcommand (local-first project inventory)
    scan_parser = subparsers.add_parser(
        "scan",
        help="Scan a local project directory and produce a structured project inventory.",
        description="Scan a local project directory and produce a structured project inventory.",
    )
    scan_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target project directory to scan (default: current directory '.')",
    )
    scan_parser.add_argument(
        "--json",
        action="store_true",
        help="Output structured scan report as JSON",
    )
    scan_parser.add_argument(
        "--max-files",
        type=int,
        default=5000,
        help="Maximum number of files to scan (default: 5000)",
    )
    scan_parser.add_argument(
        "--max-depth",
        type=int,
        default=12,
        help="Maximum directory traversal depth (default: 12)",
    )

    # explain subcommand (evidence-backed project understanding)
    explain_parser = subparsers.add_parser(
        "explain",
        help="Scan a local project directory and explain its purpose, stack, architecture, and execution flow.",
        description="Scan a local project directory and explain its purpose, stack, architecture, and execution flow.",
    )
    explain_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Target project directory to explain (default: current directory '.')",
    )
    explain_parser.add_argument(
        "--json",
        action="store_true",
        help="Output structured explanation report as JSON",
    )
    explain_parser.add_argument(
        "--max-files",
        type=int,
        default=5000,
        help="Maximum number of files to scan (default: 5000)",
    )
    explain_parser.add_argument(
        "--max-depth",
        type=int,
        default=12,
        help="Maximum directory traversal depth (default: 12)",
    )

    # help subcommand
    help_parser = subparsers.add_parser(
        "help",
        help="Display help for RepoMind or a specific command.",
        description="Display help for RepoMind or a specific command.",
    )
    help_parser.add_argument(
        "subcommand",
        nargs="?",
        default=None,
        help="Command to inspect (e.g. intake, analyze, discover, validate, tasks, config, chat)",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI execution entry point for RepoMind and task-factory."""
    if argv is None:
        argv = sys.argv[1:]

    prog = "repomind"
    if sys.argv and sys.argv[0]:
        prog_stem = Path(sys.argv[0]).stem.lower()
        if "workee" in prog_stem:
            prog = "workee"
        elif "task-factory" in prog_stem:
            prog = "task-factory"

    # Conversational mode default: no arguments provided launches interactive REPL
    if len(argv) == 0:
        from task_factory.agent import run_agent_repl
        try:
            cfg = load_config()
        except Exception:
            cfg = None
        default_provider = (
        os.environ.get("WORKEE_PROVIDER")
        or os.environ.get("REPOMIND_PROVIDER")
        or "mock"
    ).strip().lower() or "mock"
        default_model = os.environ.get("GEMINI_MODEL") or "gemini-2.5-flash"
        return run_agent_repl(
            provider_name=default_provider,
            model_name=default_model,
            config=cfg,
        )

    parser = build_parser(prog=prog)

    # Handle 'help' or 'help <subcommand>' explicitly
    if argv and argv[0] == "help":
        if len(argv) == 1:
            parser.print_help()
            return 0
        cmd_target = argv[1]
        subparser_choices = None
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                subparser_choices = action.choices
                break
        if subparser_choices and cmd_target in subparser_choices:
            target_parser = subparser_choices[cmd_target]
            # Handle nested help e.g. "help tasks list" or "help config show"
            if len(argv) > 2:
                nested_target = argv[2]
                for subaction in target_parser._actions:
                    if isinstance(subaction, argparse._SubParsersAction):
                        if nested_target in subaction.choices:
                            subaction.choices[nested_target].print_help()
                            return 0
            target_parser.print_help()
            return 0
        else:
            avail = ", ".join(sorted(subparser_choices.keys())) if subparser_choices else "none"
            print(f"ERROR: Unknown command '{cmd_target}'. Available commands: {avail}", file=sys.stderr)
            return 1

    args = parser.parse_args(argv)

    if args.command == "help":
        cmd_target = getattr(args, "subcommand", None)
        if not cmd_target:
            parser.print_help()
            return 0
        subparser_choices = None
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                subparser_choices = action.choices
                break
        if subparser_choices and cmd_target in subparser_choices:
            subparser_choices[cmd_target].print_help()
            return 0
        else:
            avail = ", ".join(sorted(subparser_choices.keys())) if subparser_choices else "none"
            print(f"ERROR: Unknown command '{cmd_target}'. Available commands: {avail}", file=sys.stderr)
            return 1

    if args.command in ("scan", "explain"):
        from task_factory.intelligence import (
            ProjectExplainer,
            ProjectScanner,
            format_explain_report,
            format_scan_report,
        )

        if args.max_files < 1 or args.max_depth < 1:
            print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
            return 1

        try:
            scanner = ProjectScanner(max_files=args.max_files, max_depth=args.max_depth)
            scan_report = scanner.scan(args.path)
            if args.command == "scan":
                if args.json:
                    print(json.dumps(scan_report.to_dict(), indent=2))
                else:
                    print(format_scan_report(scan_report))
            else:
                explanation = ProjectExplainer().explain(scan_report)
                if args.json:
                    print(json.dumps(explanation.to_dict(), indent=2))
                else:
                    print(format_explain_report(explanation))
            return 0
        except (ValueError, FileNotFoundError, NotADirectoryError, PermissionError, OSError) as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    cfg_path = getattr(args, "config_path", None)

    # config validate handles its own multi-error collection and formatting
    if args.command == "config" and getattr(args, "config_action", None) == "validate":
        is_valid, errors, cfg = validate_configuration(config_path=cfg_path)
        status_str = "VALID" if is_valid else "INVALID"
        cfg_source = (cfg.config_source if cfg else None) or cfg_path or "Default Settings"

        if args.json:
            out = {
                "status": status_str,
                "config_source": cfg_source,
                "errors": errors,
                "config": cfg.to_dict() if cfg else None,
            }
            print(json.dumps(out, indent=2))
        else:
            print("============================================================")
            print(f"CONFIGURATION INTEGRITY: {status_str}")
            print("============================================================")
            print(f"Config Source:  {cfg_source}")
            if errors:
                for err in errors:
                    print(f"  - ERROR: {err}")
            else:
                print("  * All configured paths and approved repositories are valid.")
            print("============================================================")
        return 0 if is_valid else 1

    try:
        cfg = load_config(config_path=cfg_path)
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if args.command == "intake":
        repo_id = args.repo or cfg.default_repo
        commit_target = args.commit or cfg.pinned_commits.get(repo_id)
        if not commit_target:
            print(
                f"ERROR: No commit specified and no pinned commit found for repository '{repo_id}'.",
                file=sys.stderr,
            )
            return 1
        workspace_dir = (
            Path(args.workspace).resolve()
            if args.workspace
            else cfg.intake_dir.resolve()
        )
        service = RepositoryIntakeService(base_workspace_dir=workspace_dir)

        try:
            result = service.intake(
                repo_id=repo_id,
                commit_sha=commit_target,
                timeout=cfg.timeout_seconds,
            )
            if args.json:
                print(json.dumps(result.provenance.to_dict(), indent=2))
            else:
                print("============================================================")
                print("REPOSITORY INTAKE: SUCCESS")
                print("============================================================")
                print(f"Repository ID:     {result.repository.id} ({result.repository.owner_name})")
                print(f"Repository URL:    {result.repository.repo_url}")
                print(f"Commit SHA:        {result.commit_sha}")
                print(f"Checkout Path:     {result.provenance.checkout_path}")
                print(f"Detached HEAD:     {result.provenance.detached_head}")
                print(f"Git Version:       {result.provenance.git_version}")
                print(f"Intake Timestamp:  {result.provenance.intake_timestamp_utc}")
                print(f"Provenance File:   {result.provenance_file}")
                print("============================================================")
            return 0
        except TaskFactoryError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
            return 1

    elif args.command == "analyze":
        try:
            repo_id = args.repo or cfg.default_repo
            repo_def = get_approved_repository(repo_id)
            commit_target = args.commit or cfg.pinned_commits.get(repo_id)
            if not commit_target:
                print(
                    f"ERROR: No commit specified and no pinned commit found for repository '{repo_id}'.",
                    file=sys.stderr,
                )
                return 1
            validated_sha = validate_commit_sha(commit_target)

            if repo_def.id != "click":
                raise TaskFactoryError(
                    f"Analyzer for repository '{repo_def.id}' ({repo_def.language}) is not yet implemented. "
                    "Only 'click' (Python) is supported in Phase 5B."
                )

            workspace_dir = (
                Path(args.workspace).resolve()
                if args.workspace
                else cfg.intake_dir.resolve()
            )
            checkout_dir = workspace_dir / repo_def.id

            # Comprehensive provenance, path safety, and Git state validation via RepositoryIntakeService
            intake_service = RepositoryIntakeService(base_workspace_dir=workspace_dir)
            provenance = intake_service.validate_checkout_provenance(
                repo_id=repo_def.id,
                commit_sha=validated_sha,
                checkout_dir=checkout_dir,
            )

            analyzer = ClickAnalyzer()
            result = analyzer.analyze(checkout_dir=checkout_dir, repo_id=repo_def.id, commit_sha=validated_sha)

            output_path = (
                Path(args.output).resolve()
                if args.output
                else (cfg.workspace_root / "analysis" / repo_def.id / validated_sha / "analysis.json").resolve()
            )
            write_analysis_result_atomic(output_path, result)

            if args.json:
                print(serialize_analysis_result(result))
            else:
                print("============================================================")
                print("REPOSITORY ANALYSIS: SUCCESS")
                print("============================================================")
                print(f"Repository ID:       {result.repository.repository_id}")
                print(f"Commit SHA:          {result.repository.commit_sha}")
                print(f"Analyzer Name:       {result.analyzer_name} (v{result.analyzer_version})")
                print(f"Total Modules:       {result.summary['total_modules']}")
                print(f"Total Classes:       {result.summary['total_classes']}")
                print(f"Functions & Methods: {result.summary['total_functions_and_methods']}")
                print(f"Public API Symbols:  {result.summary['public_symbols_count']}")
                print(f"Extension Points:    {result.summary['extension_points_count']}")
                print(f"Analysis File:       {output_path}")
                print("============================================================")
            return 0
        except TaskFactoryError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
            return 1

    elif args.command == "discover":
        try:
            repo_id = args.repo or cfg.default_repo
            repo_def = get_approved_repository(repo_id)
            commit_target = args.commit or cfg.pinned_commits.get(repo_id)
            if not commit_target:
                print(
                    f"ERROR: No commit specified and no pinned commit found for repository '{repo_id}'.",
                    file=sys.stderr,
                )
                return 1
            validated_sha = validate_commit_sha(commit_target)

            if repo_def.id != "click":
                raise TaskFactoryError(
                    f"Discovery engine for repository '{repo_def.id}' ({repo_def.language}) is not yet implemented. "
                    "Only 'click' (Python) is supported in Phase 5C."
                )

            workspace_dir = (
                Path(args.workspace).resolve()
                if args.workspace
                else cfg.intake_dir.resolve()
            )
            checkout_dir = workspace_dir / repo_def.id

            # Comprehensive provenance and checkout validation
            intake_service = RepositoryIntakeService(base_workspace_dir=workspace_dir)
            provenance = intake_service.validate_checkout_provenance(
                repo_id=repo_def.id,
                commit_sha=validated_sha,
                checkout_dir=checkout_dir,
            )

            # Generate or reuse Phase 5B AST Analysis
            analyzer = ClickAnalyzer()
            analysis_result = analyzer.analyze(checkout_dir=checkout_dir, repo_id=repo_def.id, commit_sha=validated_sha)

            # Execute discovery
            engine = DiscoveryEngine(checkout_dir=checkout_dir)
            report = engine.discover(analysis_result)

            output_path = (
                Path(args.output).resolve()
                if args.output
                else (cfg.workspace_root / "discovery" / repo_def.id / validated_sha / "opportunities.json").resolve()
            )
            write_discovery_report_atomic(output_path, report, overwrite=args.overwrite)

            if args.json:
                print(serialize_discovery_report(report))
            else:
                print("============================================================")
                print("FEATURE OPPORTUNITY DISCOVERY: SUCCESS")
                print("============================================================")
                print(f"Repository ID:       {report.repository_id}")
                print(f"Commit SHA:          {report.commit_sha}")
                print(f"Discovery Engine:    v{report.discovery_engine_version}")
                print(f"Signals Extracted:   {report.total_signals_extracted}")
                print(f"Hypotheses Evaluated:{report.total_hypotheses_evaluated}")
                print(f"Accepted:            {report.counts_by_status.get('ACCEPTED', 0)}")
                print(f"Rejected:            {report.counts_by_status.get('REJECTED', 0)}")
                print(f"Uncertain:           {report.counts_by_status.get('UNCERTAIN', 0)}")
                print(f"Manual Review:       {report.counts_by_status.get('REQUIRES_MANUAL_REVIEW', 0)}")
                print(f"Report File:         {output_path}")
                print("============================================================")
                if report.counts_by_status.get("ACCEPTED", 0) > 0:
                    print("ACCEPTED OPPORTUNITIES:")
                    for opp in report.opportunities:
                        if opp.status.value == "ACCEPTED":
                            print(f"  [{opp.opportunity_id}] {opp.title} (Score: {opp.score.total_score}/100)")
                print("============================================================")
            return 0
        except TaskFactoryError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
            return 1

    elif args.command == "generate-specs":
        try:
            repo_id = args.repo or cfg.default_repo
            repo_def = get_approved_repository(repo_id)
            commit_target = args.commit or cfg.pinned_commits.get(repo_id)
            if not commit_target:
                print(
                    f"ERROR: No commit specified and no pinned commit found for repository '{repo_id}'.",
                    file=sys.stderr,
                )
                return 1
            validated_sha = validate_commit_sha(commit_target)

            if repo_def.id != "click":
                raise TaskFactoryError(
                    f"Specification generator for repository '{repo_def.id}' ({repo_def.language}) is not yet implemented. "
                    "Only 'click' (Python) is supported in Phase 5D."
                )

            workspace_dir = (
                Path(args.workspace).resolve()
                if args.workspace
                else cfg.intake_dir.resolve()
            )
            checkout_dir = workspace_dir / repo_def.id

            discovery_path = (
                Path(args.discovery).resolve()
                if args.discovery
                else (cfg.workspace_root / "discovery" / repo_def.id / validated_sha / "opportunities.json").resolve()
            )

            # Execute specification engine
            intake_service = RepositoryIntakeService(base_workspace_dir=workspace_dir)
            engine = TaskSpecificationEngine(checkout_dir=checkout_dir, intake_service=intake_service)
            report = engine.generate_from_report(
                report_input=discovery_path,
                expected_repo_id=repo_def.id,
                expected_commit_sha=validated_sha,
            )

            output_path = (
                Path(args.output)
                if args.output
                else cfg.workspace_root / "task_specs" / repo_def.id / validated_sha / "task_specs.json"
            )
            write_task_specification_report_atomic(output_path, report, overwrite=args.overwrite)

            if args.json:
                print(serialize_task_specification_report(report))
            else:
                print("============================================================")
                print("TASK SPECIFICATION GENERATION: SUCCESS")
                print("============================================================")
                print(f"Repository ID:       {report.repository_id}")
                print(f"Commit SHA:          {report.commit_sha}")
                print(f"Engine Version:      v{report.specification_engine_version}")
                print(f"Opportunities Eval:  {report.total_opportunities_evaluated}")
                print(f"Specs Generated:     {report.specifications_generated_count}")
                print(f"Distinctness:        {report.distinctness_summary}")
                print(f"Report File:         {output_path}")
                print("============================================================")
                print("GENERATED SPECIFICATIONS:")
                for spec in report.specifications:
                    print(f"  [{spec.task_id}] {spec.title}")
                    print(f"    Source Opportunity: {spec.source_opportunity_id}")
                    print(f"    Status:             {spec.status}")
                    print(f"    Distinctness:       {spec.distinctness.classification}")
                print("============================================================")
            return 0
        except TaskFactoryError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
            return 1

    elif args.command == "generate-solutions":
        try:
            repo_id = args.repo or cfg.default_repo
            repo_def = get_approved_repository(repo_id)
            if repo_def.id != "click":
                print(
                    f"ERROR: Solution generator for repository '{repo_def.id}' ({repo_def.language}) is not yet implemented.",
                    file=sys.stderr,
                )
                return 1

            commit_target = args.commit or cfg.pinned_commits.get(repo_id)
            if not commit_target:
                print(
                    f"ERROR: No commit specified and no pinned commit found for repository '{repo_id}'.",
                    file=sys.stderr,
                )
                return 1
            validated_sha = validate_commit_sha(commit_target)
            workspace_dir = (
                Path(args.workspace).resolve()
                if args.workspace
                else cfg.intake_dir.resolve()
            )
            checkout_dir = workspace_dir / repo_def.id

            spec_path = (
                Path(args.spec_path).resolve()
                if args.spec_path
                else (cfg.workspace_root / "task_specs" / repo_def.id / validated_sha / "task_specs.json").resolve()
            )

            if not spec_path.is_file():
                print(f"ERROR: Task specification report not found at: {spec_path}", file=sys.stderr)
                return 1

            spec_report = json.loads(spec_path.read_text(encoding="utf-8"))

            intake_service = RepositoryIntakeService(base_workspace_dir=workspace_dir)
            engine = ReferenceSolutionEngine(intake_service=intake_service)

            report, patches = engine.generate_solutions(
                spec_report=spec_report,
                checkout_dir=checkout_dir,
                expected_repo_id=repo_def.id,
                expected_commit_sha=validated_sha,
            )

            output_dir = (
                Path(args.output_dir).resolve()
                if args.output_dir
                else (cfg.workspace_root / "solutions" / repo_def.id / validated_sha).resolve()
            )
            output_dir.mkdir(parents=True, exist_ok=True)

            val_map = {v.task_id: v for v in report.validation_results}
            for solution in report.solutions:
                task_dir = output_dir / solution.task_id
                patch_content = patches[solution.task_id]
                validation = val_map[solution.task_id]
                write_solution_bundle_atomic(
                    task_dir=task_dir,
                    patch_content=patch_content,
                    solution=solution,
                    validation=validation,
                    overwrite=args.overwrite,
                )

            write_solution_report_atomic(
                target_path=output_dir / "solutions_report.json",
                report=report,
                overwrite=args.overwrite,
            )

            if args.json:
                print(serialize_json_deterministic(report.to_dict()))
            else:
                print("============================================================")
                print("REFERENCE SOLUTION GENERATION: SUCCESS")
                print("============================================================")
                print(f"Repository ID:       {report.repository_id}")
                print(f"Commit SHA:          {report.commit_sha}")
                print(f"Engine Version:      v{report.engine_version}")
                print(f"Specs Evaluated:     {report.total_specifications_evaluated}")
                print(f"Solutions Generated: {report.solutions_generated_count}")
                print(f"Validated Cleanly:   {report.solutions_validated_count}")
                print(f"Output Directory:    {output_dir}")
                print("============================================================")
                print("GENERATED SOLUTIONS:")
                for sol in report.solutions:
                    val = val_map[sol.task_id]
                    print(f"  [{sol.task_id}] {sol.title}")
                    print(f"    Status:         {sol.status}")
                    print(f"    Checksum:       sha256:{sol.patch_checksum_sha256[:16]}...")
                    print(f"    Modified Files: {', '.join(sol.modified_files_actual)}")
                    print(f"    Isolated Apply: {val.patch_application.status} (exit {val.patch_application.exit_code})")
                print("============================================================")
            return 0
        except TaskFactoryError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
            return 1

    elif args.command == "generate-tests":
        repo_id = args.repo or cfg.default_repo
        commit_target = args.commit or cfg.pinned_commits.get(repo_id)
        if not commit_target:
            print(
                f"ERROR: No commit specified and no pinned commit found for repository '{repo_id}'.",
                file=sys.stderr,
            )
            return 1
        validated_sha = validate_commit_sha(commit_target)
        repo_def = get_approved_repository(repo_id)

        if args.workspace:
            w_path = Path(args.workspace).resolve()
            if (w_path / repo_def.id).is_dir():
                intake_dir = w_path / repo_def.id
            elif (w_path / "intake" / repo_def.id).is_dir():
                intake_dir = w_path / "intake" / repo_def.id
            else:
                intake_dir = w_path / repo_def.id
        else:
            intake_dir = (cfg.intake_dir / repo_def.id).resolve()

        spec_file = (
            Path(args.spec_path).resolve()
            if args.spec_path
            else (
                cfg.workspace_root
                / "task_specs"
                / repo_def.id
                / validated_sha
                / "task_specs.json"
            ).resolve()
        )

        if not spec_file.is_file():
            print(
                f"ERROR: Task specification report not found at {spec_file}. "
                "Run 'task-factory generate-specs' first.",
                file=sys.stderr,
            )
            return 1

        solutions_dir = (
            Path(args.solutions_dir).resolve()
            if args.solutions_dir
            else (cfg.workspace_root / "solutions" / repo_def.id / validated_sha).resolve()
        )

        output_dir = (
            Path(args.output_dir).resolve()
            if args.output_dir
            else (cfg.workspace_root / "feature_tests" / repo_def.id / validated_sha).resolve()
        )
        output_dir.mkdir(parents=True, exist_ok=True)

        try:
            from task_factory.specification.models import TaskSpecification
            with open(spec_file, "r", encoding="utf-8") as f:
                specs_data = json.load(f)

            specs = [
                TaskSpecification.from_dict(s)
                for s in specs_data.get("specifications", [])
            ]

            generator = FeatureTestGenerator(workspace_root=cfg.workspace_root)
            validator = FeatureTestValidator()
            runner = FeatureTestRunner(
                workspace_root=cfg.workspace_root,
                intake_dir=intake_dir,
                python_bin=sys.executable if cfg.python_bin == "python" else cfg.python_bin,
                timeout_seconds=cfg.timeout_seconds,
            )

            generated_suites = []
            validation_results = []

            for spec in specs:
                suite = generator.generate_suite_for_specification(spec)
                issues = validator.validate_suite(suite, spec)
                if issues:
                    raise TaskFactoryError(
                        f"Validation failed for suite '{suite.task_id}': {'; '.join(issues)}"
                    )

                generator.persist_task_test_artifacts(
                    suite=suite,
                    output_dir=output_dir,
                    overwrite=args.overwrite,
                )
                generated_suites.append(suite)

                if not args.skip_validation:
                    patch_path = solutions_dir / spec.task_id / "implementation.patch"
                    g1_res, g2_res = runner.run_validation(
                        suite=suite,
                        solution_patch_path=patch_path if patch_path.is_file() else None,
                    )
                    validation_results.append(g1_res)
                    if g2_res:
                        validation_results.append(g2_res)

            # Persist summary reports
            serialize_generation_report(
                suites=generated_suites,
                repository=repo_def.id,
                base_commit=validated_sha,
                output_path=output_dir / "generation_report.json",
            )

            if validation_results:
                serialize_validation_report(
                    results=validation_results,
                    repository=repo_def.id,
                    base_commit=validated_sha,
                    output_path=output_dir / "validation_report.json",
                )

            if args.json:
                out = {
                    "repository": repo_def.id,
                    "commit_sha": validated_sha,
                    "suites_generated": len(generated_suites),
                    "suites": [s.to_dict() for s in generated_suites],
                    "validations": [v.to_dict() for v in validation_results],
                }
                print(serialize_json_deterministic(out))
            else:
                print("============================================================")
                print("FEATURE TEST GENERATION: SUCCESS")
                print("============================================================")
                print(f"Repository ID:       {repo_def.id}")
                print(f"Commit SHA:          {validated_sha}")
                print(f"Engine Version:      v{FeatureTestGenerator.GENERATOR_VERSION}")
                print(f"Specs Evaluated:     {len(specs)}")
                print(f"Suites Generated:    {len(generated_suites)}")
                print(f"Total Test Cases:    {sum(len(s.cases) for s in generated_suites)}")
                print(f"Output Directory:    {output_dir}")
                print("============================================================")
                print("GENERATED FEATURE TEST SUITES:")
                for suite in generated_suites:
                    print(f"  [{suite.task_id}] {suite.test_module_filename}")
                    print(f"    Cases Count:    {len(suite.cases)}")
                    print(f"    Checksum:       sha256:{suite.checksum_sha256[:16]}...")
                    print(f"    Requirements:   {len(suite.covered_requirements)} covered")
                    print(f"    Edge Cases:     {len(suite.covered_edge_cases)} covered")

                if validation_results:
                    print("============================================================")
                    print("VALIDATION SUMMARY (G1 NOP & G2 ORACLE):")
                    for v in validation_results:
                        status_str = "PASS" if v.passed else "FAIL"
                        print(f"  [{v.task_id}] {v.phase}: {status_str} (exit {v.exit_code}, passed {v.passed_count}, failed {v.failed_count})")
                print("============================================================")
            return 0
        except TaskFactoryError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
            return 1

    elif args.command == "validate":
        tasks_dir = Path(args.tasks_dir).resolve() if args.tasks_dir else cfg.tasks_dir.resolve()
        if args.workspace:
            w_path = Path(args.workspace).resolve()
            if (w_path / "click").is_dir():
                intake_dir = w_path / "click"
            elif (w_path / "intake" / "click").is_dir():
                intake_dir = w_path / "intake" / "click"
            else:
                intake_dir = w_path
        else:
            intake_dir = (cfg.intake_dir / "click").resolve()

        output_file = (
            Path(args.output).resolve()
            if args.output
            else (cfg.workspace_root / "validation" / "validation_report.json").resolve()
        )

        repo_id = getattr(args, "repo", None) or cfg.default_repo
        commit_target = getattr(args, "commit", None) or cfg.pinned_commits.get(repo_id, "")

        try:
            engine = QualityValidationEngine(
                workspace_root=cfg.workspace_root,
                tasks_dir=tasks_dir,
                intake_dir=intake_dir,
                python_bin=sys.executable if cfg.python_bin == "python" else cfg.python_bin,
                timeout_seconds=cfg.timeout_seconds,
                repo_id=repo_id,
                commit_sha=commit_target,
            )

            options: Dict[str, Any] = {
                "fast_baseline": args.fast_baseline,
                "skip_baseline_regression": args.skip_baseline_regression,
                "enable_mutation_testing": args.enable_mutation_testing,
                "enable_blind_solver": args.enable_blind_solver,
                "repo_id": repo_id,
            }
            if getattr(args, "g4_private_dir", None):
                options["g4_private_dir"] = str(Path(args.g4_private_dir).resolve())
            if args.enable_mutation_testing:
                from task_factory.validation.mutation import DiffScopedMutationEngine

                options["mutation_engine"] = DiffScopedMutationEngine()
            if args.enable_blind_solver:
                from task_factory.validation.blind_sandbox import (
                    G4_IMAGE_DIGEST_ENV_VAR,
                    DockerG4SandboxRunner,
                )
                from task_factory.validation.blind_solver import GeminiBlindSolver

                options["blind_sandbox_runner"] = DockerG4SandboxRunner(
                    expected_image_digest=(
                        getattr(args, "g4_image_digest", None)
                        or os.environ.get(G4_IMAGE_DIGEST_ENV_VAR)
                        or None
                    ),
                    provenance_path=(cfg.workspace_root / "validation" / "g4_image_provenance.json").resolve(),
                    require_image_digest=True,
                )
                options["blind_solver"] = GeminiBlindSolver(
                    extra_redact_paths=[
                        str(cfg.workspace_root.resolve()),
                        str(tasks_dir),
                        str(intake_dir),
                    ]
                )

            report = engine.validate_all(task_filter=args.task, options=options)
            write_validation_report_atomic(output_file, report, overwrite=True)
            if not args.output and repo_id and commit_target:
                isolated_file = (cfg.workspace_root / "validation" / repo_id / commit_target / "validation_report.json").resolve()
                write_validation_report_atomic(isolated_file, report, overwrite=True)

            if args.json:
                print(serialize_validation_json(report.to_dict()))
            else:
                print("============================================================")
                print(f"QUALITY VALIDATION ORCHESTRATION: {report.summary['overall_status']}")
                print("============================================================")
                print(f"Report ID:          {report.report_id}")
                print(f"Engine Version:     v{report.engine_version}")
                print(f"Harbor Version:     {report.harbor_version}")
                print(f"Tasks Evaluated:    {report.summary['total_tasks_evaluated']}")
                print(f"Passed Tasks:       {report.summary['passed_tasks_count']}")
                print(f"Failed Tasks:       {report.summary['failed_tasks_count']}")
                print(f"Report File:        {output_file}")
                print("============================================================")
                print("TASK RESULTS:")
                for task_res in report.task_results:
                    manifest = task_res.task_manifest
                    print(f"  [{manifest.task_name}] {task_res.overall_state.value}")
                    print(f"    Directory:      {manifest.task_id}")
                    print(f"    Tests Count:    {manifest.test_count}")
                    print(f"    Package Hash:   {manifest.package_hash[:16]}...")
                    print("    Gates:")
                    for gid, gr in task_res.gate_results.items():
                        mand_str = "MANDATORY" if gr.is_mandatory else "OPTIONAL"
                        res_str = gr.state.value
                        print(f"      {gid} ({gr.gate_name}) [{mand_str}]: {res_str} ({gr.duration_seconds}s)")
                        if gr.failure_message:
                            print(f"        Failure: {gr.failure_message}")
                print("============================================================")

            return 0 if report.summary["failed_tasks_count"] == 0 else 1
        except TaskFactoryError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
            return 1

    elif args.command == "certify-g4":
        from task_factory.validation.g4_certification import (
            CertificationStatus,
            G4CertificationHarness,
            write_certification_reports,
        )

        commit_target = cfg.pinned_commits.get(cfg.default_repo, "934813e4d421071a1b3db3973c02fe2721359a6e")
        intake_dir = (
            Path(args.intake_dir).resolve()
            if getattr(args, "intake_dir", None)
            else (cfg.intake_dir / cfg.default_repo).resolve()
        )
        harness = G4CertificationHarness(
            workspace_root=cfg.workspace_root,
            intake_dir=intake_dir,
            dockerfile_path=Path(args.dockerfile).resolve(),
            image_ref=args.image_ref,
            expected_image_digest=getattr(args, "expected_image_digest", None),
            base_image_digest=getattr(args, "base_image_digest", None),
            provenance_path=Path(args.provenance_path).resolve() if getattr(args, "provenance_path", None) else None,
            build_image=bool(getattr(args, "build_image", False)),
            base_commit=commit_target,
        )
        report, private_traces = harness.run()
        out_dir = (
            Path(args.output_dir).resolve()
            if getattr(args, "output_dir", None)
            else (cfg.workspace_root / "validation" / "g4_certification" / report.cert_run_id).resolve()
        )
        priv_dir = (
            Path(args.private_dir).resolve()
            if getattr(args, "private_dir", None)
            else (cfg.workspace_root / "validation" / "private" / "g4_certification").resolve()
        )
        json_path, md_path, priv_path = write_certification_reports(
            report,
            private_traces,
            output_dir=out_dir,
            private_dir=priv_dir,
        )
        if args.json:
            print(serialize_validation_json(report.to_dict()))
        else:
            print(f"G4 LINUX DOCKER CERTIFICATION: {report.status.value}")
            print(f"  Run ID:             {report.cert_run_id}")
            print(f"  Execution Mode:     {report.execution_mode}")
            print(f"  Live Certified:     {report.live_certification_verified}")
            print(f"  Public JSON:        {json_path}")
            print(f"  Summary Markdown:   {md_path}")
            print(f"  Private Trace JSON: {priv_path}")
            if report.failure_diagnostics:
                print("  Diagnostics:")
                for diag in report.failure_diagnostics:
                    print(f"    - {diag}")
        if report.status == CertificationStatus.PASS and report.live_certification_verified:
            return 0
        if report.status == CertificationStatus.BLOCKED:
            return 2
        return 1

    elif args.command == "tasks":
        tasks_dir = Path(args.tasks_dir).resolve() if getattr(args, "tasks_dir", None) else cfg.tasks_dir.resolve()
        if not tasks_dir.is_dir():
            print(f"ERROR: Tasks directory not found: {tasks_dir}", file=sys.stderr)
            return 1

        engine = QualityValidationEngine(workspace_root=cfg.workspace_root, tasks_dir=tasks_dir)

        if args.tasks_action == "list":
            manifests = engine.discover_benchmark_tasks()
            if args.json:
                data = [m.to_dict() for m in manifests]
                print(json.dumps(data, indent=2))
            else:
                print("============================================================")
                print(f"BENCHMARK TASKS ({len(manifests)} discovered)")
                print("============================================================")
                for m in manifests:
                    print(f"  * {m.task_id}")
                    print(f"      Name:         {m.task_name}")
                    print(f"      Schema:       {m.schema_version}")
                    print(f"      Base Commit:  {m.base_commit[:16]}...")
                    print(f"      Tests:        {m.test_count} ({m.test_hash[:12]}...)")
                    print(f"      Package Hash: {m.package_hash[:16]}...")
                print("============================================================")
            return 0

        elif args.tasks_action == "info":
            target = args.task_name
            manifests = engine.discover_benchmark_tasks(task_filter=target)
            if not manifests:
                print(f"ERROR: Benchmark task not found: {target}", file=sys.stderr)
                return 1

            m = manifests[0]
            if args.json:
                print(json.dumps(m.to_dict(), indent=2))
            else:
                print("============================================================")
                print(f"TASK DETAILS: {m.task_id}")
                print("============================================================")
                print(f"Name:                   {m.task_name}")
                print(f"Directory:              {m.task_dir}")
                print(f"Schema Version:         {m.schema_version}")
                print(f"Base Pinned Commit:     {m.base_commit}")
                print(f"Instruction Word Count: {m.instruction_word_count}")
                print(f"Test Count:             {m.test_count}")
                print(f"Per-File Test Breakdown:")
                for fname, cnt in m.per_file_test_counts.items():
                    print(f"  - {fname}: {cnt}")
                print(f"Composite Test Hash:    {m.test_hash}")
                print(f"Patch Hash:             {m.patch_hash}")
                print(f"Package Hash:           {m.package_hash}")
                print("============================================================")
            return 0

    elif args.command == "config":
        if args.config_action == "show":
            if args.json:
                print(json.dumps(cfg.to_dict(), indent=2))
            else:
                print("============================================================")
                print("TASK FACTORY CONFIGURATION")
                print("============================================================")
                print(f"Config Source:      {cfg.config_source or 'Default Settings'}")
                print(f"Workspace Root:     {cfg.workspace_root}")
                print(f"Tasks Directory:    {cfg.tasks_dir}")
                print(f"Intake Directory:   {cfg.intake_dir}")
                print(f"Default Repository: {cfg.default_repo}")
                print(f"Python Executable:  {cfg.python_bin}")
                print(f"Timeout Seconds:    {cfg.timeout_seconds}s")
                print("Pinned Commits:")
                for r_id, sha in cfg.pinned_commits.items():
                    print(f"  - {r_id}: {sha}")
                print("============================================================")
            return 0
        elif args.config_action == "validate":
            is_valid, errors, resolved_cfg = validate_configuration(config_path=cfg_path)
            status_str = "VALID" if is_valid else "INVALID"
            cfg_source = (resolved_cfg.config_source if resolved_cfg else None) or cfg_path or "Default Settings"

            if args.json:
                print(json.dumps({
                    "status": status_str,
                    "config_source": cfg_source,
                    "errors": errors,
                    "config": resolved_cfg.to_dict() if resolved_cfg else None,
                }, indent=2))
            else:
                print("============================================================")
                print(f"CONFIGURATION INTEGRITY: {status_str}")
                print("============================================================")
                print(f"Config Source:  {cfg_source}")
                if errors:
                    for err in errors:
                        print(f"  - ERROR: {err}")
                else:
                    print("  * All configured paths and approved repositories are valid.")
                print("============================================================")
            return 0 if is_valid else 1

    elif args.command == "knowledge":
        from task_factory.agent import (
            ContextRetriever,
            KnowledgeLayer,
            get_knowledge_base,
            get_or_build_repository_index,
            is_repository_index_stale,
        )

        store_path = (cfg.workspace_root / "knowledge" / "knowledge_store.json").resolve()
        kb = get_knowledge_base(store_path=store_path)
        idx = get_or_build_repository_index(workspace_root=cfg.workspace_root)
        kb.sync_repository_index(idx)

        def _parse_layer(val: str | None) -> KnowledgeLayer | None:
            if not val:
                return None
            return KnowledgeLayer(val.strip().lower())

        try:
            if args.knowledge_action == "stats":
                stats = kb.get_stats()
                if args.json:
                    print(json.dumps(stats, indent=2))
                else:
                    print("============================================================")
                    print("REPOMIND KNOWLEDGE BASE STATISTICS")
                    print("============================================================")
                    print(f"Total Records:   {stats['total_records']}")
                    print(f"Store Path:      {stats['store_path']}")
                    print(f"Stale Records:   {stats['stale_records_count']}")
                    print("By Layer:")
                    for layer_name, count in sorted(stats["by_layer"].items()):
                        print(f"  - {layer_name}: {count}")
                    print("Packs:")
                    for p in stats["packs"]:
                        print(f"  * {p['pack_id']} v{p['version']} ({p['layer']}): {p['records']} records")
                    print("============================================================")
                return 0

            elif args.knowledge_action == "list":
                layer_enum = _parse_layer(getattr(args, "layer", None))
                records = kb.all_entries(layer=layer_enum)
                if args.json:
                    print(json.dumps([r.to_dict() for r in records], indent=2))
                else:
                    print(f"KNOWLEDGE RECORDS ({len(records)}):")
                    for r in records:
                        print(f"  * [{r.layer.value}] {r.key}: {r.title} (v{r.version})")
                return 0

            elif args.knowledge_action == "search":
                layer_enum = _parse_layer(getattr(args, "layer", None))
                retriever = ContextRetriever(knowledge_base=kb)
                res = retriever.retrieve(query=args.query, layer_filter=layer_enum)
                entries = res.diagnostics.selected_entries[: args.limit]
                if args.json:
                    print(json.dumps({
                        "entries": [e.to_dict() for e in entries],
                        "diagnostics": res.diagnostics.to_dict(),
                    }, indent=2))
                else:
                    print(f"SEARCH RESULTS ({len(entries)}, confidence={res.diagnostics.retrieval_confidence}):")
                    for e in entries:
                        print(f"  * [{e.layer}] {e.key} (score={e.score}): {e.title} [{e.source}]")
                return 0

            elif args.knowledge_action == "inspect":
                rec = kb.get_entry(args.key)
                if rec is None:
                    print(f"ERROR: Knowledge record not found: {args.key}", file=sys.stderr)
                    return 1
                if args.json:
                    print(json.dumps(rec.to_dict(), indent=2))
                else:
                    print(f"KEY:      {rec.key}")
                    print(f"LAYER:    {rec.layer.value}")
                    print(f"TITLE:    {rec.title}")
                    print(f"SOURCE:   {rec.source}")
                    print(f"VERSION:  {rec.version}")
                    print(f"SUMMARY:  {rec.summary}")
                    print(f"DETAILS:\n{rec.details}")
                return 0

            elif args.knowledge_action == "rebuild-index":
                rebuilt = get_or_build_repository_index(
                    workspace_root=cfg.workspace_root,
                    force_refresh=True,
                )
                synced_count = kb.sync_repository_index(rebuilt)
                out_data = {
                    "repository": rebuilt.repo_name,
                    "branch": rebuilt.active_branch,
                    "head_commit": rebuilt.head_commit,
                    "modules_indexed": len(rebuilt.modules),
                    "test_files": len(rebuilt.test_files),
                    "repository_records_synced": synced_count,
                    "fingerprint": rebuilt.fingerprint,
                }
                if args.json:
                    print(json.dumps(out_data, indent=2))
                else:
                    print(f"Rebuilt repository index for '{rebuilt.repo_name}': {len(rebuilt.modules)} modules, {len(rebuilt.test_files)} test files, {synced_count} KB records synced.")
                return 0

            elif args.knowledge_action == "check-stale":
                stale_recs = kb.check_stale_records()
                ws_stale = is_repository_index_stale(idx)
                out_data = {
                    "workspace_index_stale": ws_stale,
                    "stale_records_count": len(stale_recs),
                    "stale_keys": [r.key for r in stale_recs],
                }
                if args.json:
                    print(json.dumps(out_data, indent=2))
                else:
                    print(f"Workspace index stale: {ws_stale}; Stale KB records: {len(stale_recs)}")
                return 0

            elif args.knowledge_action == "export":
                layer_enum = _parse_layer(getattr(args, "layer", None))
                out_path = kb.export_json(Path(args.output_path).resolve(), layer=layer_enum)
                print(f"Exported knowledge base to {out_path}")
                return 0
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    elif args.command in ("chat", "agent"):
        from task_factory.agent import run_agent_repl
        provider = "mock" if getattr(args, "mock_agent", False) else args.provider
        return run_agent_repl(
            provider_name=provider,
            api_key=args.api_key,
            model_name=getattr(args, "model", None),
            config=cfg,
            single_prompt=args.prompt,
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
