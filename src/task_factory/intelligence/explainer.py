"""
Evidence-backed deterministic project explanation engine for `workee explain`.

Produces structured, developer-useful explanations strictly grounded in
`ProjectScanReport` artifacts without requiring an external LLM or API key.
"""

from __future__ import annotations

import datetime
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set

from .models import (
    ComponentSummary,
    EpistemicItem,
    ModuleAnalysisSummary,
    ProjectExplanationReport,
    ProjectScanReport,
)


def _group_component_key(rel_path: str) -> str:
    parts = Path(rel_path).parts
    if len(parts) >= 3 and parts[0] == "src":
        return f"src/{parts[1]}/{parts[2]}" if len(parts) >= 4 else f"src/{parts[1]}"
    if len(parts) >= 2:
        return parts[0]
    return "(root)"


def _build_components(modules: List[ModuleAnalysisSummary]) -> List[ComponentSummary]:
    if not modules:
        return []

    non_test_modules = [
        m for m in modules
        if not any(part in {"tests", "test"} for part in Path(m.rel_path).parts)
        and not Path(m.rel_path).name.startswith("test_")
    ]
    target_modules = non_test_modules or modules

    # Collect known top-level package prefixes for internal import detection
    package_prefixes: Set[str] = set()
    for m in target_modules:
        top_mod = m.module_name.split(".")[0]
        if top_mod:
            package_prefixes.add(top_mod)

    grouped: Dict[str, List[ModuleAnalysisSummary]] = defaultdict(list)
    for m in target_modules:
        grouped[_group_component_key(m.rel_path)].append(m)

    components: List[ComponentSummary] = []
    for comp_path, mods in grouped.items():
        total_lines = sum(m.line_count for m in mods)
        symbols: List[str] = []
        internal_deps: Set[str] = set()
        for m in sorted(mods, key=lambda x: x.line_count, reverse=True):
            for cls_name in m.classes:
                if not cls_name.startswith("_") and cls_name not in symbols:
                    symbols.append(cls_name)
            for fn_name in m.functions:
                if not fn_name.startswith("_") and fn_name not in symbols:
                    symbols.append(fn_name)
            for imp in m.imports:
                imp_root = imp.split(".")[0]
                if imp_root in package_prefixes:
                    internal_deps.add(imp)

        components.append(
            ComponentSummary(
                name=Path(comp_path).name if comp_path != "(root)" else "root",
                path=comp_path,
                module_count=len(mods),
                total_lines=total_lines,
                key_symbols=symbols[:8],
                internal_dependencies=sorted(internal_deps)[:6],
            )
        )

    return sorted(components, key=lambda c: (-c.total_lines, -c.module_count, c.path))[:10]


class ProjectExplainer:
    """Synthesizes an evidence-backed `ProjectExplanationReport` from a `ProjectScanReport`."""

    SCHEMA_VERSION = "1.0"

    def explain(self, scan: ProjectScanReport) -> ProjectExplanationReport:
        purpose = self._explain_purpose(scan)
        primary_tech = self._summarize_technologies(scan)
        components = _build_components(scan.modules)
        arch_overview = self._explain_architecture(scan, components)
        dir_org = self._explain_directories(scan)
        key_deps = self._summarize_dependencies(scan)
        exec_flow = self._explain_execution_flow(scan)
        testing = self._explain_testing(scan)
        observations = self._collect_observations(scan)

        return ProjectExplanationReport(
            schema_version=self.SCHEMA_VERSION,
            generated_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            project_root=scan.project_root,
            repo_name=scan.repo_name,
            purpose=purpose,
            primary_technologies=primary_tech,
            architecture_overview=arch_overview,
            major_components=components,
            directory_organization=dir_org,
            key_dependencies=key_deps,
            likely_execution_flow=exec_flow,
            testing_structure=testing,
            observations_and_uncertainties=observations,
        )

    def _explain_purpose(self, scan: ProjectScanReport) -> EpistemicItem:
        meta = scan.metadata
        if meta.description and meta.readme_summary:
            return EpistemicItem(
                statement=f"{meta.description} {meta.readme_summary}",
                status="CONFIRMED",
                evidence=list(meta.metadata_sources),
            )
        if meta.description:
            return EpistemicItem(
                statement=meta.description,
                status="CONFIRMED",
                evidence=list(meta.metadata_sources),
            )
        if meta.readme_summary:
            return EpistemicItem(
                statement=meta.readme_summary,
                status="CONFIRMED",
                evidence=list(meta.metadata_sources),
            )

        # Infer from entry points and top symbols if no explicit description exists
        if scan.entry_points or scan.modules:
            ep_names = [ep.name for ep in scan.entry_points[:3]]
            top_syms = []
            for m in sorted(scan.modules, key=lambda x: x.line_count, reverse=True)[:5]:
                top_syms.extend(m.classes[:2] + m.functions[:2])
            parts: List[str] = []
            if ep_names:
                parts.append(f"Exposes entry point(s): {', '.join(ep_names)}.")
            if top_syms:
                parts.append(f"Defines core symbols such as {', '.join(top_syms[:6])}.")
            return EpistemicItem(
                statement=" ".join(parts) or "Codebase contains source modules without a project description.",
                status="INFERRED",
                evidence=[m.rel_path for m in scan.modules[:4]],
                note="No explicit description found in manifests or README.",
            )

        return EpistemicItem(
            statement="Project purpose cannot be determined from the scanned files.",
            status="UNKNOWN",
            evidence=[],
            note="No manifests, README, or supported source modules were found.",
        )

    def _summarize_technologies(self, scan: ProjectScanReport) -> List[str]:
        items: List[str] = []
        for lang in scan.technologies.languages:
            ast_tag = "AST analyzed" if lang.ast_supported else "AST not implemented"
            items.append(f"{lang.language} ({lang.file_count} file(s); {ast_tag})")
        if scan.metadata.requires_python:
            items.append(f"Declared Python requirement: {scan.metadata.requires_python}")
        if scan.technologies.package_managers:
            items.append(f"Package manager(s): {', '.join(scan.technologies.package_managers)}")
        if scan.technologies.test_frameworks:
            items.append(f"Testing: {', '.join(scan.technologies.test_frameworks)}")
        if scan.environment.detected_tools:
            tools_str = ", ".join(f"{k} ({v})" for k, v in sorted(scan.environment.detected_tools.items()))
            items.append(f"Host tools detected: {tools_str}")
        return items or ["No recognized programming languages or manifests detected."]

    def _explain_architecture(self, scan: ProjectScanReport, components: List[ComponentSummary]) -> EpistemicItem:
        if scan.structure.total_files_scanned == 0:
            return EpistemicItem(
                statement="Repository is empty; no architectural components exist.",
                status="CONFIRMED",
                evidence=[],
            )

        layout = "src-layout package" if "src" in scan.structure.source_directories else "flat/multi-directory project"
        if components:
            top_names = ", ".join(f"{c.path} ({c.module_count} modules, {c.total_lines} lines)" for c in components[:4])
            return EpistemicItem(
                statement=f"Organized as a {layout} with {len(scan.modules)} analyzed module(s). Largest components: {top_names}.",
                status="CONFIRMED",
                evidence=[c.path for c in components[:4]],
            )

        return EpistemicItem(
            statement=f"Organized as a {layout} across {scan.structure.total_files_scanned} file(s), but no AST-supported modules were analyzed.",
            status="INFERRED",
            evidence=scan.structure.source_directories[:4],
        )

    def _explain_directories(self, scan: ProjectScanReport) -> List[str]:
        s = scan.structure
        lines: List[str] = []
        if s.source_directories:
            lines.append(f"Source directories: {', '.join(s.source_directories)}")
        if s.test_directories:
            lines.append(f"Test directories: {', '.join(s.test_directories)} ({len(s.test_files)} test file(s))")
        if s.documentation_files:
            lines.append(f"Documentation: {len(s.documentation_files)} file(s) (e.g. {', '.join(s.documentation_files[:5])})")
        if s.config_files:
            lines.append(f"Configuration: {', '.join(s.config_files[:6])}")
        if s.ci_workflows:
            lines.append(f"CI workflows: {', '.join(s.ci_workflows)}")
        if not lines:
            lines.append("No standard source, test, documentation, or config directories identified.")
        return lines

    def _summarize_dependencies(self, scan: ProjectScanReport) -> List[str]:
        deps = scan.technologies.frameworks_and_libraries
        if not deps:
            return ["No dependencies declared in supported manifests."]
        runtime = [f"{d.name}{(' ' + d.specifier) if d.specifier else ''}" for d in deps if d.scope == "runtime"]
        dev = [f"{d.name}{(' ' + d.specifier) if d.specifier else ''}" for d in deps if d.scope != "runtime"]
        out: List[str] = []
        if runtime:
            out.append(f"Runtime ({len(runtime)}): {', '.join(runtime[:12])}")
        if dev:
            out.append(f"Dev/Optional ({len(dev)}): {', '.join(dev[:10])}")
        return out

    def _explain_execution_flow(self, scan: ProjectScanReport) -> EpistemicItem:
        if not scan.entry_points:
            return EpistemicItem(
                statement="No explicit CLI script, package main, or __main__ entry point detected.",
                status="UNKNOWN",
                evidence=[],
                note="This may be a library imported by external callers, or uses an unsupported entry-point convention.",
            )

        mod_by_name = {m.module_name: m for m in scan.modules}
        mod_by_path = {m.rel_path: m for m in scan.modules}
        traces: List[str] = []
        evidence: List[str] = []

        for ep in scan.entry_points[:4]:
            evidence.append(ep.source)
            target_mod_name = ep.target.split(":", 1)[0]
            mod = mod_by_name.get(target_mod_name) or mod_by_path.get(ep.target)
            if mod and mod.imports:
                internal = [imp for imp in mod.imports if any(imp.startswith(p) for p in {m.module_name.split('.')[0] for m in scan.modules if m.module_name})]
                if internal:
                    traces.append(f"{ep.name} -> {ep.target} (imports {', '.join(internal[:4])})")
                    continue
            traces.append(f"{ep.name} ({ep.kind}) -> {ep.target}")

        return EpistemicItem(
            statement="Primary entry point(s): " + "; ".join(traces),
            status="INFERRED" if len(traces) > 0 else "CONFIRMED",
            evidence=evidence,
            note="Entry points are confirmed from manifests/AST; downstream call flow is inferred from module imports.",
        )

    def _explain_testing(self, scan: ProjectScanReport) -> EpistemicItem:
        s = scan.structure
        if not s.test_files:
            return EpistemicItem(
                statement="No automated test files detected.",
                status="CONFIRMED",
                evidence=[],
                note="Consider adding unit tests before making architectural changes.",
            )
        frameworks = ", ".join(scan.technologies.test_frameworks) if scan.technologies.test_frameworks else "unknown framework"
        return EpistemicItem(
            statement=f"Detected {len(s.test_files)} test file(s) across {', '.join(s.test_directories) or 'root'} using {frameworks}.",
            status="CONFIRMED",
            evidence=s.test_files[:5],
        )

    def _collect_observations(self, scan: ProjectScanReport) -> List[str]:
        obs: List[str] = list(scan.warnings)
        syntax_errors = [m for m in scan.modules if m.parsing_status == "SYNTAX_ERROR"]
        if syntax_errors:
            obs.append(
                f"{len(syntax_errors)} Python file(s) had syntax errors during AST parsing: "
                + ", ".join(m.rel_path for m in syntax_errors[:5])
            )
        for item in scan.technologies.unknown_or_unsupported:
            obs.append(f"Unsupported / unknown: {item}")
        if not scan.structure.documentation_files:
            obs.append("No README or documentation files detected.")
        if not scan.git.is_git:
            obs.append("Directory is not a Git repository.")
        return obs
