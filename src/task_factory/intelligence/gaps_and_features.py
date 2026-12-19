"""
Technical Gap Analysis & Real-World Feature Discovery Engine (`workee gaps`).

Combines deterministic project scan + code-quality signals with optional LLM
reasoning to identify concrete technical gaps (`CONFIRMED`) and prioritized
real-world feature recommendations (`INFERRED`).
"""

from __future__ import annotations

import datetime
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from task_factory.agent.knowledge_models import redact_secrets_in_text

from .models import ProjectScanReport
from .quality import CodeQualityReport


@dataclass
class TechnicalGap:
    """Detected technical, architectural, or operational gap."""

    id: str
    severity: str  # "CRITICAL" | "HIGH" | "MEDIUM" | "LOW"
    category: str
    status: str  # "CONFIRMED" | "INFERRED"
    title: str
    evidence: str
    impact: str
    recommended_action: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FeatureRecommendation:
    """Prioritized real-world feature recommendation grounded in repo evidence."""

    id: str
    title: str
    rationale: str
    impact: str  # "HIGH" | "MEDIUM" | "LOW"
    feasibility: str  # "HIGH" | "MEDIUM" | "LOW"
    complexity: str  # "LOW" | "MEDIUM" | "HIGH"
    priority_score: int
    status: str = "INFERRED"
    evidence: List[str] = field(default_factory=list)
    suggested_next_step: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class GapAndFeatureReport:
    """Complete output of `workee gaps`."""

    schema_version: str
    generated_at_utc: str
    target: str
    source_type: str  # "local" | "github"
    repo_name: str
    llm_status: str
    technical_gaps: List[TechnicalGap] = field(default_factory=list)
    feature_recommendations: List[FeatureRecommendation] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "generated_at_utc": self.generated_at_utc,
            "target": self.target,
            "source_type": self.source_type,
            "repo_name": self.repo_name,
            "llm_status": self.llm_status,
            "technical_gaps": [g.to_dict() for g in self.technical_gaps],
            "feature_recommendations": [f.to_dict() for f in self.feature_recommendations],
            "warnings": list(self.warnings),
        }


_SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


class GapAndFeatureAnalyzer:
    """Identifies technical gaps and practical real-world feature opportunities."""

    SCHEMA_VERSION = "1.0"

    def analyze(
        self,
        scan: ProjectScanReport,
        quality: CodeQualityReport,
        *,
        source_type: str = "local",
        target_label: str = ".",
        provider_name: str = "mock",
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> GapAndFeatureReport:
        gaps = self._detect_technical_gaps(scan, quality)
        features = self._discover_features_deterministic(scan, quality)
        llm_status = "SKIPPED_OFFLINE (deterministic gap & feature rules)"

        if provider_name in ("gemini", "github", "copilot", "github-models"):
            llm_features, llm_status = self._run_llm_discovery(
                scan, gaps, provider_name=provider_name, api_key=api_key, model_name=model_name
            )
            if llm_features:
                existing_titles = {f.title.lower() for f in features}
                for lf in llm_features:
                    if lf.title.lower() not in existing_titles:
                        features.append(lf)

        gaps.sort(key=lambda g: (_SEV_ORDER.get(g.severity, 99), g.category, g.title))
        for idx, g in enumerate(gaps, start=1):
            g.id = f"GAP-{idx:03d}"

        features.sort(key=lambda f: (-f.priority_score, f.title))
        features = features[:6]
        for idx, f in enumerate(features, start=1):
            f.id = f"FEAT-{idx:03d}"

        return GapAndFeatureReport(
            schema_version=self.SCHEMA_VERSION,
            generated_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            target=target_label,
            source_type=source_type,
            repo_name=scan.repo_name,
            llm_status=llm_status,
            technical_gaps=gaps,
            feature_recommendations=features,
            warnings=list(scan.warnings),
        )

    def _detect_technical_gaps(
        self, scan: ProjectScanReport, quality: CodeQualityReport
    ) -> List[TechnicalGap]:
        gaps: List[TechnicalGap] = []
        s = scan.structure
        t = scan.technologies

        if s.total_files_scanned == 0:
            gaps.append(
                TechnicalGap(
                    id="GAP-000",
                    severity="HIGH",
                    category="architecture",
                    status="CONFIRMED",
                    title="Empty repository with no source files",
                    evidence="0 scannable files found.",
                    impact="Cannot build, test, or evaluate application behavior.",
                    recommended_action="Initialize project structure, manifest, and core source package.",
                )
            )
            return gaps

        if not s.test_files:
            gaps.append(
                TechnicalGap(
                    id="GAP-000",
                    severity="HIGH",
                    category="testing",
                    status="CONFIRMED",
                    title="Missing automated test suite",
                    evidence="0 test files detected across the repository.",
                    impact="Changes and AI-generated edits cannot be regression-verified.",
                    recommended_action="Add automated tests (e.g. `workee test-gen . --write --run`).",
                )
            )

        if not s.ci_workflows:
            gaps.append(
                TechnicalGap(
                    id="GAP-000",
                    severity="MEDIUM",
                    category="ci_cd",
                    status="CONFIRMED",
                    title="No CI/CD workflow configuration detected",
                    evidence="No files found under .github/workflows/.",
                    impact="Tests and quality checks are not enforced automatically on push/PR.",
                    recommended_action="Add a GitHub Actions workflow to run tests and linting on every PR.",
                )
            )

        if not t.dependency_manifests:
            gaps.append(
                TechnicalGap(
                    id="GAP-000",
                    severity="HIGH",
                    category="packaging",
                    status="CONFIRMED",
                    title="No dependency manifest found",
                    evidence="Missing pyproject.toml, requirements.txt, package.json, go.mod, or Cargo.toml.",
                    impact="Environment setup and dependency versions are not reproducible.",
                    recommended_action="Add a standard dependency manifest with pinned version bounds.",
                )
            )

        if not s.documentation_files:
            gaps.append(
                TechnicalGap(
                    id="GAP-000",
                    severity="MEDIUM",
                    category="documentation",
                    status="CONFIRMED",
                    title="Missing README or project documentation",
                    evidence="No README or docs/ files detected.",
                    impact="Developers and contributors lack setup and architecture context.",
                    recommended_action="Add a README.md covering purpose, setup, and usage examples.",
                )
            )

        crit_sec = [f for f in quality.findings if f.severity in ("CRITICAL", "HIGH") and f.category == "security"]
        if crit_sec:
            gaps.append(
                TechnicalGap(
                    id="GAP-000",
                    severity="CRITICAL",
                    category="security",
                    status="CONFIRMED",
                    title=f"{len(crit_sec)} high/critical security finding(s) in source code",
                    evidence="; ".join(f"{f.file_path}:{f.line_start} ({f.title})" for f in crit_sec[:3]),
                    impact="Exposes the application to code/command execution, XSS, or unsafe deserialization.",
                    recommended_action="Remediate flagged security sinks before production deployment.",
                )
            )

        err_gaps = [f for f in quality.findings if f.category == "error_handling"]
        if len(err_gaps) >= 2:
            gaps.append(
                TechnicalGap(
                    id="GAP-000",
                    severity="MEDIUM",
                    category="error_handling",
                    status="CONFIRMED",
                    title=f"Weak error handling ({len(err_gaps)} bare/swallowed exception handlers)",
                    evidence="; ".join(f"{f.file_path}:{f.line_start}" for f in err_gaps[:4]),
                    impact="Failures may be silently ignored, making production debugging difficult.",
                    recommended_action="Replace bare/swallowed handlers with explicit typed exceptions and logging.",
                )
            )

        if s.sensitive_files_redacted:
            gaps.append(
                TechnicalGap(
                    id="GAP-000",
                    severity="HIGH",
                    category="security",
                    status="CONFIRMED",
                    title="Sensitive credential-pattern files present in workspace",
                    evidence=f"{len(s.sensitive_files_redacted)} sensitive path(s) detected (e.g. {', '.join(s.sensitive_files_redacted[:3])}).",
                    impact="Risk of accidentally committing secrets or API keys.",
                    recommended_action="Ensure secret files are gitignored and stored outside version control.",
                )
            )

        return gaps

    def _discover_features_deterministic(
        self, scan: ProjectScanReport, quality: CodeQualityReport
    ) -> List[FeatureRecommendation]:
        if scan.structure.total_files_scanned == 0:
            return []

        deps_lower = {d.name.lower() for d in scan.technologies.frameworks_and_libraries}
        langs = {l.language for l in scan.technologies.languages}
        has_cli = any(ep.kind in ("cli_script", "python_main", "module_main") for ep in scan.entry_points)
        recs: List[FeatureRecommendation] = []

        if has_cli or deps_lower & {"click", "typer", "argparse"}:
            recs.append(
                FeatureRecommendation(
                    id="FEAT-000",
                    title="Structured JSON output & exit-code contract for automation",
                    rationale="CLI tools are frequently integrated into CI pipelines and scripts; machine-readable output avoids fragile text parsing.",
                    impact="HIGH",
                    feasibility="HIGH",
                    complexity="LOW",
                    priority_score=88,
                    evidence=[ep.source for ep in scan.entry_points[:3]] or ["CLI dependencies detected"],
                    suggested_next_step="Add `--json` and deterministic exit codes to primary CLI commands.",
                )
            )

        if deps_lower & {"fastapi", "flask", "django", "express", "next"}:
            recs.append(
                FeatureRecommendation(
                    id="FEAT-000",
                    title="Health-check endpoint & centralized request validation",
                    rationale="Web/API services need liveness probes and strict schema validation at boundaries to prevent runtime 500s.",
                    impact="HIGH",
                    feasibility="HIGH",
                    complexity="LOW",
                    priority_score=90,
                    evidence=[d.name for d in scan.technologies.frameworks_and_libraries if d.name.lower() in {"fastapi", "flask", "django", "express", "next"}][:3],
                    suggested_next_step="Add `/health` readiness check and input validation middleware.",
                )
            )

        if deps_lower & {"react", "next", "vite"}:
            recs.append(
                FeatureRecommendation(
                    id="FEAT-000",
                    title="React Error Boundaries & component smoke tests",
                    rationale="UI applications benefit from graceful fallback states on API/render errors and automated component tests.",
                    impact="HIGH",
                    feasibility="HIGH",
                    complexity="MEDIUM",
                    priority_score=84,
                    evidence=[d.name for d in scan.technologies.frameworks_and_libraries if d.name.lower() in {"react", "next", "vite"}][:3],
                    suggested_next_step="Wrap route views in an ErrorBoundary and add Vitest/React Testing Library smoke tests.",
                )
            )

        if deps_lower & {"google-genai", "openai", "anthropic"} or "@google/genai" in deps_lower:
            recs.append(
                FeatureRecommendation(
                    id="FEAT-000",
                    title="Structured AI response validation & offline fallback mode",
                    rationale="LLM integrations can return malformed JSON or hit rate limits; schema validation + fallback keeps the app reliable.",
                    impact="HIGH",
                    feasibility="HIGH",
                    complexity="MEDIUM",
                    priority_score=91,
                    evidence=["AI SDK dependency detected"],
                    suggested_next_step="Validate model responses against a strict schema and add retry/fallback handling.",
                )
            )

        if "Python" in langs and "pytest" not in deps_lower and not scan.structure.test_files:
            recs.append(
                FeatureRecommendation(
                    id="FEAT-000",
                    title="Automated regression test suite with CI enforcement",
                    rationale="Adding unit tests for public modules prevents regressions as features grow.",
                    impact="HIGH",
                    feasibility="HIGH",
                    complexity="LOW",
                    priority_score=92,
                    evidence=[f"{len(scan.modules)} Python module(s) with 0 test files"],
                    suggested_next_step="Run `workee test-gen . --write --run` to bootstrap pytest coverage.",
                )
            )

        if quality.recommended_patches:
            recs.append(
                FeatureRecommendation(
                    id="FEAT-000",
                    title="Automated pre-commit quality & lint gate",
                    rationale=f"Workee already found {len(quality.recommended_patches)} auto-fixable issue(s); a pre-commit hook prevents them from recurring.",
                    impact="MEDIUM",
                    feasibility="HIGH",
                    complexity="LOW",
                    priority_score=76,
                    evidence=[p.file_path for p in quality.recommended_patches[:3]],
                    suggested_next_step="Configure ruff/eslint in `.pre-commit-config.yaml` or CI.",
                )
            )

        return recs

    def _run_llm_discovery(
        self,
        scan: ProjectScanReport,
        gaps: List[TechnicalGap],
        *,
        provider_name: str,
        api_key: Optional[str],
        model_name: Optional[str],
    ) -> Tuple[List[FeatureRecommendation], str]:
        from task_factory.agent.providers import ChatMessage, get_provider

        norm = "github" if provider_name in ("github", "copilot", "github-models") else provider_name
        default_model = "openai/gpt-4o-mini" if norm == "github" else "gemini-2.5-flash"
        provider = get_provider(norm, api_key=api_key, model_name=model_name or default_model)

        prompt = (
            "You are a pragmatic CTO recommending practical, real-world features for this software project.\n"
            f"Project: {scan.repo_name}\n"
            f"Description: {scan.metadata.description or scan.metadata.readme_summary or 'N/A'}\n"
            f"Languages: {[l.language for l in scan.technologies.languages]}\n"
            f"Dependencies: {[d.name for d in scan.technologies.frameworks_and_libraries[:15]]}\n"
            f"Detected Technical Gaps: {[g.title for g in gaps]}\n\n"
            "Return ONLY a JSON array (max 4 items) of high-value, realistic feature recommendations. Each object MUST have:\n"
            '  "title": string,\n'
            '  "rationale": string (why it helps real users),\n'
            '  "impact": "HIGH" | "MEDIUM" | "LOW",\n'
            '  "feasibility": "HIGH" | "MEDIUM" | "LOW",\n'
            '  "complexity": "LOW" | "MEDIUM" | "HIGH",\n'
            '  "suggested_next_step": string\n'
        )
        resp = provider.generate_chat_response(
            messages=[ChatMessage(role="user", content=prompt)],
            system_prompt="Return strict JSON array only. Do not invent generic filler.",
        )
        text = (resp.content or "").strip()
        if text.startswith("```"):
            lines = text.splitlines()[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return [], "COMPLETED_UNPARSED (LLM response was not valid JSON)"

        out: List[FeatureRecommendation] = []
        if isinstance(parsed, list):
            for item in parsed[:4]:
                if not isinstance(item, dict) or not item.get("title"):
                    continue
                impact = str(item.get("impact", "MEDIUM")).upper()
                score = 90 if impact == "HIGH" else (78 if impact == "MEDIUM" else 65)
                out.append(
                    FeatureRecommendation(
                        id="FEAT-000",
                        title=redact_secrets_in_text(str(item["title"])),
                        rationale=redact_secrets_in_text(str(item.get("rationale", ""))),
                        impact=impact if impact in ("HIGH", "MEDIUM", "LOW") else "MEDIUM",
                        feasibility=str(item.get("feasibility", "MEDIUM")).upper(),
                        complexity=str(item.get("complexity", "MEDIUM")).upper(),
                        priority_score=score,
                        status="INFERRED",
                        evidence=["LLM CTO analysis"],
                        suggested_next_step=redact_secrets_in_text(str(item.get("suggested_next_step", ""))),
                    )
                )
        return out, f"COMPLETED ({len(out)} LLM feature recommendation(s))"


def format_gaps_report(report: GapAndFeatureReport) -> str:
    lines: List[str] = [
        "============================================================",
        f"WORKEE TECHNICAL GAPS & FEATURE DISCOVERY: {report.repo_name}",
        "============================================================",
        f"Target:       {report.target} ({report.source_type})",
        f"LLM Status:   {report.llm_status}",
        f"Gaps Found:   {len(report.technical_gaps)} | Features Recommended: {len(report.feature_recommendations)}",
    ]
    if report.technical_gaps:
        lines.append("")
        lines.append("TECHNICAL GAPS:")
        for g in report.technical_gaps:
            lines.append(f"  [{g.severity}] ({g.status}) {g.id} [{g.category}] {g.title}")
            lines.append(f"      Evidence: {g.evidence}")
            lines.append(f"      Action:   {g.recommended_action}")

    if report.feature_recommendations:
        lines.append("")
        lines.append("FEATURE DISCOVERY (REAL-WORLD RECOMMENDATIONS):")
        for f in report.feature_recommendations:
            lines.append(
                f"  * {f.id} [Score {f.priority_score} | Impact={f.impact} | Complexity={f.complexity}] {f.title}"
            )
            lines.append(f"      Why:  {f.rationale}")
            if f.suggested_next_step:
                lines.append(f"      Next: {f.suggested_next_step}")

    lines.append("============================================================")
    return "\n".join(lines)
