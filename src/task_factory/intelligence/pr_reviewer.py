"""
GitHub PR Review Mode (`workee pr-review [path]`).

Audits files changed in a Pull Request / Git diff using Workee's AST, hygiene,
and optional LLM quality analyzers, and emits a structured PR review verdict
plus a ready-to-post GitHub Markdown review comment.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from task_factory.git import is_valid_git_repository, run_git

from .quality import CodeQualityAnalyzer, QualityFinding, SuggestedPatch, UnusualFileFinding
from .scanner import ProjectScanner

_SEVERITY_RANK = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}


@dataclass
class PRReviewReport:
    """Diff-scoped Pull Request review report."""

    schema_version: str
    generated_at_utc: str
    project_root: str
    repo_name: str
    base_ref: str
    head_ref: str
    verdict: str  # "APPROVE" | "COMMENT" | "REQUEST_CHANGES"
    should_fail: bool
    changed_files: List[str] = field(default_factory=list)
    findings: List[QualityFinding] = field(default_factory=list)
    unusual_files: List[UnusualFileFinding] = field(default_factory=list)
    recommended_patches: List[SuggestedPatch] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "generated_at_utc": self.generated_at_utc,
            "project_root": self.project_root,
            "repo_name": self.repo_name,
            "base_ref": self.base_ref,
            "head_ref": self.head_ref,
            "verdict": self.verdict,
            "should_fail": self.should_fail,
            "changed_files": list(self.changed_files),
            "findings": [f.to_dict() for f in self.findings],
            "unusual_files": [u.to_dict() for u in self.unusual_files],
            "recommended_patches": [p.to_dict() for p in self.recommended_patches],
            "warnings": list(self.warnings),
        }


def _collect_changed_files(root: Path, base_ref: str, head_ref: str) -> List[str]:
    """Collect changed workspace-relative paths via `git diff` (read-only)."""
    if not is_valid_git_repository(root):
        return []

    for args in (
        ["diff", "--name-only", f"{base_ref}...{head_ref}"],
        ["diff", "--name-only", "HEAD~1", "HEAD"],
    ):
        try:
            proc = run_git(args, cwd=root, timeout=10.0, check=False)
            if proc.returncode == 0:
                files = [ln.strip().replace("\\", "/") for ln in proc.stdout.splitlines() if ln.strip()]
                if files:
                    return sorted(set(files))
        except Exception:
            continue

    try:
        porcelain = run_git(["status", "--porcelain"], cwd=root, timeout=10.0, check=False)
        if porcelain.returncode == 0:
            files = []
            for ln in porcelain.stdout.splitlines():
                if len(ln) > 3:
                    path_part = ln[3:].strip().split(" -> ")[-1].replace("\\", "/")
                    if path_part:
                        files.append(path_part)
            return sorted(set(files))
    except Exception:
        pass
    return []


class PRReviewEngine:
    """Runs diff-scoped quality & hygiene checks for Pull Requests."""

    SCHEMA_VERSION = "1.0.0"

    def review(
        self,
        path: str | Path = ".",
        *,
        base_ref: str = "origin/main",
        head_ref: str = "HEAD",
        provider_name: str = "mock",
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        fail_on_severity: Optional[str] = None,
        max_files: int = 2000,
        max_depth: int = 12,
    ) -> PRReviewReport:
        now_utc = datetime.now(timezone.utc).isoformat()
        scan_report = ProjectScanner(max_files=max_files, max_depth=max_depth).scan(path)
        root = Path(scan_report.project_root)

        changed_files = _collect_changed_files(root, base_ref, head_ref)
        changed_set = set(changed_files)
        warnings: List[str] = []

        quality_report = CodeQualityAnalyzer().analyze(
            root,
            scan_report,
            source_type="local",
            target_label=str(path),
            provider_name=provider_name,
            api_key=api_key,
            model_name=model_name,
            suggest_fixes=True,
        )

        if changed_set:
            scoped_findings = [
                f for f in quality_report.findings
                if f.file_path.replace("\\", "/") in changed_set
            ]
            scoped_unusual = [
                u for u in quality_report.unusual_files
                if u.path.replace("\\", "/") in changed_set
            ]
            scoped_patches = [
                p for p in quality_report.recommended_patches
                if p.file_path.replace("\\", "/") in changed_set
            ]
        else:
            warnings.append("No git diff detected; reviewing full repository findings.")
            scoped_findings = list(quality_report.findings)
            scoped_unusual = list(quality_report.unusual_files)
            scoped_patches = list(quality_report.recommended_patches)

        has_blocker = any(f.severity in ("CRITICAL", "HIGH") for f in scoped_findings) or any(
            u.category == "sensitive_redacted" for u in scoped_unusual
        )
        if has_blocker:
            verdict = "REQUEST_CHANGES"
        elif scoped_findings or scoped_unusual:
            verdict = "COMMENT"
        else:
            verdict = "APPROVE"

        should_fail = False
        if fail_on_severity:
            threshold = _SEVERITY_RANK.get(fail_on_severity.upper(), 4)
            should_fail = any(
                _SEVERITY_RANK.get(f.severity.upper(), 0) >= threshold
                for f in scoped_findings
            )

        return PRReviewReport(
            schema_version=self.SCHEMA_VERSION,
            generated_at_utc=now_utc,
            project_root=str(root),
            repo_name=scan_report.repo_name,
            base_ref=base_ref,
            head_ref=head_ref,
            verdict=verdict,
            should_fail=should_fail,
            changed_files=changed_files,
            findings=scoped_findings,
            unusual_files=scoped_unusual,
            recommended_patches=scoped_patches,
            warnings=warnings + list(quality_report.warnings),
        )


def format_pr_review_markdown(report: PRReviewReport) -> str:
    """Render a GitHub-ready Markdown Pull Request review comment."""
    lines = [
        f"## Workee AI CTO PR Review — `{report.verdict}`",
        "",
        f"- **Repository:** `{report.repo_name}`",
        f"- **Diff Scope:** `{report.base_ref}...{report.head_ref}` ({len(report.changed_files)} changed file(s))",
        f"- **Findings:** {len(report.findings)} | **Unusual/Secret Files:** {len(report.unusual_files)}",
        "",
    ]

    if report.findings:
        lines.append("### Findings")
        for f in report.findings[:15]:
            lines.append(
                f"- **[{f.severity}]** `{f.file_path}:{f.line_start}` — {f.title} (`{f.status}`)\n"
                f"  - *Action:* {f.recommended_action}"
            )
        lines.append("")

    if report.unusual_files:
        lines.append("### Unusual / Sensitive Files")
        for u in report.unusual_files[:10]:
            lines.append(f"- **[{u.category}]** `{u.path}` — {u.reason}")
        lines.append("")

    if report.recommended_patches:
        lines.append("### Suggested Fixes")
        for p in report.recommended_patches[:3]:
            lines.append(f"<details><summary>{p.file_path} ({p.verification_status})</summary>\n\n```diff\n{p.unified_diff.rstrip()}\n```\n</details>")
        lines.append("")

    if not report.findings and not report.unusual_files:
        lines.append("No quality, security, or hygiene blockers found in the changed files.")
        lines.append("")

    if report.warnings:
        lines.append("### Notes")
        for w in report.warnings:
            lines.append(f"- {w}")

    return "\n".join(lines).rstrip()
