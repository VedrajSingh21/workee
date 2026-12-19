"""
AI-Simulated Audience & Project Testing Engine (`workee audience`).

Generates relevant user personas from repository evidence, simulates UX/workflow
evaluations and adoption barriers, and produces consolidated recommendations.

STRICT EPISTEMIC BOUNDARY:
All persona opinions are tagged `SIMULATED` and explicitly distinguished from
verified software test results and real customer research.
"""

from __future__ import annotations

import datetime
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from task_factory.agent.knowledge_models import redact_secrets_in_text

from .gaps_and_features import GapAndFeatureReport
from .models import ProjectScanReport

SIMULATION_DISCLAIMER = (
    "SIMULATED FEEDBACK ONLY: These persona evaluations are AI-simulated hypotheses "
    "based on static project artifacts—NOT real human user testing or customer research."
)


@dataclass
class SimulatedPersonaFeedback:
    """Single simulated user-persona evaluation."""

    persona_name: str
    role: str
    goal: str
    status: str = "SIMULATED"
    first_impression: str = ""
    confusing_workflows: List[str] = field(default_factory=list)
    missing_functionality: List[str] = field(default_factory=list)
    adoption_barriers: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SimulatedAudienceReport:
    """Consolidated AI-simulated audience evaluation report."""

    schema_version: str
    generated_at_utc: str
    target: str
    source_type: str  # "local" | "github"
    repo_name: str
    epistemic_status: str
    disclaimer: str
    llm_status: str
    inferred_product_purpose: str
    personas: List[SimulatedPersonaFeedback] = field(default_factory=list)
    consolidated_recommendations: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "generated_at_utc": self.generated_at_utc,
            "target": self.target,
            "source_type": self.source_type,
            "repo_name": self.repo_name,
            "epistemic_status": self.epistemic_status,
            "disclaimer": self.disclaimer,
            "llm_status": self.llm_status,
            "inferred_product_purpose": self.inferred_product_purpose,
            "personas": [p.to_dict() for p in self.personas],
            "consolidated_recommendations": list(self.consolidated_recommendations),
        }


class SimulatedAudienceEngine:
    """Generates clearly labeled [SIMULATED] user-persona evaluations."""

    SCHEMA_VERSION = "1.0"

    def evaluate(
        self,
        scan: ProjectScanReport,
        gaps: GapAndFeatureReport,
        *,
        source_type: str = "local",
        target_label: str = ".",
        provider_name: str = "mock",
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
    ) -> SimulatedAudienceReport:
        purpose = (
            scan.metadata.description
            or scan.metadata.readme_summary
            or f"Software project '{scan.repo_name}' ({', '.join(l.language for l in scan.technologies.languages) or 'general'})"
        )
        llm_status = "SKIPPED_OFFLINE (deterministic persona simulation)"
        personas: List[SimulatedPersonaFeedback] = []

        if provider_name in ("gemini", "github", "copilot", "github-models"):
            personas, llm_status = self._run_llm_personas(
                scan, gaps, purpose, provider_name=provider_name, api_key=api_key, model_name=model_name
            )

        if not personas:
            personas = self._build_deterministic_personas(scan, gaps)

        consolidated = self._consolidate_recommendations(scan, gaps, personas)

        return SimulatedAudienceReport(
            schema_version=self.SCHEMA_VERSION,
            generated_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            target=target_label,
            source_type=source_type,
            repo_name=scan.repo_name,
            epistemic_status="SIMULATED",
            disclaimer=SIMULATION_DISCLAIMER,
            llm_status=llm_status,
            inferred_product_purpose=purpose,
            personas=personas,
            consolidated_recommendations=consolidated,
        )

    def _build_deterministic_personas(
        self, scan: ProjectScanReport, gaps: GapAndFeatureReport
    ) -> List[SimulatedPersonaFeedback]:
        has_readme = any(Path_name.lower().startswith("readme") for Path_name in scan.structure.documentation_files)
        has_tests = bool(scan.structure.test_files)
        has_ci = bool(scan.structure.ci_workflows)
        has_cli = any(ep.kind in ("cli_script", "python_main", "module_main") for ep in scan.entry_points)
        deps_lower = {d.name.lower() for d in scan.technologies.frameworks_and_libraries}
        is_web = bool(deps_lower & {"react", "next", "vite", "fastapi", "flask", "django", "express"})

        personas: List[SimulatedPersonaFeedback] = []

        # Persona 1: First-Time User / Adopter
        p1_confusing: List[str] = []
        p1_barriers: List[str] = []
        if not has_readme:
            p1_confusing.append("No README found; quickstart and installation steps are unclear.")
            p1_barriers.append("Unclear how to install or run the project on first visit.")
        if not scan.entry_points and not is_web:
            p1_confusing.append("No obvious entry point or CLI command declared in manifests.")
        if not scan.technologies.dependency_manifests:
            p1_barriers.append("Missing dependency manifest makes local setup guesswork.")
        if not p1_confusing:
            p1_confusing.append("Verify error messages and `--help`/onboarding guidance for invalid inputs.")

        personas.append(
            SimulatedPersonaFeedback(
                persona_name="First-Time User",
                role="New developer or end user trying the project for the first time",
                goal="Install, run, and see value within 5 minutes",
                status="SIMULATED",
                first_impression=(
                    f"Found {len(scan.entry_points)} entry point(s) and {len(scan.structure.documentation_files)} doc file(s)."
                ),
                confusing_workflows=p1_confusing,
                missing_functionality=[f.title for f in gaps.feature_recommendations[:2]],
                adoption_barriers=p1_barriers or ["Needs clear examples and expected output in documentation."],
            )
        )

        # Persona 2: Tech Lead / Reviewer
        p2_barriers: List[str] = []
        if not has_tests:
            p2_barriers.append("No automated tests; risky to accept or deploy changes.")
        if not has_ci:
            p2_barriers.append("No CI workflow enforcing checks on pull requests.")
        sec_gaps = [g.title for g in gaps.technical_gaps if g.category == "security"]
        p2_barriers.extend(sec_gaps[:2])

        personas.append(
            SimulatedPersonaFeedback(
                persona_name="Engineering Tech Lead",
                role="Reviewer evaluating code maintainability, safety, and readiness",
                goal="Confirm the codebase is testable, secure, and maintainable",
                status="SIMULATED",
                first_impression=(
                    f"{len(scan.structure.test_files)} test file(s), {len(gaps.technical_gaps)} technical gap(s) detected."
                ),
                confusing_workflows=[g.title for g in gaps.technical_gaps if g.category == "error_handling"][:2],
                missing_functionality=[g.title for g in gaps.technical_gaps[:3]],
                adoption_barriers=p2_barriers or ["Review complexity hotspots before scaling the team."],
            )
        )

        # Persona 3: Automation / Power User
        if has_cli or is_web:
            personas.append(
                SimulatedPersonaFeedback(
                    persona_name="Power User / Integrator",
                    role="Developer integrating this project into scripts, CI, or workflows",
                    goal="Automate workflows reliably with predictable outputs and errors",
                    status="SIMULATED",
                    first_impression="Evaluates CLI flags, API contracts, and structured outputs.",
                    confusing_workflows=["Check whether machine-readable JSON output and non-zero exit codes are consistent."],
                    missing_functionality=[f.title for f in gaps.feature_recommendations[1:3]],
                    adoption_barriers=["Needs stable contract/schema and clear failure diagnostics."],
                )
            )

        return personas

    def _run_llm_personas(
        self,
        scan: ProjectScanReport,
        gaps: GapAndFeatureReport,
        purpose: str,
        *,
        provider_name: str,
        api_key: Optional[str],
        model_name: Optional[str],
    ) -> Tuple[List[SimulatedPersonaFeedback], str]:
        from task_factory.agent.providers import ChatMessage, get_provider

        norm = "github" if provider_name in ("github", "copilot", "github-models") else provider_name
        default_model = "openai/gpt-4o-mini" if norm == "github" else "gemini-2.5-flash"
        provider = get_provider(norm, api_key=api_key, model_name=model_name or default_model)

        prompt = (
            "Simulate 3 distinct target user personas evaluating this software project.\n"
            f"Project: {scan.repo_name}\nPurpose: {purpose}\n"
            f"Entry Points: {[ep.name for ep in scan.entry_points[:5]]}\n"
            f"Technical Gaps: {[g.title for g in gaps.technical_gaps]}\n\n"
            "Return ONLY a JSON array of 3 persona objects with keys:\n"
            '  "persona_name": string,\n'
            '  "role": string,\n'
            '  "goal": string,\n'
            '  "first_impression": string,\n'
            '  "confusing_workflows": [string],\n'
            '  "missing_functionality": [string],\n'
            '  "adoption_barriers": [string]\n'
        )
        resp = provider.generate_chat_response(
            messages=[ChatMessage(role="user", content=prompt)],
            system_prompt="Return strict JSON array only. Clearly simulate user perspectives grounded in the project summary.",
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
            return [], "COMPLETED_UNPARSED (fell back to deterministic personas)"

        out: List[SimulatedPersonaFeedback] = []
        if isinstance(parsed, list):
            for item in parsed[:4]:
                if not isinstance(item, dict) or not item.get("persona_name"):
                    continue
                out.append(
                    SimulatedPersonaFeedback(
                        persona_name=redact_secrets_in_text(str(item["persona_name"])),
                        role=redact_secrets_in_text(str(item.get("role", ""))),
                        goal=redact_secrets_in_text(str(item.get("goal", ""))),
                        status="SIMULATED",
                        first_impression=redact_secrets_in_text(str(item.get("first_impression", ""))),
                        confusing_workflows=[redact_secrets_in_text(str(x)) for x in (item.get("confusing_workflows") or [])[:4]],
                        missing_functionality=[redact_secrets_in_text(str(x)) for x in (item.get("missing_functionality") or [])[:4]],
                        adoption_barriers=[redact_secrets_in_text(str(x)) for x in (item.get("adoption_barriers") or [])[:4]],
                    )
                )
        if not out:
            return [], "COMPLETED_EMPTY (fell back to deterministic personas)"
        return out, f"COMPLETED ({len(out)} simulated LLM persona(s))"

    def _consolidate_recommendations(
        self,
        scan: ProjectScanReport,
        gaps: GapAndFeatureReport,
        personas: List[SimulatedPersonaFeedback],
    ) -> List[str]:
        recs: List[str] = []
        for g in gaps.technical_gaps[:3]:
            recs.append(f"[{g.severity}] {g.recommended_action}")
        for f in gaps.feature_recommendations[:2]:
            recs.append(f"[Feature: {f.title}] {f.suggested_next_step or f.rationale}")
        if not recs:
            recs.append("Maintain documentation and automated tests as new user workflows are added.")
        return recs


def format_audience_report(report: SimulatedAudienceReport) -> str:
    lines: List[str] = [
        "============================================================",
        f"WORKEE AI-SIMULATED AUDIENCE EVALUATION: {report.repo_name}",
        "============================================================",
        f"Target:      {report.target} ({report.source_type})",
        f"Status:      [{report.epistemic_status}]",
        f"Disclaimer:  {report.disclaimer}",
        f"LLM Status:  {report.llm_status}",
        f"Purpose:     {report.inferred_product_purpose}",
        "",
        "SIMULATED PERSONAS:",
    ]
    for p in report.personas:
        lines.append(f"  * [{p.status}] {p.persona_name} — {p.role}")
        lines.append(f"      Goal: {p.goal}")
        lines.append(f"      Impression: {p.first_impression}")
        if p.confusing_workflows:
            lines.append(f"      Friction:   {'; '.join(p.confusing_workflows)}")
        if p.adoption_barriers:
            lines.append(f"      Barriers:   {'; '.join(p.adoption_barriers)}")

    if report.consolidated_recommendations:
        lines.append("")
        lines.append("CONSOLIDATED RECOMMENDATIONS [SIMULATED]:")
        for rec in report.consolidated_recommendations:
            lines.append(f"  - {rec}")

    lines.append("============================================================")
    return "\n".join(lines)
