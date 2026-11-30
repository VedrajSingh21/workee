"""
Pipeline progress evaluation and artifact integrity verification for RepoMind.

Audits actual workspace artifacts across all factory stages to provide truthful,
tamper-proof progress status without inferring completion from directory existence
or prior assistant conversation turns.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from task_factory.config import TaskFactoryConfig
from task_factory.models import ProvenanceRecord
from task_factory.registry import APPROVED_REPOSITORIES


@dataclass
class StageStatus:
    """Status assessment for an individual pipeline stage."""
    stage_id: int
    stage_name: str
    status: str  # "DONE", "PENDING", "INVALID", "FAILED", "UNSUPPORTED"
    details: str
    artifact_path: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PipelineProgressReport:
    """Comprehensive artifact-verified pipeline progress report."""
    repo_id: str
    commit_sha: str
    stages: List[StageStatus]
    recommended_next_action: str
    overall_status: str  # "COMPLETE", "IN_PROGRESS", "BLOCKED", "UNSUPPORTED"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "repo_id": self.repo_id,
            "commit_sha": self.commit_sha,
            "overall_status": self.overall_status,
            "recommended_next_action": self.recommended_next_action,
            "stages": [s.to_dict() for s in self.stages],
        }

    def format_text(self) -> str:
        lines = [
            f"RepoMind Pipeline Progress for '{self.repo_id}' at commit {self.commit_sha[:8]}:",
        ]
        for s in self.stages:
            status_tag = f"[{s.status}]"
            lines.append(f"  - Stage {s.stage_id} ({s.stage_name}):".ljust(40) + f"{status_tag.ljust(15)} {s.details}")
        lines.append(f"\nRecommended next step: '{self.recommended_next_action}'")
        return "\n".join(lines)


def evaluate_pipeline_progress(
    config: TaskFactoryConfig,
    repo_id: str,
    commit_sha: Optional[str] = None,
) -> PipelineProgressReport:
    """
    Evaluates the exact completion status of every factory stage against real artifacts.

    Enforces strict verification rules:
    - Missing artifacts produce PENDING.
    - Invalid, corrupt, or unreadable artifacts produce INVALID.
    - Failed quality validation produces FAILED (never DONE).
    - Commit or repository mismatches produce INVALID.
    - Directory existence alone never confers DONE.
    - Unsupported language backends produce UNSUPPORTED (never DONE).
    """
    target_repo = repo_id or config.default_repo
    target_commit = commit_sha or config.pinned_commits.get(target_repo, "")
    stages: List[StageStatus] = []

    # Check if target repository is approved
    if target_repo not in APPROVED_REPOSITORIES:
        for stage_idx, stage_name in [
            (1, "Repository Intake"),
            (2, "AST Code Analysis"),
            (3, "Feature Discovery"),
            (4, "Task Specifications"),
            (5, "Reference Solutions"),
            (6, "Feature Tests"),
            (7, "Quality Validation"),
        ]:
            stages.append(
                StageStatus(
                    stage_id=stage_idx,
                    stage_name=stage_name,
                    status="UNSUPPORTED",
                    details=f"Repository '{target_repo}' is not in the approved repository registry.",
                )
            )
        return PipelineProgressReport(
            repo_id=target_repo,
            commit_sha=target_commit,
            stages=stages,
            recommended_next_action="show config",
            overall_status="UNSUPPORTED",
        )

    # -------------------------------------------------------------------------
    # Stage 1: Repository Intake & Git Checkout Verification
    # -------------------------------------------------------------------------
    checkout_dir = config.intake_dir / target_repo
    provenance_file = checkout_dir / "provenance.json"
    if not provenance_file.is_file():
        fallback_prov = config.intake_dir / f"{target_repo}.provenance.json"
        if fallback_prov.is_file():
            provenance_file = fallback_prov

    if not checkout_dir.is_dir() and not provenance_file.is_file():
        stage1 = StageStatus(
            stage_id=1,
            stage_name="Repository Intake",
            status="PENDING",
            details="Repository has not been checked out.",
            artifact_path=str(checkout_dir),
        )
    elif checkout_dir.is_dir() and not provenance_file.is_file():
        stage1 = StageStatus(
            stage_id=1,
            stage_name="Repository Intake",
            status="INVALID",
            details="Checkout directory exists but provenance metadata file is missing.",
            artifact_path=str(checkout_dir),
        )
    elif not checkout_dir.is_dir() and provenance_file.is_file():
        stage1 = StageStatus(
            stage_id=1,
            stage_name="Repository Intake",
            status="INVALID",
            details="Provenance file exists but checkout directory is missing on disk.",
            artifact_path=str(provenance_file),
        )
    else:
        try:
            prov_data = json.loads(provenance_file.read_text(encoding="utf-8"))
            provenance = ProvenanceRecord.from_dict(prov_data)
            if provenance.repository_id != target_repo:
                stage1 = StageStatus(
                    stage_id=1,
                    stage_name="Repository Intake",
                    status="INVALID",
                    details=f"Provenance repository mismatch: recorded '{provenance.repository_id}', expected '{target_repo}'.",
                    artifact_path=str(provenance_file),
                )
            elif target_commit and provenance.resolved_commit_sha.lower() != target_commit.lower():
                stage1 = StageStatus(
                    stage_id=1,
                    stage_name="Repository Intake",
                    status="INVALID",
                    details=(
                        f"Provenance commit mismatch: resolved '{provenance.resolved_commit_sha[:8]}', "
                        f"expected active commit '{target_commit[:8]}'."
                    ),
                    artifact_path=str(provenance_file),
                )
            else:
                stage1 = StageStatus(
                    stage_id=1,
                    stage_name="Repository Intake",
                    status="DONE",
                    details=f"Verified checkout at commit {provenance.resolved_commit_sha[:8]} with valid provenance.",
                    artifact_path=str(provenance_file),
                )
        except Exception as exc:
            stage1 = StageStatus(
                stage_id=1,
                stage_name="Repository Intake",
                status="INVALID",
                details=f"Provenance file is corrupted or schema-invalid: {exc}",
                artifact_path=str(provenance_file),
            )
    stages.append(stage1)

    # -------------------------------------------------------------------------
    # Stage 2: Static AST Code Analysis
    # -------------------------------------------------------------------------
    if target_repo != "click":
        stage2 = StageStatus(
            stage_id=2,
            stage_name="AST Code Analysis",
            status="UNSUPPORTED",
            details=f"Static AST analysis engine for '{target_repo}' is unsupported (only Click is supported in Phase 5B).",
        )
    else:
        analysis_path = config.workspace_root / "analysis" / target_repo / target_commit / "analysis.json"
        if not analysis_path.is_file():
            fallback_path = config.workspace_root / "analysis" / target_repo / "analysis.json"
            if fallback_path.is_file():
                analysis_path = fallback_path

        if not analysis_path.is_file():
            stage2 = StageStatus(
                stage_id=2,
                stage_name="AST Code Analysis",
                status="PENDING",
                details="No static AST analysis deliverable found.",
                artifact_path=str(analysis_path),
            )
        else:
            try:
                adata = json.loads(analysis_path.read_text(encoding="utf-8"))
                repo_meta = adata.get("repository", {})
                summary = adata.get("summary", {})
                if repo_meta.get("repository_id") != target_repo:
                    stage2 = StageStatus(
                        stage_id=2,
                        stage_name="AST Code Analysis",
                        status="INVALID",
                        details=f"Analysis report repository mismatch: '{repo_meta.get('repository_id')}' vs '{target_repo}'.",
                        artifact_path=str(analysis_path),
                    )
                elif target_commit and repo_meta.get("commit_sha", "").lower() != target_commit.lower():
                    stage2 = StageStatus(
                        stage_id=2,
                        stage_name="AST Code Analysis",
                        status="INVALID",
                        details=f"Analysis report commit mismatch: '{repo_meta.get('commit_sha')[:8]}' vs '{target_commit[:8]}'.",
                        artifact_path=str(analysis_path),
                    )
                elif summary.get("total_modules", 0) <= 0:
                    stage2 = StageStatus(
                        stage_id=2,
                        stage_name="AST Code Analysis",
                        status="INVALID",
                        details="Analysis report contains invalid inventory: zero modules parsed.",
                        artifact_path=str(analysis_path),
                    )
                else:
                    stage2 = StageStatus(
                        stage_id=2,
                        stage_name="AST Code Analysis",
                        status="DONE",
                        details=(
                            f"Valid AST analysis: {summary.get('total_modules')} modules, "
                            f"{summary.get('public_symbols_count', 0)} public symbols."
                        ),
                        artifact_path=str(analysis_path),
                    )
            except Exception as exc:
                stage2 = StageStatus(
                    stage_id=2,
                    stage_name="AST Code Analysis",
                    status="INVALID",
                    details=f"Analysis report JSON is corrupted: {exc}",
                    artifact_path=str(analysis_path),
                )
    stages.append(stage2)

    # -------------------------------------------------------------------------
    # Stage 3: Feature Opportunity Discovery
    # -------------------------------------------------------------------------
    if target_repo != "click":
        stage3 = StageStatus(
            stage_id=3,
            stage_name="Feature Discovery",
            status="UNSUPPORTED",
            details=f"Feature discovery engine for '{target_repo}' is not yet implemented (Phase 5C supports Click).",
        )
    else:
        disc_path = config.workspace_root / "discovery" / target_repo / target_commit / "opportunities.json"
        if not disc_path.is_file():
            fallback_disc = config.workspace_root / "discovery" / target_repo / "opportunities.json"
            if fallback_disc.is_file():
                disc_path = fallback_disc

        if not disc_path.is_file():
            stage3 = StageStatus(
                stage_id=3,
                stage_name="Feature Discovery",
                status="PENDING",
                details="No feature discovery report found.",
                artifact_path=str(disc_path),
            )
        else:
            try:
                ddata = json.loads(disc_path.read_text(encoding="utf-8"))
                if ddata.get("repository_id") != target_repo:
                    stage3 = StageStatus(
                        stage_id=3,
                        stage_name="Feature Discovery",
                        status="INVALID",
                        details=f"Discovery report repository mismatch: '{ddata.get('repository_id')}' vs '{target_repo}'.",
                        artifact_path=str(disc_path),
                    )
                elif target_commit and ddata.get("commit_sha", "").lower() != target_commit.lower():
                    stage3 = StageStatus(
                        stage_id=3,
                        stage_name="Feature Discovery",
                        status="INVALID",
                        details=f"Discovery report commit mismatch: '{ddata.get('commit_sha')[:8]}' vs '{target_commit[:8]}'.",
                        artifact_path=str(disc_path),
                    )
                else:
                    counts = ddata.get("counts_by_status", {})
                    accepted = counts.get("ACCEPTED", 0)
                    stage3 = StageStatus(
                        stage_id=3,
                        stage_name="Feature Discovery",
                        status="DONE",
                        details=f"Valid discovery report: {accepted} accepted opportunities evaluated.",
                        artifact_path=str(disc_path),
                    )
            except Exception as exc:
                stage3 = StageStatus(
                    stage_id=3,
                    stage_name="Feature Discovery",
                    status="INVALID",
                    details=f"Discovery report JSON is corrupted: {exc}",
                    artifact_path=str(disc_path),
                )
    stages.append(stage3)

    # -------------------------------------------------------------------------
    # Stage 4: Task Specification Generation
    # -------------------------------------------------------------------------
    if target_repo != "click":
        stage4 = StageStatus(
            stage_id=4,
            stage_name="Task Specifications",
            status="UNSUPPORTED",
            details=f"Task specification generator for '{target_repo}' is not yet implemented (Phase 5D supports Click).",
        )
    else:
        spec_path = config.workspace_root / "task_specs" / target_repo / target_commit / "task_specs.json"
        if not spec_path.is_file():
            stage4 = StageStatus(
                stage_id=4,
                stage_name="Task Specifications",
                status="PENDING",
                details="No task specification report found.",
                artifact_path=str(spec_path),
            )
        else:
            try:
                sdata = json.loads(spec_path.read_text(encoding="utf-8"))
                if sdata.get("repository_id") != target_repo:
                    stage4 = StageStatus(
                        stage_id=4,
                        stage_name="Task Specifications",
                        status="INVALID",
                        details=f"Specification report repository mismatch: '{sdata.get('repository_id')}' vs '{target_repo}'.",
                        artifact_path=str(spec_path),
                    )
                elif target_commit and sdata.get("commit_sha", "").lower() != target_commit.lower():
                    stage4 = StageStatus(
                        stage_id=4,
                        stage_name="Task Specifications",
                        status="INVALID",
                        details=f"Specification report commit mismatch: '{sdata.get('commit_sha')[:8]}' vs '{target_commit[:8]}'.",
                        artifact_path=str(spec_path),
                    )
                elif len(sdata.get("specifications", [])) <= 0:
                    stage4 = StageStatus(
                        stage_id=4,
                        stage_name="Task Specifications",
                        status="INVALID",
                        details="Specification report contains zero task specifications.",
                        artifact_path=str(spec_path),
                    )
                else:
                    count = len(sdata.get("specifications", []))
                    stage4 = StageStatus(
                        stage_id=4,
                        stage_name="Task Specifications",
                        status="DONE",
                        details=f"Valid specification report: {count} task specifications generated.",
                        artifact_path=str(spec_path),
                    )
            except Exception as exc:
                stage4 = StageStatus(
                    stage_id=4,
                    stage_name="Task Specifications",
                    status="INVALID",
                    details=f"Specification report JSON is corrupted: {exc}",
                    artifact_path=str(spec_path),
                )
    stages.append(stage4)

    # -------------------------------------------------------------------------
    # Stage 5: Reference Solution Generation
    # -------------------------------------------------------------------------
    if target_repo != "click":
        stage5 = StageStatus(
            stage_id=5,
            stage_name="Reference Solutions",
            status="UNSUPPORTED",
            details=f"Reference solution engine for '{target_repo}' is not yet implemented (Phase 5E supports Click).",
        )
    else:
        sol_report_path = config.workspace_root / "solutions" / target_repo / target_commit / "solutions_report.json"
        if not sol_report_path.is_file():
            stage5 = StageStatus(
                stage_id=5,
                stage_name="Reference Solutions",
                status="PENDING",
                details="No reference solution report found.",
                artifact_path=str(sol_report_path),
            )
        else:
            try:
                soldata = json.loads(sol_report_path.read_text(encoding="utf-8"))
                if soldata.get("repository_id") != target_repo:
                    stage5 = StageStatus(
                        stage_id=5,
                        stage_name="Reference Solutions",
                        status="INVALID",
                        details=f"Solution report repository mismatch: '{soldata.get('repository_id')}' vs '{target_repo}'.",
                        artifact_path=str(sol_report_path),
                    )
                elif target_commit and soldata.get("commit_sha", "").lower() != target_commit.lower():
                    stage5 = StageStatus(
                        stage_id=5,
                        stage_name="Reference Solutions",
                        status="INVALID",
                        details=f"Solution report commit mismatch: '{soldata.get('commit_sha')[:8]}' vs '{target_commit[:8]}'.",
                        artifact_path=str(sol_report_path),
                    )
                else:
                    solutions = soldata.get("solutions", [])
                    if not solutions or len(solutions) == 0:
                        stage5 = StageStatus(
                            stage_id=5,
                            stage_name="Reference Solutions",
                            status="INVALID",
                            details="Solution report contains zero solutions.",
                            artifact_path=str(sol_report_path),
                        )
                    else:
                        sol_dir = config.workspace_root / "solutions" / target_repo / target_commit
                        missing_patches = []
                        for sol in solutions:
                            tid = sol.get("task_id", "")
                            p1 = sol_dir / tid / "implementation.patch"
                            p2 = sol_dir / tid / "solution.patch"
                            if not p1.is_file() and not p2.is_file():
                                missing_patches.append(tid)

                        if missing_patches:
                            stage5 = StageStatus(
                                stage_id=5,
                                stage_name="Reference Solutions",
                                status="INVALID",
                                details=f"Solution bundle patches missing for tasks: {', '.join(missing_patches)}.",
                                artifact_path=str(sol_report_path),
                            )
                        else:
                            stage5 = StageStatus(
                                stage_id=5,
                                stage_name="Reference Solutions",
                                status="DONE",
                                details=f"Valid reference solutions: {len(solutions)} verified solution bundles generated.",
                                artifact_path=str(sol_report_path),
                            )
            except Exception as exc:
                stage5 = StageStatus(
                    stage_id=5,
                    stage_name="Reference Solutions",
                    status="INVALID",
                    details=f"Solution report JSON is corrupted: {exc}",
                    artifact_path=str(sol_report_path),
                )
    stages.append(stage5)

    # -------------------------------------------------------------------------
    # Stage 6: Feature Test Suite Generation
    # -------------------------------------------------------------------------
    if target_repo != "click":
        stage6 = StageStatus(
            stage_id=6,
            stage_name="Feature Tests",
            status="UNSUPPORTED",
            details=f"Feature test suite generator for '{target_repo}' is not yet implemented (Phase 5F supports Click).",
        )
    else:
        test_gen_path = config.workspace_root / "feature_tests" / target_repo / target_commit / "generation_report.json"
        if not test_gen_path.is_file():
            stage6 = StageStatus(
                stage_id=6,
                stage_name="Feature Tests",
                status="PENDING",
                details="No feature test generation report found.",
                artifact_path=str(test_gen_path),
            )
        else:
            try:
                tdata = json.loads(test_gen_path.read_text(encoding="utf-8"))
                if tdata.get("repository") != target_repo:
                    stage6 = StageStatus(
                        stage_id=6,
                        stage_name="Feature Tests",
                        status="INVALID",
                        details=f"Feature test report repository mismatch: '{tdata.get('repository')}' vs '{target_repo}'.",
                        artifact_path=str(test_gen_path),
                    )
                elif target_commit and tdata.get("base_commit", "").lower() != target_commit.lower():
                    stage6 = StageStatus(
                        stage_id=6,
                        stage_name="Feature Tests",
                        status="INVALID",
                        details=f"Feature test report commit mismatch: '{tdata.get('base_commit')[:8]}' vs '{target_commit[:8]}'.",
                        artifact_path=str(test_gen_path),
                    )
                else:
                    suites = tdata.get("suites", [])
                    if not suites or len(suites) == 0:
                        stage6 = StageStatus(
                            stage_id=6,
                            stage_name="Feature Tests",
                            status="INVALID",
                            details="Feature test report contains zero test suites.",
                            artifact_path=str(test_gen_path),
                        )
                    else:
                        stage6 = StageStatus(
                            stage_id=6,
                            stage_name="Feature Tests",
                            status="DONE",
                            details=f"Valid feature test suites: {len(suites)} independent test suites generated.",
                            artifact_path=str(test_gen_path),
                        )
            except Exception as exc:
                stage6 = StageStatus(
                    stage_id=6,
                    stage_name="Feature Tests",
                    status="INVALID",
                    details=f"Feature test report JSON is corrupted: {exc}",
                    artifact_path=str(test_gen_path),
                )
    stages.append(stage6)

    # -------------------------------------------------------------------------
    # Stage 7: Quality Validation Gates (G0–G6)
    # -------------------------------------------------------------------------
    isolated_val_path = config.workspace_root / "validation" / target_repo / target_commit / "validation_report.json"
    global_val_path = config.workspace_root / "validation" / "validation_report.json"

    val_path = isolated_val_path if isolated_val_path.is_file() else global_val_path
    if not val_path.is_file():
        stage7 = StageStatus(
            stage_id=7,
            stage_name="Quality Validation",
            status="PENDING",
            details=f"No quality validation report found for repository '{target_repo}'.",
            artifact_path=str(isolated_val_path),
        )
    else:
        try:
            vdata = json.loads(val_path.read_text(encoding="utf-8"))
            env = vdata.get("environment", {})
            env_repo = env.get("repository_id")
            env_commit = env.get("commit_sha")

            if env_repo and env_repo != target_repo:
                stage7 = StageStatus(
                    stage_id=7,
                    stage_name="Quality Validation",
                    status="PENDING",
                    details=f"No quality validation report found for repository '{target_repo}' (existing report is for '{env_repo}').",
                    artifact_path=str(val_path),
                )
            elif not env_repo and target_repo != "click":
                # Fallback global report without explicit repository metadata is Click-specific
                stage7 = StageStatus(
                    stage_id=7,
                    stage_name="Quality Validation",
                    status="PENDING",
                    details=f"No quality validation report found for repository '{target_repo}'.",
                    artifact_path=str(val_path),
                )
            elif env_commit and target_commit and env_commit.lower() != target_commit.lower():
                stage7 = StageStatus(
                    stage_id=7,
                    stage_name="Quality Validation",
                    status="INVALID",
                    details=f"Validation report commit mismatch: report is for '{env_commit[:8]}', expected active commit '{target_commit[:8]}'.",
                    artifact_path=str(val_path),
                )
            else:
                vsummary = vdata.get("summary", {})
                vstatus = vsummary.get("overall_status", "UNKNOWN")
                passed = vsummary.get("passed_tasks_count", 0)
                total = vsummary.get("total_tasks_evaluated", 0)

                if vstatus == "ALL_PASSED" and total > 0 and passed == total:
                    stage7 = StageStatus(
                        stage_id=7,
                        stage_name="Quality Validation",
                        status="DONE",
                        details=f"All quality gates PASSED ({passed}/{total} tasks passed across G0-G6).",
                        artifact_path=str(val_path),
                    )
                elif vstatus in ("FAILED", "FAIL", "BLOCKED", "VALIDATION_FAILED") or passed < total:
                    stage7 = StageStatus(
                        stage_id=7,
                        stage_name="Quality Validation",
                        status="FAILED",
                        details=f"Quality validation FAILED: status {vstatus} ({passed}/{total} tasks passed).",
                        artifact_path=str(val_path),
                    )
                else:
                    stage7 = StageStatus(
                        stage_id=7,
                        stage_name="Quality Validation",
                        status="INVALID",
                        details=f"Validation report has unexpected overall status '{vstatus}' ({passed}/{total} passed).",
                        artifact_path=str(val_path),
                    )
        except Exception as exc:
            stage7 = StageStatus(
                stage_id=7,
                stage_name="Quality Validation",
                status="INVALID",
                details=f"Quality validation report JSON is corrupted: {exc}",
                artifact_path=str(val_path),
            )
    stages.append(stage7)

    # -------------------------------------------------------------------------
    # Compute Recommended Next Action and Overall Status
    # -------------------------------------------------------------------------
    recommended_next_action = "tasks list"
    overall_status = "COMPLETE"

    failed_stages = [s for s in stages if s.status == "FAILED"]
    if failed_stages:
        recommended_next_action = "why did validation fail? (inspect gate failures)"
        overall_status = "BLOCKED"
    else:
        for st in stages:
            if st.status == "UNSUPPORTED":
                recommended_next_action = f"show config (backend for '{target_repo}' at {st.stage_name} is unsupported)"
                overall_status = "UNSUPPORTED"
                break
            elif st.status == "INVALID":
                if st.stage_id == 1:
                    recommended_next_action = f"intake {target_repo} (repair invalid intake)"
                elif st.stage_id == 2:
                    recommended_next_action = f"analyze {target_repo} (re-run corrupted analysis)"
                elif st.stage_id == 3:
                    recommended_next_action = f"discover opportunities for {target_repo}"
                elif st.stage_id == 4:
                    recommended_next_action = f"generate specs for {target_repo}"
                elif st.stage_id == 5:
                    recommended_next_action = f"generate solutions for {target_repo}"
                elif st.stage_id == 6:
                    recommended_next_action = f"generate tests for {target_repo}"
                elif st.stage_id == 7:
                    recommended_next_action = "validate tasks (re-run corrupted validation)"
                overall_status = "BLOCKED"
                break
            elif st.status == "PENDING":
                if st.stage_id == 1:
                    recommended_next_action = f"intake {target_repo}"
                elif st.stage_id == 2:
                    recommended_next_action = f"analyze {target_repo}"
                elif st.stage_id == 3:
                    recommended_next_action = f"discover opportunities for {target_repo}"
                elif st.stage_id == 4:
                    recommended_next_action = f"generate specs for {target_repo}"
                elif st.stage_id == 5:
                    recommended_next_action = f"generate solutions for {target_repo}"
                elif st.stage_id == 6:
                    recommended_next_action = f"generate tests for {target_repo}"
                elif st.stage_id == 7:
                    recommended_next_action = "validate tasks"
                overall_status = "IN_PROGRESS"
                break

    return PipelineProgressReport(
        repo_id=target_repo,
        commit_sha=target_commit,
        stages=stages,
        recommended_next_action=recommended_next_action,
        overall_status=overall_status,
    )
