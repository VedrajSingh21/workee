"""
Command-line interface for Coding Task Factory.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict

from task_factory.analyzers import ClickAnalyzer, serialize_analysis_result, write_analysis_result_atomic
from task_factory.cli_handlers import (
    handle_audience,
    handle_chat_agent,
    handle_config_show,
    handle_config_validate,
    handle_cto,
    handle_fix,
    handle_gaps,
    handle_help,
    handle_improve,
    handle_knowledge,
    handle_package,
    handle_pr_review,
    handle_quality,
    handle_scan_or_explain,
    handle_setup,
    handle_tasks,
    handle_team,
    handle_test_gen,
)
from task_factory.config import ConfigurationError, load_config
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
        choices=["mock", "gemini", "github", "copilot", "openai", "openrouter", "ollama", "local", "workee-core", "workee-neural"],
        help="Model provider to use (defaults to 'mock'; 'github'/'copilot' uses GITHUB_TOKEN, 'gemini' uses GEMINI_API_KEY)",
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
        choices=["mock", "gemini", "github", "copilot", "openai", "openrouter", "ollama", "local", "workee-core", "workee-neural"],
        help="Model provider to use (defaults to 'mock'; 'github'/'copilot' uses GITHUB_TOKEN, 'gemini' uses GEMINI_API_KEY)",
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
        default=None,
        help="Maximum number of files to scan (default: from .workee.toml or 5000)",
    )
    scan_parser.add_argument(
        "--max-depth",
        type=int,
        default=None,
        help="Maximum directory traversal depth (default: from .workee.toml or 12)",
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
        default=None,
        help="Maximum number of files to scan (default: from .workee.toml or 5000)",
    )
    explain_parser.add_argument(
        "--max-depth",
        type=int,
        default=None,
        help="Maximum directory traversal depth (default: from .workee.toml or 12)",
    )

    # quality subcommand (report-only local or GitHub URL code quality analysis)
    quality_parser = subparsers.add_parser(
        "quality",
        help="Run report-only code quality, hygiene, and bug analysis on a local folder or GitHub URL.",
        description="Run report-only code quality, hygiene, and bug analysis on a local folder or GitHub URL.",
    )
    quality_parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Local project directory or https://github.com/<owner>/<repo> URL (default: '.')",
    )
    quality_parser.add_argument(
        "--json",
        action="store_true",
        help="Output structured quality report as JSON",
    )
    quality_parser.add_argument(
        "--provider",
        choices=["mock", "gemini", "github", "copilot", "openai", "openrouter", "ollama", "local", "workee-core", "workee-neural"],
        default=None,
        help="Optional AI review provider (auto-detects GEMINI_API_KEY or GITHUB_TOKEN; default: mock/offline)",
    )
    quality_parser.add_argument(
        "--api-key",
        default=None,
        help="Optional Gemini API key (or set GEMINI_API_KEY)",
    )
    quality_parser.add_argument(
        "--model",
        default=None,
        help="Optional Gemini model name",
    )
    quality_parser.add_argument(
        "--run-tests",
        action="store_true",
        help="Opt in to executing the target repository's pytest suite",
    )
    quality_parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm test execution on remote GitHub repositories",
    )
    quality_parser.add_argument(
        "--output",
        default=None,
        help="Optional file path to save the quality report",
    )
    quality_parser.add_argument(
        "--max-files",
        type=int,
        default=None,
        help="Maximum number of files to scan (default: from .workee.toml or 5000)",
    )
    quality_parser.add_argument(
        "--max-depth",
        type=int,
        default=None,
        help="Maximum directory traversal depth (default: from .workee.toml or 12)",
    )

    # test-gen subcommand (automatic local pytest generation & execution)
    testgen_parser = subparsers.add_parser(
        "test-gen",
        help="Generate unit, contract, and negative pytest cases for a local Python project.",
        description="Generate unit, contract, and negative pytest cases for a local Python project.",
    )
    testgen_parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Local project directory (default: '.')",
    )
    testgen_parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory to write generated tests when --write is set (default: <project>/tests/generated)",
    )
    testgen_parser.add_argument(
        "--write",
        action="store_true",
        help="Write generated test files to disk (default: preview/sandbox only)",
    )
    testgen_parser.add_argument(
        "--run",
        action="store_true",
        help="Execute generated tests with pytest and report actual results",
    )
    testgen_parser.add_argument(
        "--max-targets",
        type=int,
        default=8,
        help="Maximum number of modules to generate tests for (default: 8)",
    )
    testgen_parser.add_argument(
        "--json",
        action="store_true",
        help="Output structured test generation report as JSON",
    )
    testgen_parser.add_argument(
        "--max-files",
        type=int,
        default=None,
        help="Maximum number of files to scan (default: from .workee.toml or 5000)",
    )
    testgen_parser.add_argument(
        "--max-depth",
        type=int,
        default=None,
        help="Maximum directory traversal depth (default: from .workee.toml or 12)",
    )

    # gaps subcommand (technical gap analysis & feature discovery)
    gaps_parser = subparsers.add_parser(
        "gaps",
        help="Run technical gap analysis and real-world feature discovery on a local folder or GitHub URL.",
        description="Run technical gap analysis and real-world feature discovery on a local folder or GitHub URL.",
    )
    gaps_parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Local project directory or https://github.com/<owner>/<repo> URL (default: '.')",
    )
    gaps_parser.add_argument(
        "--provider",
        choices=["mock", "gemini", "github", "copilot", "openai", "openrouter", "ollama", "local", "workee-core", "workee-neural"],
        default=None,
        help="Optional AI provider (auto-detects GEMINI_API_KEY or GITHUB_TOKEN; default: mock/offline)",
    )
    gaps_parser.add_argument("--api-key", default=None, help="Optional API key")
    gaps_parser.add_argument("--model", default=None, help="Optional model name")
    gaps_parser.add_argument("--json", action="store_true", help="Output structured report as JSON")
    gaps_parser.add_argument("--max-files", type=int, default=None, help="Max files to scan")
    gaps_parser.add_argument("--max-depth", type=int, default=None, help="Max traversal depth")

    # audience subcommand (AI-simulated user persona evaluation)
    audience_parser = subparsers.add_parser(
        "audience",
        help="Run AI-simulated audience persona evaluation (labeled [SIMULATED]) on a local folder or GitHub URL.",
        description="Run AI-simulated audience persona evaluation (labeled [SIMULATED]) on a local folder or GitHub URL.",
    )
    audience_parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Local project directory or https://github.com/<owner>/<repo> URL (default: '.')",
    )
    audience_parser.add_argument(
        "--provider",
        choices=["mock", "gemini", "github", "copilot", "openai", "openrouter", "ollama", "local", "workee-core", "workee-neural"],
        default=None,
        help="Optional AI provider (auto-detects GEMINI_API_KEY or GITHUB_TOKEN; default: mock/offline)",
    )
    audience_parser.add_argument("--api-key", default=None, help="Optional API key")
    audience_parser.add_argument("--model", default=None, help="Optional model name")
    audience_parser.add_argument("--json", action="store_true", help="Output structured report as JSON")
    audience_parser.add_argument("--max-files", type=int, default=None, help="Max files to scan")
    audience_parser.add_argument("--max-depth", type=int, default=None, help="Max traversal depth")

    # cto subcommand (interactive AI CTO pre-loaded with project context)
    cto_parser = subparsers.add_parser(
        "cto",
        help="Start an interactive AI CTO session pre-loaded with analysis of a local folder or GitHub URL.",
        description="Start an interactive AI CTO session pre-loaded with analysis of a local folder or GitHub URL.",
    )
    cto_parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Local project directory or https://github.com/<owner>/<repo> URL (default: '.')",
    )
    cto_parser.add_argument(
        "--provider",
        choices=["mock", "gemini", "github", "copilot", "openai", "openrouter", "ollama", "local", "workee-core", "workee-neural"],
        default=None,
        help="AI provider for CTO chat (auto-detects GEMINI_API_KEY or GITHUB_TOKEN; default: mock)",
    )
    cto_parser.add_argument("--api-key", default=None, help="Optional API key")
    cto_parser.add_argument("--model", default=None, help="Optional model name")
    cto_parser.add_argument("--max-files", type=int, default=None, help="Max files to scan")
    cto_parser.add_argument("--max-depth", type=int, default=None, help="Max traversal depth")

    # package subcommand (Phase 5: reproducible development task packages)
    package_parser = subparsers.add_parser(
        "package",
        help="Emit a complete, reproducible development task package for a local folder or GitHub URL.",
        description="Emit a complete, reproducible development task package for a local folder or GitHub URL.",
    )
    package_parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Local project directory or https://github.com/<owner>/<repo> URL (default: '.')",
    )
    package_parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory where the task package folder will be created (default: ./workee_packages)",
    )
    package_parser.add_argument(
        "--finding-index",
        type=int,
        default=0,
        help="0-based index of the prioritized finding/gap to package (default: 0)",
    )
    package_parser.add_argument(
        "--provider",
        choices=["mock", "gemini", "github", "copilot", "openai", "openrouter", "ollama", "local", "workee-core", "workee-neural"],
        default=None,
        help="Optional AI provider (auto-detects GITHUB_TOKEN or GEMINI_API_KEY; default: mock)",
    )
    package_parser.add_argument("--api-key", default=None, help="Optional API key")
    package_parser.add_argument("--model", default=None, help="Optional model name")
    package_parser.add_argument("--json", action="store_true", help="Output structured package result as JSON")
    package_parser.add_argument("--max-files", type=int, default=None, help="Max files to scan")
    package_parser.add_argument("--max-depth", type=int, default=None, help="Max traversal depth")

    # setup subcommand (one-time AI CTO credential setup)
    setup_parser = subparsers.add_parser(
        "setup",
        help="Configure Workee AI CTO credentials once for all sessions.",
        description="Configure Workee AI CTO credentials once for all sessions.",
    )
    setup_parser.add_argument("--token", default=None, help="Access token to save securely")
    setup_parser.add_argument(
        "--backend",
        choices=["copilot", "github", "gemini", "openai", "openrouter", "ollama"],
        default="copilot",
        help="Token type (auto-detected for Gemini 'AIza...' keys; default: copilot)",
    )
    setup_parser.add_argument("--clear", action="store_true", help="Remove saved credentials")

    # fix subcommand (Phase 6: permission-gated Plan -> Edit -> Test -> Verify loop)
    fix_parser = subparsers.add_parser(
        "fix",
        help="Propose, confirm, apply, and verify a surgical fix on a local project.",
        description="Propose, confirm, apply, and verify a surgical fix on a local project.",
    )
    fix_parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Local project directory to fix (default: '.')",
    )
    fix_parser.add_argument("--issue", default=None, help="Optional keyword to select a specific finding")
    fix_parser.add_argument("--yes", action="store_true", help="Approve applying the synthesized fix without interactive prompt")
    fix_parser.add_argument(
        "--provider",
        choices=["mock", "gemini", "github", "copilot", "openai", "openrouter", "ollama", "local", "workee-core", "workee-neural"],
        default=None,
        help="Optional AI provider",
    )
    fix_parser.add_argument("--api-key", default=None, help="Optional API key")
    fix_parser.add_argument("--model", default=None, help="Optional model name")
    fix_parser.add_argument("--json", action="store_true", help="Output structured fix report as JSON")
    fix_parser.add_argument("--max-files", type=int, default=None, help="Max files to scan")
    fix_parser.add_argument("--max-depth", type=int, default=None, help="Max traversal depth")

    # team subcommand (multi-agent CTO orchestrator)
    team_parser = subparsers.add_parser(
        "team",
        help="Run specialized Architect, Auditor, Test Engineer, and Strategist agents on a target.",
        description="Run specialized Architect, Auditor, Test Engineer, and Strategist agents on a target.",
    )
    team_parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Local project directory or https://github.com/<owner>/<repo> URL (default: '.')",
    )
    team_parser.add_argument(
        "--provider",
        choices=["mock", "gemini", "github", "copilot", "openai", "openrouter", "ollama", "local", "workee-core", "workee-neural"],
        default=None,
        help="Optional AI provider",
    )
    team_parser.add_argument("--api-key", default=None, help="Optional API key")
    team_parser.add_argument("--model", default=None, help="Optional model name")
    team_parser.add_argument("--run-tests", action="store_true", help="Execute generated pytest suites")
    team_parser.add_argument("--no-audience", action="store_true", help="Skip simulated audience evaluation")
    team_parser.add_argument("--json", action="store_true", help="Output structured team report as JSON")
    team_parser.add_argument("--max-files", type=int, default=None, help="Max files to scan")
    team_parser.add_argument("--max-depth", type=int, default=None, help="Max traversal depth")

    improve_parser = subparsers.add_parser(
        "improve", help="Run the specialist team and AI CTO improvement plan; apply reviewed local edits optionally.",
    )
    improve_parser.add_argument("target", nargs="?", default=".")
    improve_parser.add_argument("--apply", action="store_true", help="Review and apply an exact bounded local plan")
    improve_parser.add_argument("--yes", action="store_true", help="Explicitly approve the complete exact local plan")
    improve_parser.add_argument("--run-tests", action="store_true", help="Execute trusted local pytest after applying; rollback planned edits on failure")
    improve_parser.add_argument("--max-changes", type=int, default=3)
    improve_parser.add_argument("--provider", choices=["mock","gemini","github","copilot","openai","openrouter","ollama","local","workee-core","workee-neural"], default=None)
    improve_parser.add_argument("--api-key", default=None)
    improve_parser.add_argument("--model", default=None)
    improve_parser.add_argument("--max-files", type=int, default=None)
    improve_parser.add_argument("--max-depth", type=int, default=None)
    improve_parser.add_argument("--json", action="store_true")

    # Local trained role-routing model and evaluation.
    model_parser = subparsers.add_parser("model", help="Inspect, train, evaluate or use Workee's local learned role router.")
    model_sub = model_parser.add_subparsers(dest="model_action", required=True)
    model_sub.add_parser("report", help="Show shipped local model training and held-out evaluation.")
    route_parser = model_sub.add_parser("route", help="Predict a role without executing anything.")
    route_parser.add_argument("request")
    route_parser.add_argument("--artifact", type=Path, default=None)
    train_parser = model_sub.add_parser("train", help="Train reproducibly on the shipped authored split.")
    train_parser.add_argument("--output", type=Path, required=True)
    eval_parser = model_sub.add_parser("evaluate", help="Evaluate an existing artifact on held-out rows.")
    eval_parser.add_argument("--artifact", type=Path, default=None)
    neural_parser = model_sub.add_parser("neural-route", help="Score role labels using optional local LoRA adapter.")
    neural_parser.add_argument("request")
    neural_parser.add_argument("--base", type=Path, required=True)
    neural_parser.add_argument("--adapter", type=Path, default=None)
    model_sub.add_parser("neural-report", help="Show experimental adapter training/evaluation metadata without loading weights.")
    neural_eval = model_sub.add_parser("neural-evaluate", help="Evaluate the local adapter on the held-out partition.")
    neural_eval.add_argument("--base", type=Path, required=True)
    neural_eval.add_argument("--adapter", type=Path, default=None)

    # pr-review subcommand (diff-scoped Pull Request reviewer)
    pr_parser = subparsers.add_parser(
        "pr-review",
        help="Run diff-scoped AST, security, and quality review for a Pull Request.",
        description="Run diff-scoped AST, security, and quality review for a Pull Request.",
    )
    pr_parser.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Local git repository directory (default: '.')",
    )
    pr_parser.add_argument("--base-ref", default="origin/main", help="Git base ref (default: origin/main)")
    pr_parser.add_argument("--head-ref", default="HEAD", help="Git head ref (default: HEAD)")
    pr_parser.add_argument(
        "--fail-on",
        choices=["CRITICAL", "HIGH", "MEDIUM", "LOW"],
        default=None,
        help="Exit non-zero if changed-file findings meet or exceed this severity",
    )
    pr_parser.add_argument(
        "--provider",
        choices=["mock", "gemini", "github", "copilot", "openai", "openrouter", "ollama", "local", "workee-core", "workee-neural"],
        default=None,
        help="Optional AI provider",
    )
    pr_parser.add_argument("--api-key", default=None, help="Optional API key")
    pr_parser.add_argument("--model", default=None, help="Optional model name")
    pr_parser.add_argument("--json", action="store_true", help="Output structured PR review report as JSON")
    pr_parser.add_argument("--max-files", type=int, default=None, help="Max files to scan")
    pr_parser.add_argument("--max-depth", type=int, default=None, help="Max traversal depth")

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
        from task_factory.intelligence import resolve_quality_provider
        env_provider = (
            os.environ.get("WORKEE_PROVIDER")
            or os.environ.get("REPOMIND_PROVIDER")
            or ""
        ).strip().lower()
        default_provider = env_provider or resolve_quality_provider(None, None)
        # Each configured provider chooses its own model; do not send a Gemini
        # model name to a local or OpenAI-compatible provider.
        default_model = None
        return run_agent_repl(
            provider_name=default_provider,
            model_name=default_model,
            config=cfg,
        )

    parser = build_parser(prog=prog)

    # Handle 'help' or 'help <subcommand>' explicitly
    if argv and argv[0] == "help":
        return handle_help(argv, parser)

    args = parser.parse_args(argv)

    if args.command == "help":
        cmd_target = getattr(args, "subcommand", None)
        return handle_help(["help", cmd_target] if cmd_target else ["help"], parser)

    cfg_path = getattr(args, "config_path", None)

    if args.command in ("scan", "explain"):
        return handle_scan_or_explain(args, cfg_path)

    if args.command == "quality":
        return handle_quality(args, cfg_path)

    if args.command == "test-gen":
        return handle_test_gen(args, cfg_path)

    if args.command == "gaps":
        return handle_gaps(args, cfg_path)

    if args.command == "audience":
        return handle_audience(args, cfg_path)

    if args.command == "cto":
        return handle_cto(args, cfg_path)

    if args.command == "package":
        return handle_package(args, cfg_path)

    if args.command == "setup":
        return handle_setup(args, cfg_path)

    if args.command == "fix":
        return handle_fix(args, cfg_path)

    if args.command == "team":
        return handle_team(args, cfg_path)

    if args.command == "improve":
        return handle_improve(args, cfg_path)

    if args.command == "model":
        from task_factory.model.cli import handle_model
        return handle_model(args)

    if args.command == "pr-review":
        return handle_pr_review(args, cfg_path)

    # config validate handles its own multi-error collection and formatting
    if args.command == "config" and getattr(args, "config_action", None) == "validate":
        return handle_config_validate(args, cfg_path)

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
            intake_service.validate_checkout_provenance(
                repo_id=repo_def.id,
                commit_sha=validated_sha,
                checkout_dir=checkout_dir,
            )

            analyzer = ClickAnalyzer()
            analyze_res = analyzer.analyze(checkout_dir=checkout_dir, repo_id=repo_def.id, commit_sha=validated_sha)

            output_path = (
                Path(args.output).resolve()
                if args.output
                else (cfg.workspace_root / "analysis" / repo_def.id / validated_sha / "analysis.json").resolve()
            )
            write_analysis_result_atomic(output_path, analyze_res)

            if args.json:
                print(serialize_analysis_result(analyze_res))
            else:
                print("============================================================")
                print("REPOSITORY ANALYSIS: SUCCESS")
                print("============================================================")
                print(f"Repository ID:       {analyze_res.repository.repository_id}")
                print(f"Commit SHA:          {analyze_res.repository.commit_sha}")
                print(f"Analyzer Name:       {analyze_res.analyzer_name} (v{analyze_res.analyzer_version})")
                print(f"Total Modules:       {analyze_res.summary['total_modules']}")
                print(f"Total Classes:       {analyze_res.summary['total_classes']}")
                print(f"Functions & Methods: {analyze_res.summary['total_functions_and_methods']}")
                print(f"Public API Symbols:  {analyze_res.summary['public_symbols_count']}")
                print(f"Extension Points:    {analyze_res.summary['extension_points_count']}")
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
            intake_service.validate_checkout_provenance(
                repo_id=repo_def.id,
                commit_sha=validated_sha,
                checkout_dir=checkout_dir,
            )

            # Generate or reuse Phase 5B AST Analysis
            analyzer = ClickAnalyzer()
            analysis_result = analyzer.analyze(checkout_dir=checkout_dir, repo_id=repo_def.id, commit_sha=validated_sha)

            # Execute discovery
            discover_engine = DiscoveryEngine(checkout_dir=checkout_dir)
            discover_report = discover_engine.discover(analysis_result)

            output_path = (
                Path(args.output).resolve()
                if args.output
                else (cfg.workspace_root / "discovery" / repo_def.id / validated_sha / "opportunities.json").resolve()
            )
            write_discovery_report_atomic(output_path, discover_report, overwrite=args.overwrite)

            if args.json:
                print(serialize_discovery_report(discover_report))
            else:
                print("============================================================")
                print("FEATURE OPPORTUNITY DISCOVERY: SUCCESS")
                print("============================================================")
                print(f"Repository ID:       {discover_report.repository_id}")
                print(f"Commit SHA:          {discover_report.commit_sha}")
                print(f"Discovery Engine:    v{discover_report.discovery_engine_version}")
                print(f"Signals Extracted:   {discover_report.total_signals_extracted}")
                print(f"Hypotheses Evaluated:{discover_report.total_hypotheses_evaluated}")
                print(f"Accepted:            {discover_report.counts_by_status.get('ACCEPTED', 0)}")
                print(f"Rejected:            {discover_report.counts_by_status.get('REJECTED', 0)}")
                print(f"Uncertain:           {discover_report.counts_by_status.get('UNCERTAIN', 0)}")
                print(f"Manual Review:       {discover_report.counts_by_status.get('REQUIRES_MANUAL_REVIEW', 0)}")
                print(f"Report File:         {output_path}")
                print("============================================================")
                if discover_report.counts_by_status.get("ACCEPTED", 0) > 0:
                    print("ACCEPTED OPPORTUNITIES:")
                    for opp in discover_report.opportunities:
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
            spec_engine = TaskSpecificationEngine(checkout_dir=checkout_dir, intake_service=intake_service)
            spec_gen_report = spec_engine.generate_from_report(
                report_input=discovery_path,
                expected_repo_id=repo_def.id,
                expected_commit_sha=validated_sha,
            )

            output_path = (
                Path(args.output)
                if args.output
                else cfg.workspace_root / "task_specs" / repo_def.id / validated_sha / "task_specs.json"
            )
            write_task_specification_report_atomic(output_path, spec_gen_report, overwrite=args.overwrite)

            if args.json:
                print(serialize_task_specification_report(spec_gen_report))
            else:
                print("============================================================")
                print("TASK SPECIFICATION GENERATION: SUCCESS")
                print("============================================================")
                print(f"Repository ID:       {spec_gen_report.repository_id}")
                print(f"Commit SHA:          {spec_gen_report.commit_sha}")
                print(f"Engine Version:      v{spec_gen_report.specification_engine_version}")
                print(f"Opportunities Eval:  {spec_gen_report.total_opportunities_evaluated}")
                print(f"Specs Generated:     {spec_gen_report.specifications_generated_count}")
                print(f"Distinctness:        {spec_gen_report.distinctness_summary}")
                print(f"Report File:         {output_path}")
                print("============================================================")
                print("GENERATED SPECIFICATIONS:")
                for spec in spec_gen_report.specifications:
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
            sol_engine = ReferenceSolutionEngine(intake_service=intake_service)

            sol_report, patches = sol_engine.generate_solutions(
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

            val_map = {v.task_id: v for v in sol_report.validation_results}
            for solution in sol_report.solutions:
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
                report=sol_report,
                overwrite=args.overwrite,
            )

            if args.json:
                print(serialize_json_deterministic(sol_report.to_dict()))
            else:
                print("============================================================")
                print("REFERENCE SOLUTION GENERATION: SUCCESS")
                print("============================================================")
                print(f"Repository ID:       {sol_report.repository_id}")
                print(f"Commit SHA:          {sol_report.commit_sha}")
                print(f"Engine Version:      v{sol_report.engine_version}")
                print(f"Specs Evaluated:     {sol_report.total_specifications_evaluated}")
                print(f"Solutions Generated: {sol_report.solutions_generated_count}")
                print(f"Validated Cleanly:   {sol_report.solutions_validated_count}")
                print(f"Output Directory:    {output_dir}")
                print("============================================================")
                print("GENERATED SOLUTIONS:")
                for sol in sol_report.solutions:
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
            val_engine = QualityValidationEngine(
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

            val_report = val_engine.validate_all(task_filter=args.task, options=options)
            write_validation_report_atomic(output_file, val_report, overwrite=True)
            if not args.output and repo_id and commit_target:
                isolated_file = (cfg.workspace_root / "validation" / repo_id / commit_target / "validation_report.json").resolve()
                write_validation_report_atomic(isolated_file, val_report, overwrite=True)

            if args.json:
                print(serialize_validation_json(val_report.to_dict()))
            else:
                print("============================================================")
                print(f"QUALITY VALIDATION ORCHESTRATION: {val_report.summary['overall_status']}")
                print("============================================================")
                print(f"Report ID:          {val_report.report_id}")
                print(f"Engine Version:     v{val_report.engine_version}")
                print(f"Harbor Version:     {val_report.harbor_version}")
                print(f"Tasks Evaluated:    {val_report.summary['total_tasks_evaluated']}")
                print(f"Passed Tasks:       {val_report.summary['passed_tasks_count']}")
                print(f"Failed Tasks:       {val_report.summary['failed_tasks_count']}")
                print(f"Report File:        {output_file}")
                print("============================================================")
                print("TASK RESULTS:")
                for task_res in val_report.task_results:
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

            return 0 if val_report.summary["failed_tasks_count"] == 0 else 1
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
        cert_report, private_traces = harness.run()
        out_dir = (
            Path(args.output_dir).resolve()
            if getattr(args, "output_dir", None)
            else (cfg.workspace_root / "validation" / "g4_certification" / cert_report.cert_run_id).resolve()
        )
        priv_dir = (
            Path(args.private_dir).resolve()
            if getattr(args, "private_dir", None)
            else (cfg.workspace_root / "validation" / "private" / "g4_certification").resolve()
        )
        json_path, md_path, priv_path = write_certification_reports(
            cert_report,
            private_traces,
            output_dir=out_dir,
            private_dir=priv_dir,
        )
        if args.json:
            print(serialize_validation_json(cert_report.to_dict()))
        else:
            print(f"G4 LINUX DOCKER CERTIFICATION: {cert_report.status.value}")
            print(f"  Run ID:             {cert_report.cert_run_id}")
            print(f"  Execution Mode:     {cert_report.execution_mode}")
            print(f"  Live Certified:     {cert_report.live_certification_verified}")
            print(f"  Public JSON:        {json_path}")
            print(f"  Summary Markdown:   {md_path}")
            print(f"  Private Trace JSON: {priv_path}")
            if cert_report.failure_diagnostics:
                print("  Diagnostics:")
                for diag in cert_report.failure_diagnostics:
                    print(f"    - {diag}")
        if cert_report.status == CertificationStatus.PASS and cert_report.live_certification_verified:
            return 0
        if cert_report.status == CertificationStatus.BLOCKED:
            return 2
        return 1

    elif args.command == "tasks":
        return handle_tasks(args, cfg, sys.modules[__name__])

    elif args.command == "config":
        if args.config_action == "show":
            return handle_config_show(args, cfg)
        if args.config_action == "validate":
            return handle_config_validate(args, cfg_path)

    elif args.command == "knowledge":
        return handle_knowledge(args, cfg)

    elif args.command in ("chat", "agent"):
        return handle_chat_agent(args, cfg)

    return 0


if __name__ == "__main__":
    sys.exit(main())
