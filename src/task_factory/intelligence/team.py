"""
Multi-Agent CTO Orchestrator (`workee team [target]`).

Coordinates four specialized Workee agents on a local repository or sandboxed
GitHub URL:
  1. Architect Agent       -> ProjectScanner + ProjectExplainer
  2. Security & Quality    -> CodeQualityAnalyzer
  3. Test Engineer Agent   -> LocalTestGenerator
  4. Product & Gap Agent   -> GapAndFeatureAnalyzer (+ optional SimulatedAudienceEngine)
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .audience import SimulatedAudienceEngine
from .explainer import ProjectExplainer
from .gaps_and_features import GapAndFeatureAnalyzer
from .github_ingest import clone_github_sandbox, is_github_url
from .quality import CodeQualityAnalyzer
from .scanner import ProjectScanner
from .test_gen import LocalTestGenerator


@dataclass
class AgentRoleSummary:
    """Output summary from one specialized Workee agent."""

    agent_name: str
    role: str
    epistemic_status: str  # "CONFIRMED" | "INFERRED" | "MIXED" | "SIMULATED"
    summary: str
    highlights: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TeamReport:
    """Unified multi-agent CTO report produced by `workee team`."""

    schema_version: str
    generated_at_utc: str
    target: str
    source_type: str
    repo_name: str
    agent_reports: List[AgentRoleSummary] = field(default_factory=list)
    prioritized_action_plan: List[str] = field(default_factory=list)
    cto_summary: str = ""
    warnings: List[str] = field(default_factory=list)
    evidence: Dict[str, Any] = field(default_factory=dict)
    cto_agent: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "generated_at_utc": self.generated_at_utc,
            "target": self.target,
            "source_type": self.source_type,
            "repo_name": self.repo_name,
            "agent_reports": [r.to_dict() for r in self.agent_reports],
            "prioritized_action_plan": list(self.prioritized_action_plan),
            "cto_summary": self.cto_summary,
            "warnings": list(self.warnings),
            "evidence": self.evidence,
            "cto_agent": self.cto_agent,
        }


class AgentTeamOrchestrator:
    """Runs specialized Workee agents in parallel and synthesizes a CTO plan."""

    SCHEMA_VERSION = "1.0.0"

    def run(
        self,
        target: str | Path,
        *,
        provider_name: str = "mock",
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        run_tests: bool = False,
        include_audience: bool = True,
        include_patches: bool = False,
        max_files: int = 2000,
        max_depth: int = 12,
    ) -> TeamReport:
        target_str = str(target)
        if is_github_url(target_str):
            if run_tests:
                raise ValueError("GitHub URL audits are read-only. Clone and inspect a trusted local checkout before executing tests.")
            with clone_github_sandbox(target_str) as (repo_dir, _owner, _repo):
                return self._run_on_root(
                    repo_dir=repo_dir,
                    target=target_str,
                    source_type="github",
                    provider_name=provider_name,
                    api_key=api_key,
                    model_name=model_name,
                    run_tests=run_tests,
                    include_audience=include_audience,
                    include_patches=include_patches,
                    max_files=max_files,
                    max_depth=max_depth,
                )

        scanner = ProjectScanner(max_files=max_files, max_depth=max_depth)
        scan_report = scanner.scan(target_str)
        return self._run_on_root(
            repo_dir=Path(scan_report.project_root),
            target=target_str,
            source_type="local",
            provider_name=provider_name,
            api_key=api_key,
            model_name=model_name,
            run_tests=run_tests,
            include_audience=include_audience,
            include_patches=include_patches,
            max_files=max_files,
            max_depth=max_depth,
            pre_scan=scan_report,
        )

    def _run_on_root(
        self,
        *,
        repo_dir: Path,
        target: str,
        source_type: str,
        provider_name: str,
        api_key: Optional[str],
        model_name: Optional[str],
        run_tests: bool,
        include_audience: bool,
        include_patches: bool,
        max_files: int,
        max_depth: int,
        pre_scan: Any = None,
    ) -> TeamReport:
        now_utc = datetime.now(timezone.utc).isoformat()
        scan_report = pre_scan or ProjectScanner(max_files=max_files, max_depth=max_depth).scan(repo_dir)

        with ThreadPoolExecutor(max_workers=3) as pool:
            f_explain = pool.submit(ProjectExplainer().explain, scan_report)
            f_quality = pool.submit(
                CodeQualityAnalyzer().analyze,
                repo_dir,
                scan_report,
                source_type=source_type,
                target_label=target,
                provider_name=provider_name,
                api_key=api_key,
                model_name=model_name,
                suggest_fixes=include_patches,
            )
            f_tests = pool.submit(
                LocalTestGenerator().generate,
                repo_dir,
                scan_report,
                write_files=False,
                run_tests=run_tests,
                max_targets=5,
            )

            explain_report = f_explain.result()
            quality_report = f_quality.result()
            test_report = f_tests.result()

        gaps_report = GapAndFeatureAnalyzer().analyze(
            scan_report,
            quality_report,
            source_type=source_type,
            target_label=target,
            provider_name=provider_name,
            api_key=api_key,
            model_name=model_name,
        )

        audience_report = None
        if include_audience:
            audience_report = SimulatedAudienceEngine().evaluate(
                scan_report,
                gaps_report,
                source_type=source_type,
                target_label=target,
                provider_name=provider_name,
                api_key=api_key,
                model_name=model_name,
            )

        langs = ", ".join(
            f"{lang.language} ({lang.file_count})" for lang in scan_report.technologies.languages[:4]
        ) or "Unknown"
        architect_summary = AgentRoleSummary(
            agent_name="Architect Agent",
            role="Codebase & AST Understanding",
            epistemic_status=explain_report.purpose.status,
            summary=f"Stack: {langs}. {explain_report.purpose.statement}",
            highlights=[
                f"Modules indexed: {len(scan_report.modules)}",
                f"Entry points: {len(scan_report.entry_points)}",
                f"Test files detected: {len(scan_report.structure.test_files)}",
            ],
        )

        counts = quality_report.summary_counts
        quality_summary = AgentRoleSummary(
            agent_name="Security & Quality Agent",
            role="Bug, Secret & Complexity Audit",
            epistemic_status="MIXED" if any(f.status == "INFERRED" for f in quality_report.findings) else "CONFIRMED",
            summary=(
                f"{len(quality_report.findings)} finding(s) "
                f"(CRITICAL={counts.get('CRITICAL', 0)}, HIGH={counts.get('HIGH', 0)}, "
                f"MEDIUM={counts.get('MEDIUM', 0)}, LOW={counts.get('LOW', 0)}), "
                f"unusual files={counts.get('UNUSUAL_FILES', 0)}."
            ),
            highlights=[
                f"[{f.severity}] {f.file_path}:{f.line_start} - {f.title}"
                for f in quality_report.findings[:4]
            ],
        )

        test_summary = AgentRoleSummary(
            agent_name="Test Engineer Agent",
            role="Automated Test Generation & Execution",
            epistemic_status="CONFIRMED",
            summary=(
                f"Synthesized {len(test_report.generated_files)} test file(s); "
                f"execution status: {test_report.execution.status} ({test_report.execution.summary})."
            ),
            highlights=[
                f"{gf.test_file_name} ({gf.test_count} test(s) for {gf.target_module})"
                for gf in test_report.generated_files[:4]
            ],
        )

        strategist_highlights = [
            f"Gap [{g.severity}]: {g.title}" for g in gaps_report.technical_gaps[:3]
        ] + [
            f"Feature [Score {feat.priority_score}]: {feat.title}"
            for feat in gaps_report.feature_recommendations[:2]
        ]
        if audience_report is not None and audience_report.personas:
            p0 = audience_report.personas[0]
            strategist_highlights.append(f"[SIMULATED] {p0.persona_name}: {p0.first_impression}")

        strategist_summary = AgentRoleSummary(
            agent_name="Product & Gap Agent",
            role="Technical Gaps, Features & Simulated Audience",
            epistemic_status="MIXED",
            summary=(
                f"Identified {len(gaps_report.technical_gaps)} technical gap(s) and "
                f"{len(gaps_report.feature_recommendations)} feature recommendation(s)."
            ),
            highlights=strategist_highlights,
        )

        action_plan: List[str] = []
        for f in quality_report.findings[:3]:
            action_plan.append(
                f"[{f.severity}] Fix {f.file_path}:{f.line_start} ({f.title}) -> {f.recommended_action}"
            )
        for g in gaps_report.technical_gaps[:2]:
            action_plan.append(f"[{g.severity}] Close gap '{g.title}' -> {g.recommended_action}")
        if not action_plan:
            action_plan.append("No high-severity blockers detected; maintain regression test coverage.")

        cto_summary = (
            f"Multi-agent CTO audit of '{scan_report.repo_name}' ({source_type}): "
            f"{len(quality_report.findings)} quality finding(s), "
            f"{len(gaps_report.technical_gaps)} gap(s), "
            f"{len(test_report.generated_files)} generated test suite(s)."
        )

        return TeamReport(
            schema_version=self.SCHEMA_VERSION,
            generated_at_utc=now_utc,
            target=target,
            source_type=source_type,
            repo_name=scan_report.repo_name,
            agent_reports=[architect_summary, quality_summary, test_summary, strategist_summary],
            prioritized_action_plan=action_plan,
            cto_summary=cto_summary,
            warnings=list(dict.fromkeys(list(scan_report.warnings) + list(quality_report.warnings) + list(test_report.warnings) + list(gaps_report.warnings))),
            evidence={
                "scan_project": scan_report.to_dict(),
                "explain_project": explain_report.to_dict(),
                "quality_check": quality_report.to_dict(),
                "generate_local_tests": test_report.to_dict(),
                "gap_and_feature_analysis": gaps_report.to_dict(),
                **({"simulate_audience": audience_report.to_dict()} if audience_report is not None else {}),
            },
            cto_agent={
                "agent_name": "AI CTO",
                "role": "Coordinate specialist evidence and prioritize changes",
                "status": "PLAN_READY",
                "execution": "read_only",
                "quality_provider_status": quality_report.llm_review_status,
                "gap_provider_status": gaps_report.llm_status,
                "generated_test_status": test_report.execution.status,
                "audience_status": "SIMULATED" if audience_report is not None else "NOT_RUN",
                "next_step": "Use workee improve to preview concrete changes; no edits made by team.",
            },
        )


def format_team_report(report: TeamReport) -> str:
    """Human-readable terminal output for `workee team`."""
    lines = [
        f"Workee Multi-Agent CTO Report: {report.repo_name}",
        f"  Target: {report.target} ({report.source_type})",
        f"  Summary: {report.cto_summary}",
        "",
    ]
    for agent in report.agent_reports:
        lines.append(f"[{agent.agent_name} — {agent.role}] ({agent.epistemic_status})")
        lines.append(f"  {agent.summary}")
        for h in agent.highlights:
            lines.append(f"    * {h}")
        lines.append("")

    lines.append("[AI CTO — Coordinator] (PLAN_READY; read-only)")
    lines.append("Prioritized CTO Action Plan:")
    for idx, step in enumerate(report.prioritized_action_plan, start=1):
        lines.append(f"  {idx}. {step}")

    if report.warnings:
        lines.append("")
        lines.append("Warnings:")
        for w in report.warnings:
            lines.append(f"  - {w}")
    return "\n".join(lines)
