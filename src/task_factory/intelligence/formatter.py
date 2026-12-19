"""
Human-readable terminal formatters for `workee scan` and `workee explain`.
"""

from __future__ import annotations

from typing import List

from .models import ProjectExplanationReport, ProjectScanReport


def format_scan_report(report: ProjectScanReport) -> str:
    lines: List[str] = [
        "============================================================",
        f"WORKEE PROJECT SCAN: {report.repo_name}",
        "============================================================",
        f"Root:            {report.project_root}",
        f"Files Scanned:   {report.structure.total_files_scanned} (Dirs: {report.structure.total_directories_scanned})",
    ]
    if report.git.is_git:
        clean_str = "clean" if report.git.is_clean else f"{report.git.changed_files_count} changed"
        branch = report.git.active_branch or "detached"
        sha = report.git.head_commit[:10] if report.git.head_commit else "unknown"
        lines.append(f"Git:             {branch} @ {sha} ({clean_str})")
    else:
        lines.append("Git:             Not a Git repository")

    if report.metadata.name or report.metadata.version:
        lines.append(f"Package:         {report.metadata.name or report.repo_name} {report.metadata.version or ''}".strip())

    lines.append("")
    lines.append("LANGUAGES (DETECTED):")
    if report.technologies.languages:
        for lang in report.technologies.languages:
            ast_tag = "AST: yes" if lang.ast_supported else "AST: not implemented"
            lines.append(f"  - {lang.language}: {lang.file_count} file(s) [{ast_tag}]")
    else:
        lines.append("  - None detected")

    lines.append("")
    lines.append("STACK & MANIFESTS:")
    lines.append(f"  Package Managers: {', '.join(report.technologies.package_managers) or 'None'}")
    lines.append(f"  Manifests:        {', '.join(report.technologies.dependency_manifests) or 'None'}")
    lines.append(f"  Test Frameworks:  {', '.join(report.technologies.test_frameworks) or 'None'}")
    lines.append(f"  Host Python:      {report.environment.python_version}")
    if report.environment.git_version:
        lines.append(f"  Host Git:         {report.environment.git_version}")
    if report.environment.detected_tools:
        tools_str = ", ".join(f"{k}={v}" for k, v in sorted(report.environment.detected_tools.items()))
        lines.append(f"  Host Tools:       {tools_str}")

    if report.entry_points:
        lines.append("")
        lines.append("ENTRY POINTS:")
        for ep in report.entry_points[:10]:
            lines.append(f"  - {ep.name} [{ep.kind}]: {ep.target} ({ep.source})")

    lines.append("")
    lines.append("STRUCTURE:")
    lines.append(f"  Source Dirs: {', '.join(report.structure.source_directories) or 'None'}")
    lines.append(f"  Test Dirs:   {', '.join(report.structure.test_directories) or 'None'} ({len(report.structure.test_files)} file(s))")
    lines.append(f"  Docs:        {len(report.structure.documentation_files)} file(s)")
    lines.append(f"  Configs:     {len(report.structure.config_files)} file(s)")
    if report.modules:
        lines.append(f"  AST Modules: {len(report.modules)} analyzed")

    if report.technologies.unknown_or_unsupported or report.warnings:
        lines.append("")
        lines.append("WARNINGS & UNSUPPORTED:")
        for item in report.technologies.unknown_or_unsupported:
            lines.append(f"  [UNSUPPORTED] {item}")
        for w in report.warnings:
            lines.append(f"  [WARN] {w}")

    lines.append("============================================================")
    return "\n".join(lines)


def format_explain_report(report: ProjectExplanationReport) -> str:
    lines: List[str] = [
        "============================================================",
        f"WORKEE PROJECT EXPLANATION: {report.repo_name}",
        "============================================================",
        f"Root: {report.project_root}",
        "",
        f"1. PURPOSE [{report.purpose.status}]:",
        f"   {report.purpose.statement}",
    ]
    if report.purpose.note:
        lines.append(f"   Note: {report.purpose.note}")

    lines.append("")
    lines.append("2. PRIMARY TECHNOLOGIES:")
    for tech in report.primary_technologies:
        lines.append(f"   - {tech}")

    lines.append("")
    lines.append(f"3. ARCHITECTURE [{report.architecture_overview.status}]:")
    lines.append(f"   {report.architecture_overview.statement}")
    if report.major_components:
        lines.append("   Major Components:")
        for comp in report.major_components[:6]:
            syms = f" | symbols: {', '.join(comp.key_symbols[:4])}" if comp.key_symbols else ""
            lines.append(f"     - {comp.path} ({comp.module_count} modules, {comp.total_lines} lines){syms}")

    lines.append("")
    lines.append("4. DIRECTORY ORGANIZATION:")
    for d in report.directory_organization:
        lines.append(f"   - {d}")

    lines.append("")
    lines.append("5. KEY DEPENDENCIES:")
    for dep in report.key_dependencies:
        lines.append(f"   - {dep}")

    lines.append("")
    lines.append(f"6. LIKELY EXECUTION FLOW [{report.likely_execution_flow.status}]:")
    lines.append(f"   {report.likely_execution_flow.statement}")
    if report.likely_execution_flow.note:
        lines.append(f"   Note: {report.likely_execution_flow.note}")

    lines.append("")
    lines.append(f"7. TESTING STRUCTURE [{report.testing_structure.status}]:")
    lines.append(f"   {report.testing_structure.statement}")

    if report.observations_and_uncertainties:
        lines.append("")
        lines.append("8. OBSERVATIONS & UNCERTAINTIES:")
        for obs in report.observations_and_uncertainties:
            lines.append(f"   - {obs}")

    lines.append("============================================================")
    return "\n".join(lines)
