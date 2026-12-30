"""
Modular CLI command handlers extracted from `task_factory.cli`.

Handlers that instantiate legacy factory services accept `cli_ns` (the
`task_factory.cli` module) so existing unit-test mocks targeting
`task_factory.cli.<Symbol>` continue to intercept calls transparently.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

from task_factory.intelligence.llm_reviewer import select_cli_provider

from task_factory.config import (
    ConfigurationError,
    DEFAULT_CONFIG_FILES,
    DEFAULT_WORKEE_CONFIG_FILES,
    TaskFactoryConfig,
    load_config,
    load_workee_config,
    validate_configuration,
)


def handle_help(argv: list[str], parser: argparse.ArgumentParser) -> int:
    """Handle `workee help [subcommand [nested]]`."""
    target_parser = parser
    for target in argv[1:]:
        choices = next(
            (action.choices for action in target_parser._actions
             if isinstance(action, argparse._SubParsersAction)),
            {},
        )
        if target not in choices:
            available = ", ".join(sorted(choices)) or "none"
            print(
                f"ERROR: Unknown command '{target}' under {target_parser.prog}. "
                f"Available commands: {available}",
                file=sys.stderr,
            )
            return 1
        target_parser = choices[target]
    target_parser.print_help()
    return 0


def handle_scan_or_explain(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee scan` and `workee explain` using local-first config."""
    from task_factory.intelligence import (
        ProjectExplainer,
        ProjectScanner,
        format_explain_report,
        format_scan_report,
    )

    try:
        local_cfg = load_workee_config(
            config_path=cfg_path,
            cli_overrides={
                "max_files": getattr(args, "max_files", None),
                "max_depth": getattr(args, "max_depth", None),
            },
        )
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if local_cfg.max_scan_files < 1 or local_cfg.max_scan_depth < 1:
        print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
        return 1

    try:
        scanner = ProjectScanner(
            max_files=local_cfg.max_scan_files,
            max_depth=local_cfg.max_scan_depth,
        )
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


def handle_quality(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee quality <path-or-github-url>` (strictly report-only)."""
    from task_factory.agent.providers import ProviderError
    from task_factory.intelligence import (
        CodeQualityAnalyzer,
        GitHubIngestError,
        ProjectScanner,
        clone_github_sandbox,
        format_quality_report,
        is_github_url,
    )

    try:
        local_cfg = load_workee_config(
            config_path=cfg_path,
            cli_overrides={
                "max_files": getattr(args, "max_files", None),
                "max_depth": getattr(args, "max_depth", None),
                "provider": getattr(args, "provider", None),
                "model": getattr(args, "model", None),
            },
        )
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if local_cfg.max_scan_files < 1 or local_cfg.max_scan_depth < 1:
        print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
        return 1

    target = args.target
    run_tests = bool(getattr(args, "run_tests", False))
    effective_provider = select_cli_provider(
        getattr(args, "provider", None),
        getattr(args, "api_key", None),
    )

    if is_github_url(target) and run_tests:
        print(
            "ERROR: GitHub URL audits are read-only; --yes does not sandbox project code. Clone and inspect a trusted local checkout before executing tests.",
            file=sys.stderr,
        )
        return 1

    scanner = ProjectScanner(
        max_files=local_cfg.max_scan_files,
        max_depth=local_cfg.max_scan_depth,
    )
    analyzer = CodeQualityAnalyzer()

    try:
        if is_github_url(target):
            with clone_github_sandbox(target) as (repo_dir, _owner, _repo):
                scan_report = scanner.scan(repo_dir)
                report = analyzer.analyze(
                    repo_dir,
                    scan_report,
                    source_type="github",
                    target_label=target,
                    provider_name=effective_provider,
                    api_key=getattr(args, "api_key", None),
                    model_name=getattr(args, "model", None),
                    run_tests=run_tests,
                )
        else:
            scan_report = scanner.scan(target)
            report = analyzer.analyze(
                Path(scan_report.project_root),
                scan_report,
                source_type="local",
                target_label=target,
                provider_name=effective_provider,
                api_key=getattr(args, "api_key", None),
                model_name=getattr(args, "model", None),
                run_tests=run_tests,
            )
    except (
        GitHubIngestError,
        ProviderError,
        ValueError,
        FileNotFoundError,
        NotADirectoryError,
        PermissionError,
        OSError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    rendered = json.dumps(report.to_dict(), indent=2) if args.json else format_quality_report(report)
    print(rendered)

    out_path = getattr(args, "output", None)
    if out_path:
        from task_factory.intelligence import format_quality_markdown

        dest = Path(out_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not args.json and dest.suffix.lower() == ".md":
            dest.write_text(format_quality_markdown(report) + "\n", encoding="utf-8")
        else:
            dest.write_text(rendered + "\n", encoding="utf-8")

    return 0


def handle_config_validate(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Single canonical handler for `workee config validate`."""
    # A normal installed Workee CLI does not need the historical Click
    # benchmark checkout or its tasks directory. Validate those only for an
    # explicit legacy request or when a legacy config is actually selected.
    import tomllib
    legacy = bool(getattr(args, "legacy", False))
    candidates = DEFAULT_CONFIG_FILES if legacy else DEFAULT_WORKEE_CONFIG_FILES + DEFAULT_CONFIG_FILES
    selected = Path(cfg_path) if cfg_path else next((p for p in candidates if p.is_file()), None)
    if selected is not None and not legacy:
        try:
            config_data = tomllib.loads(selected.read_text(encoding="utf-8"))
            legacy = "workee" not in config_data or "task_factory" in config_data
        except (OSError, ValueError):
            # A malformed preferred local file must be reported, not hidden by
            # falling back to the unrelated legacy benchmark settings.
            legacy = selected.name not in {p.name for p in DEFAULT_WORKEE_CONFIG_FILES}
    selected_path = str(selected) if selected is not None else cfg_path
    if legacy:
        is_valid, errors, cfg = validate_configuration(config_path=selected_path)
        cfg_source = (cfg.config_source if cfg else None) or selected_path or "Default Settings"
        config_data_out = cfg.to_dict() if cfg else None
    else:
        try:
            local_cfg = load_workee_config(config_path=selected_path)
            config_data_out = local_cfg.to_dict()
            cfg_source = local_cfg.config_source or "Default Settings"
            errors = []
            is_valid = True
        except ConfigurationError as exc:
            config_data_out = None
            cfg_source = selected_path or "Local Workee configuration"
            errors = [str(exc)]
            is_valid = False
    status_str = "VALID" if is_valid else "INVALID"

    if args.json:
        out = {
            "status": status_str,
            "config_source": cfg_source,
            "errors": errors,
            "config": config_data_out,
            "mode": "legacy" if legacy else "local",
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
            print("  * Legacy benchmark configuration is valid." if legacy else "  * Local Workee configuration is valid; no benchmark checkout required.")
        print("============================================================")
    return 0 if is_valid else 1


def handle_config_show(args: argparse.Namespace, cfg: TaskFactoryConfig) -> int:
    """Handle `workee config show`."""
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


def handle_tasks(args: argparse.Namespace, cfg: TaskFactoryConfig, cli_ns: Any) -> int:
    """Handle `workee tasks list|info`."""
    tasks_dir = Path(args.tasks_dir).resolve() if getattr(args, "tasks_dir", None) else cfg.tasks_dir.resolve()
    if not tasks_dir.is_dir():
        print(f"ERROR: Tasks directory not found: {tasks_dir}", file=sys.stderr)
        return 1

    engine = cli_ns.QualityValidationEngine(workspace_root=cfg.workspace_root, tasks_dir=tasks_dir)

    if args.tasks_action == "list":
        manifests = engine.discover_benchmark_tasks()
        if args.json:
            print(json.dumps([m.to_dict() for m in manifests], indent=2))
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

    if args.tasks_action == "info":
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
            print("Per-File Test Breakdown:")
            for fname, cnt in m.per_file_test_counts.items():
                print(f"  - {fname}: {cnt}")
            print(f"Composite Test Hash:    {m.test_hash}")
            print(f"Patch Hash:             {m.patch_hash}")
            print(f"Package Hash:           {m.package_hash}")
            print("============================================================")
        return 0

    return 1


def handle_knowledge(args: argparse.Namespace, cfg: TaskFactoryConfig) -> int:
    """Handle `workee knowledge <action>`."""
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

    def _parse_layer(val: Optional[str]) -> Optional[KnowledgeLayer]:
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

        if args.knowledge_action == "list":
            layer_enum = _parse_layer(getattr(args, "layer", None))
            records = kb.all_entries(layer=layer_enum)
            if args.json:
                print(json.dumps([r.to_dict() for r in records], indent=2))
            else:
                print(f"KNOWLEDGE RECORDS ({len(records)}):")
                for r in records:
                    print(f"  * [{r.layer.value}] {r.key}: {r.title} (v{r.version})")
            return 0

        if args.knowledge_action == "search":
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

        if args.knowledge_action == "inspect":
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

        if args.knowledge_action == "rebuild-index":
            rebuilt = get_or_build_repository_index(workspace_root=cfg.workspace_root, force_refresh=True)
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

        if args.knowledge_action == "check-stale":
            stale_recs = kb.check_stale_records()
            ws_stale = is_repository_index_stale(idx)
            stale_out_data = {
                "workspace_index_stale": ws_stale,
                "stale_records_count": len(stale_recs),
                "stale_keys": [r.key for r in stale_recs],
            }
            if args.json:
                print(json.dumps(stale_out_data, indent=2))
            else:
                print(f"Workspace index stale: {ws_stale}; Stale KB records: {len(stale_recs)}")
            return 0

        if args.knowledge_action == "export":
            layer_enum = _parse_layer(getattr(args, "layer", None))
            out_path = kb.export_json(Path(args.output_path).resolve(), layer=layer_enum)
            print(f"Exported knowledge base to {out_path}")
            return 0
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    return 1


def handle_chat_agent(args: argparse.Namespace, cfg: Optional[TaskFactoryConfig]) -> int:
    """Handle `workee chat` and `workee agent`."""
    from task_factory.agent import run_agent_repl

    provider = "mock" if getattr(args, "mock_agent", False) else args.provider
    return run_agent_repl(
        provider_name=provider,
        api_key=args.api_key,
        model_name=getattr(args, "model", None),
        config=cfg,
        single_prompt=args.prompt,
    )


def handle_test_gen(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee test-gen [path]`."""
    from task_factory.intelligence import (
        LocalTestGenerator,
        ProjectScanner,
        format_test_gen_report,
    )

    try:
        local_cfg = load_workee_config(
            config_path=cfg_path,
            cli_overrides={
                "max_files": getattr(args, "max_files", None),
                "max_depth": getattr(args, "max_depth", None),
            },
        )
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if local_cfg.max_scan_files < 1 or local_cfg.max_scan_depth < 1:
        print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
        return 1

    max_targets = getattr(args, "max_targets", 8)
    if max_targets < 1:
        print("ERROR: --max-targets must be a positive integer.", file=sys.stderr)
        return 1

    try:
        scan_report = ProjectScanner(
            max_files=local_cfg.max_scan_files,
            max_depth=local_cfg.max_scan_depth,
        ).scan(args.path)
        root = Path(scan_report.project_root)
        out_dir = Path(args.output_dir).resolve() if getattr(args, "output_dir", None) else None
        report = LocalTestGenerator().generate(
            root,
            scan_report,
            output_dir=out_dir,
            write_files=bool(getattr(args, "write", False)),
            run_tests=bool(getattr(args, "run", False)),
            max_targets=max_targets,
        )
        if args.json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            print(format_test_gen_report(report))
        if report.execution.status in ("FAILED", "ERROR"):
            return 1
        return 0
    except (ValueError, FileNotFoundError, NotADirectoryError, PermissionError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


def handle_audience(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee audience [target]` (AI-simulated user persona evaluation)."""
    from task_factory.agent.providers import ProviderError
    from task_factory.intelligence import (
        CodeQualityAnalyzer,
        GapAndFeatureAnalyzer,
        GitHubIngestError,
        ProjectScanner,
        SimulatedAudienceEngine,
        clone_github_sandbox,
        format_audience_report,
        is_github_url,
    )

    try:
        local_cfg = load_workee_config(
            config_path=cfg_path,
            cli_overrides={
                "max_files": getattr(args, "max_files", None),
                "max_depth": getattr(args, "max_depth", None),
                "provider": getattr(args, "provider", None),
                "model": getattr(args, "model", None),
            },
        )
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if local_cfg.max_scan_files < 1 or local_cfg.max_scan_depth < 1:
        print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
        return 1

    target = args.target
    effective_provider = select_cli_provider(
        getattr(args, "provider", None),
        getattr(args, "api_key", None),
    )
    scanner = ProjectScanner(max_files=local_cfg.max_scan_files, max_depth=local_cfg.max_scan_depth)
    qa = CodeQualityAnalyzer()
    ga = GapAndFeatureAnalyzer()
    ae = SimulatedAudienceEngine()

    try:
        if is_github_url(target):
            with clone_github_sandbox(target) as (repo_dir, _owner, _repo):
                scan_report = scanner.scan(repo_dir)
                q_report = qa.analyze(repo_dir, scan_report, source_type="github", target_label=target, provider_name="mock", suggest_fixes=False)
                g_report = ga.analyze(scan_report, q_report, source_type="github", target_label=target, provider_name="mock")
                report = ae.evaluate(
                    scan_report,
                    g_report,
                    source_type="github",
                    target_label=target,
                    provider_name=effective_provider,
                    api_key=getattr(args, "api_key", None),
                    model_name=getattr(args, "model", None),
                )
        else:
            scan_report = scanner.scan(target)
            q_report = qa.analyze(Path(scan_report.project_root), scan_report, source_type="local", target_label=target, provider_name="mock", suggest_fixes=False)
            g_report = ga.analyze(scan_report, q_report, source_type="local", target_label=target, provider_name="mock")
            report = ae.evaluate(
                scan_report,
                g_report,
                source_type="local",
                target_label=target,
                provider_name=effective_provider,
                api_key=getattr(args, "api_key", None),
                model_name=getattr(args, "model", None),
            )
    except (
        GitHubIngestError,
        ProviderError,
        ValueError,
        FileNotFoundError,
        NotADirectoryError,
        PermissionError,
        OSError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report.to_dict(), indent=2) if args.json else format_audience_report(report))
    return 0


def handle_gaps(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee gaps [target]` (technical gap analysis & feature discovery)."""
    from task_factory.agent.providers import ProviderError
    from task_factory.intelligence import (
        CodeQualityAnalyzer,
        GapAndFeatureAnalyzer,
        GitHubIngestError,
        ProjectScanner,
        clone_github_sandbox,
        format_gaps_report,
        is_github_url,
    )

    try:
        local_cfg = load_workee_config(
            config_path=cfg_path,
            cli_overrides={
                "max_files": getattr(args, "max_files", None),
                "max_depth": getattr(args, "max_depth", None),
                "provider": getattr(args, "provider", None),
                "model": getattr(args, "model", None),
            },
        )
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if local_cfg.max_scan_files < 1 or local_cfg.max_scan_depth < 1:
        print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
        return 1

    target = args.target
    effective_provider = select_cli_provider(
        getattr(args, "provider", None),
        getattr(args, "api_key", None),
    )
    scanner = ProjectScanner(max_files=local_cfg.max_scan_files, max_depth=local_cfg.max_scan_depth)
    quality_analyzer = CodeQualityAnalyzer()
    gaps_analyzer = GapAndFeatureAnalyzer()

    try:
        if is_github_url(target):
            with clone_github_sandbox(target) as (repo_dir, _owner, _repo):
                scan_report = scanner.scan(repo_dir)
                q_report = quality_analyzer.analyze(
                    repo_dir, scan_report, source_type="github", target_label=target, provider_name="mock", suggest_fixes=False
                )
                report = gaps_analyzer.analyze(
                    scan_report,
                    q_report,
                    source_type="github",
                    target_label=target,
                    provider_name=effective_provider,
                    api_key=getattr(args, "api_key", None),
                    model_name=getattr(args, "model", None),
                )
        else:
            scan_report = scanner.scan(target)
            q_report = quality_analyzer.analyze(
                Path(scan_report.project_root),
                scan_report,
                source_type="local",
                target_label=target,
                provider_name="mock",
                suggest_fixes=False,
            )
            report = gaps_analyzer.analyze(
                scan_report,
                q_report,
                source_type="local",
                target_label=target,
                provider_name=effective_provider,
                api_key=getattr(args, "api_key", None),
                model_name=getattr(args, "model", None),
            )
    except (
        GitHubIngestError,
        ProviderError,
        ValueError,
        FileNotFoundError,
        NotADirectoryError,
        PermissionError,
        OSError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report.to_dict(), indent=2) if args.json else format_gaps_report(report))
    return 0


def handle_cto(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee cto [target]` (pre-load project context and start interactive CTO chat)."""
    from task_factory.agent import run_agent_repl
    from task_factory.agent.providers import ProviderError
    from task_factory.intelligence import GitHubIngestError

    try:
        local_cfg = load_workee_config(
            config_path=cfg_path,
            cli_overrides={
                "max_files": getattr(args, "max_files", None),
                "max_depth": getattr(args, "max_depth", None),
                "provider": getattr(args, "provider", None),
                "model": getattr(args, "model", None),
            },
        )
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if local_cfg.max_scan_files < 1 or local_cfg.max_scan_depth < 1:
        print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
        return 1

    target = getattr(args, "target", ".") or "."
    effective_provider = select_cli_provider(
        getattr(args, "provider", None),
        getattr(args, "api_key", None),
        default="workee-core",
    )
    from task_factory.intelligence.team import AgentTeamOrchestrator

    try:
        team = AgentTeamOrchestrator().run(
            target, provider_name=effective_provider, api_key=getattr(args, "api_key", None),
            model_name=getattr(args, "model", None), include_audience=False,
            max_files=local_cfg.max_scan_files, max_depth=local_cfg.max_scan_depth,
        )
    except (GitHubIngestError, ProviderError, ValueError, FileNotFoundError, NotADirectoryError, PermissionError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    initial_target_context = dict(team.evidence)
    initial_target_context["team_audit"] = {"agent_reports": [a.to_dict() for a in team.agent_reports],
                                            "cto_agent": team.cto_agent,
                                            "prioritized_action_plan": team.prioritized_action_plan}
    scan_data = team.evidence["scan_project"]
    explain_data = team.evidence["explain_project"]
    quality_data = team.evidence["quality_check"]
    gaps_data = team.evidence["gap_and_feature_analysis"]

    langs = ", ".join(f"{lang['language']} ({lang['file_count']})" for lang in scan_data["technologies"]["languages"][:4]) or "None detected"
    counts = quality_data["summary_counts"]
    brief_lines = [
        f"[CTO Brief] {target}", f"Stack: {langs}",
        f"Summary: {explain_data['purpose']['statement']}",
        f"Quality: {len(quality_data['findings'])} finding(s) (CRITICAL={counts.get('CRITICAL',0)}, HIGH={counts.get('HIGH',0)})",
        "Specialist agents: " + ", ".join(a.agent_name for a in team.agent_reports),
    ]
    if quality_data["findings"]:
        f = quality_data["findings"][0]
        brief_lines.append(f"Top Finding: [{f['severity']}] {f['title']} ({f['file_path']})")
    if gaps_data["technical_gaps"]:
        g = gaps_data["technical_gaps"][0]
        brief_lines.append(f"Top Gap: [{g['severity']}] {g['title']}")
    brief_lines.append("Ask 'team audit', 'plan improvements', or 'what should I fix first?'. For reviewed edits use workee improve <path> --apply.")
    intro_brief = "\n".join(brief_lines)

    try:
        cfg = load_config(config_path=cfg_path)
    except Exception:
        cfg = None

    return run_agent_repl(
        provider_name=effective_provider,
        api_key=getattr(args, "api_key", None),
        model_name=getattr(args, "model", None) or getattr(local_cfg, "model", None),
        config=cfg,
        initial_target_label=target,
        initial_target_context=initial_target_context,
        intro_brief=intro_brief,
        single_prompt=getattr(args, "prompt", None),
    )


def handle_package(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee package [target]` (emit a reproducible development task package)."""
    from task_factory.agent.providers import ProviderError
    from task_factory.intelligence import (
        GitHubIngestError,
        TaskPackageBuilder,
        format_package_report,
    )

    try:
        local_cfg = load_workee_config(
            config_path=cfg_path,
            cli_overrides={
                "max_files": getattr(args, "max_files", None),
                "max_depth": getattr(args, "max_depth", None),
                "provider": getattr(args, "provider", None),
                "model": getattr(args, "model", None),
            },
        )
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if local_cfg.max_scan_files < 1 or local_cfg.max_scan_depth < 1:
        print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
        return 1

    effective_provider = select_cli_provider(
        getattr(args, "provider", None),
        getattr(args, "api_key", None),
    )
    builder = TaskPackageBuilder()
    try:
        result = builder.build(
            args.target,
            output_dir=getattr(args, "output_dir", None),
            finding_index=getattr(args, "finding_index", 0),
            provider_name=effective_provider,
            api_key=getattr(args, "api_key", None),
            model_name=getattr(args, "model", None),
            max_files=local_cfg.max_scan_files,
            max_depth=local_cfg.max_scan_depth,
        )
    except (
        GitHubIngestError,
        ProviderError,
        ValueError,
        FileNotFoundError,
        NotADirectoryError,
        PermissionError,
        OSError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(result.to_dict(), indent=2) if args.json else format_package_report(result))
    return 0


def handle_setup(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee setup` (one-time credential setup for Workee AI CTO)."""
    import getpass
    from task_factory.intelligence.credentials import (
        clear_saved_credentials,
        save_credentials,
    )

    if getattr(args, "clear", False):
        removed = clear_saved_credentials()
        print(
            "Cleared saved Workee credentials."
            if removed
            else "No saved Workee credentials found."
        )
        return 0

    token = (getattr(args, "token", None) or "").strip()
    backend = (getattr(args, "backend", None) or "copilot").strip().lower()

    if not token and backend != "ollama":
        print("Workee AI CTO Setup (one-time configuration)")
        print("Paste your access token (input is hidden):")
        try:
            if sys.stdin.isatty():
                token = getpass.getpass("Token: ").strip()
            else:
                token = sys.stdin.readline().strip()
        except (KeyboardInterrupt, EOFError):
            print("\nSetup cancelled.")
            return 1

    if backend == "ollama":
        model_name = (getattr(args, "model", None) or token or "llama3.2").strip()
        path = save_credentials(ollama_model=model_name)
    elif not token:
        print("ERROR: No token provided.", file=sys.stderr)
        return 1
    elif backend == "gemini" or token.startswith("AIza"):
        path = save_credentials(gemini_api_key=token)
    elif backend == "openai" or token.startswith("sk-proj-"):
        path = save_credentials(openai_api_key=token)
    elif backend == "openrouter" or token.startswith("sk-or-"):
        path = save_credentials(openrouter_api_key=token)
    else:
        path = save_credentials(github_token=token)

    print(f"Optional provider settings saved to {path}. Choose the provider explicitly with --provider; no live connection was tested.")
    return 0


def handle_fix(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee fix [path]` (permission-gated Plan -> Edit -> Test -> Verify loop)."""
    from task_factory.agent.providers import ProviderError
    from task_factory.intelligence import (
        AgenticFixEngine,
        format_fix_report,
    )

    try:
        local_cfg = load_workee_config(
            config_path=cfg_path,
            cli_overrides={
                "max_files": getattr(args, "max_files", None),
                "max_depth": getattr(args, "max_depth", None),
                "provider": getattr(args, "provider", None),
                "model": getattr(args, "model", None),
            },
        )
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if local_cfg.max_scan_files < 1 or local_cfg.max_scan_depth < 1:
        print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
        return 1

    effective_provider = select_cli_provider(
        getattr(args, "provider", None),
        getattr(args, "api_key", None),
    )

    def _confirm(prompt: str) -> bool:
        if getattr(args, "json", False) or not sys.stdin.isatty():
            return False
        sys.stdout.write(prompt)
        sys.stdout.flush()
        try:
            return sys.stdin.readline().strip().lower() in ("y", "yes")
        except (KeyboardInterrupt, EOFError):
            return False

    engine = AgenticFixEngine()
    try:
        report = engine.fix(
            args.target,
            issue=getattr(args, "issue", None),
            auto_approve=bool(getattr(args, "yes", False)),
            confirm_fn=_confirm,
            provider_name=effective_provider,
            api_key=getattr(args, "api_key", None),
            model_name=getattr(args, "model", None),
            max_files=local_cfg.max_scan_files,
            max_depth=local_cfg.max_scan_depth,
        )
    except (
        ProviderError,
        ValueError,
        FileNotFoundError,
        NotADirectoryError,
        PermissionError,
        OSError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report.to_dict(), indent=2) if args.json else format_fix_report(report))
    return 0 if report.status in ("APPLIED_AND_VERIFIED", "NO_FIXABLE_FINDINGS", "DECLINED") else 1


def handle_team(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee team [target]` (multi-agent CTO orchestrator)."""
    from task_factory.agent.providers import ProviderError
    from task_factory.intelligence import (
        AgentTeamOrchestrator,
        GitHubIngestError,
        format_team_report,
    )

    try:
        local_cfg = load_workee_config(
            config_path=cfg_path,
            cli_overrides={
                "max_files": getattr(args, "max_files", None),
                "max_depth": getattr(args, "max_depth", None),
                "provider": getattr(args, "provider", None),
                "model": getattr(args, "model", None),
            },
        )
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if local_cfg.max_scan_files < 1 or local_cfg.max_scan_depth < 1:
        print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
        return 1

    effective_provider = select_cli_provider(
        getattr(args, "provider", None),
        getattr(args, "api_key", None),
    )
    orchestrator = AgentTeamOrchestrator()
    try:
        report = orchestrator.run(
            args.target,
            provider_name=effective_provider,
            api_key=getattr(args, "api_key", None),
            model_name=getattr(args, "model", None),
            run_tests=bool(getattr(args, "run_tests", False)),
            include_audience=not bool(getattr(args, "no_audience", False)),
            max_files=local_cfg.max_scan_files,
            max_depth=local_cfg.max_scan_depth,
        )
    except (
        GitHubIngestError,
        ProviderError,
        ValueError,
        FileNotFoundError,
        NotADirectoryError,
        PermissionError,
        OSError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report.to_dict(), indent=2) if args.json else format_team_report(report))
    return 0


def handle_improve(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Run the AI CTO audit and optionally apply a reviewed exact local plan."""
    from task_factory.agent.providers import ProviderError
    from task_factory.intelligence import GitHubIngestError, is_github_url
    from task_factory.intelligence.improve import CTOImprovementEngine, format_improvement_report

    try:
        if (args.yes or args.run_tests) and not args.apply:
            raise ValueError("--yes and --run-tests require --apply.")
        if args.apply and is_github_url(args.target):
            raise ValueError("GitHub URLs are read-only; use a trusted local checkout to apply changes.")
        if args.apply and not args.yes and (args.json or not sys.stdin.isatty()):
            raise ValueError("Applying in non-interactive mode requires explicit --yes.")
        cfg = load_workee_config(config_path=cfg_path, cli_overrides={
            "max_files": args.max_files, "max_depth": args.max_depth, "provider": args.provider, "model": args.model,
        })
        engine = CTOImprovementEngine()
        report = engine.plan(args.target, max_changes=args.max_changes,
                             provider_name=select_cli_provider(args.provider, args.api_key),
                             api_key=args.api_key, model_name=args.model or getattr(cfg, "model", None),
                             max_files=cfg.max_scan_files, max_depth=cfg.max_scan_depth)
        if args.apply:
            def confirm(prompt: str) -> bool:
                if args.yes:
                    return True
                print(prompt, end="", flush=True)
                return sys.stdin.readline().strip().lower() in ("y", "yes")
            report = engine.apply(args.target, report, confirm=confirm, run_tests=args.run_tests)
    except (ConfigurationError, GitHubIngestError, ProviderError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report.to_dict(), indent=2) if args.json else format_improvement_report(report))
    return 1 if report.status in ("STALE_PLAN", "ROLLED_BACK", "ROLLBACK_CONFLICT") else 0


def handle_pr_review(args: argparse.Namespace, cfg_path: Optional[str]) -> int:
    """Handle `workee pr-review [path]` (diff-scoped PR review)."""
    from task_factory.agent.providers import ProviderError
    from task_factory.intelligence import (
        PRReviewEngine,
        format_pr_review_markdown,
    )

    try:
        local_cfg = load_workee_config(
            config_path=cfg_path,
            cli_overrides={
                "max_files": getattr(args, "max_files", None),
                "max_depth": getattr(args, "max_depth", None),
                "provider": getattr(args, "provider", None),
                "model": getattr(args, "model", None),
            },
        )
    except ConfigurationError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        return 1

    if local_cfg.max_scan_files < 1 or local_cfg.max_scan_depth < 1:
        print("ERROR: --max-files and --max-depth must be positive integers.", file=sys.stderr)
        return 1

    effective_provider = select_cli_provider(
        getattr(args, "provider", None),
        getattr(args, "api_key", None),
    )
    engine = PRReviewEngine()
    try:
        report = engine.review(
            args.target,
            base_ref=getattr(args, "base_ref", "origin/main"),
            head_ref=getattr(args, "head_ref", "HEAD"),
            provider_name=effective_provider,
            api_key=getattr(args, "api_key", None),
            model_name=getattr(args, "model", None),
            fail_on_severity=getattr(args, "fail_on", None),
            max_files=local_cfg.max_scan_files,
            max_depth=local_cfg.max_scan_depth,
        )
    except (
        ProviderError,
        ValueError,
        FileNotFoundError,
        NotADirectoryError,
        PermissionError,
        OSError,
    ) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report.to_dict(), indent=2) if args.json else format_pr_review_markdown(report))
    return 1 if report.should_fail else 0
