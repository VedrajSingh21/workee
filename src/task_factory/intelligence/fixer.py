"""
Phase 6: Agentic Execution Engine (`workee fix [path]`).

Runs a bounded, permission-controlled Plan -> Diff -> Confirm -> Apply -> Verify
loop on a local project repository, rolling back automatically if existing tests fail.
"""

from __future__ import annotations

import ast
import difflib
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .github_ingest import is_github_url
from .quality import CodeQualityAnalyzer, QualityFinding, SuggestedPatch
from .scanner import ProjectScanner


@dataclass
class FixSessionReport:
    """Structured result of `workee fix`."""

    schema_version: str
    generated_at_utc: str
    project_root: str
    status: str  # "APPLIED_AND_VERIFIED" | "DECLINED" | "ROLLED_BACK_ON_TEST_FAILURE" | "NO_FIXABLE_FINDINGS"
    selected_finding: Optional[Dict[str, Any]] = None
    target_file: Optional[str] = None
    diff_preview: str = ""
    applied: bool = False
    verified: bool = False
    test_output: str = ""
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _apply_unified_diff_to_text(original: str, diff_text: str) -> Optional[str]:
    """
    Apply a single-file unified diff (from Workee's patch synthesizer) to `original`.
    Returns updated text or None if hunks do not match cleanly.
    """
    orig_lines = original.splitlines(keepends=True)
    diff_lines = diff_text.splitlines(keepends=True)
    hunks: List[tuple[int, int, List[str]]] = []

    i = 0
    while i < len(diff_lines):
        line = diff_lines[i]
        if line.startswith("@@"):
            # Parse @@ -start,count +start,count @@
            header = line.split("@@")[1].strip()
            old_part = header.split(" ")[0]  # -start,count
            old_nums = old_part[1:].split(",")
            old_start = int(old_nums[0])
            old_count = int(old_nums[1]) if len(old_nums) > 1 else 1
            i += 1
            hunk_body: List[str] = []
            while i < len(diff_lines) and not diff_lines[i].startswith(("@@", "--- ", "+++ ")):
                hunk_body.append(diff_lines[i])
                i += 1
            hunks.append((old_start, old_count, hunk_body))
        else:
            i += 1

    if not hunks:
        return None

    result: List[str] = []
    cursor = 0
    for old_start, _old_count, body in hunks:
        target_idx = max(0, old_start - 1)
        if target_idx < cursor or target_idx > len(orig_lines):
            return None
        result.extend(orig_lines[cursor:target_idx])
        idx = target_idx
        for hline in body:
            if not hline:
                continue
            prefix = hline[0]
            content = hline[1:]
            if prefix == " ":
                if idx >= len(orig_lines) or orig_lines[idx].rstrip("\r\n") != content.rstrip("\r\n"):
                    return None
                result.append(orig_lines[idx])
                idx += 1
            elif prefix == "-":
                if idx >= len(orig_lines) or orig_lines[idx].rstrip("\r\n") != content.rstrip("\r\n"):
                    return None
                idx += 1
            elif prefix == "+":
                result.append(content)
        cursor = idx
    result.extend(orig_lines[cursor:])
    return "".join(result)


class AgenticFixEngine:
    """Permission-gated Plan -> Edit -> Test -> Verify engine for local repositories."""

    SCHEMA_VERSION = "1.0.0"

    def fix(
        self,
        target: str | Path,
        *,
        issue: Optional[str] = None,
        auto_approve: bool = False,
        confirm_fn: Optional[Callable[[str], bool]] = None,
        provider_name: str = "mock",
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        max_files: int = 2000,
        max_depth: int = 12,
    ) -> FixSessionReport:
        if isinstance(target, str) and is_github_url(target):
            raise ValueError(
                "`workee fix` operates on local project directories only. "
                "Clone the repository locally first, or use `workee quality <url>` for report-only analysis."
            )

        now_utc = datetime.now(timezone.utc).isoformat()
        scanner = ProjectScanner(max_files=max_files, max_depth=max_depth)
        scan_report = scanner.scan(target)
        project_root = Path(scan_report.project_root)

        qa = CodeQualityAnalyzer()
        quality_report = qa.analyze(
            project_root,
            scan_report,
            source_type="local",
            target_label=str(target),
            provider_name=provider_name,
            api_key=api_key,
            model_name=model_name,
            suggest_fixes=True,
        )

        # Match a patchable finding
        selected_finding: Optional[QualityFinding] = None
        selected_patch: Optional[SuggestedPatch] = None
        issue_norm = (issue or "").strip().lower()

        for patch in quality_report.recommended_patches:
            if not patch.unified_diff.strip():
                continue
            matching = next(
                (f for f in quality_report.findings if f.file_path == patch.file_path),
                None,
            )
            if issue_norm:
                hay = f"{patch.title} {patch.file_path} {matching.title if matching else ''}".lower()
                if issue_norm not in hay:
                    continue
            selected_patch = patch
            selected_finding = matching
            break

        if not selected_patch:
            return FixSessionReport(
                schema_version=self.SCHEMA_VERSION,
                generated_at_utc=now_utc,
                project_root=str(project_root),
                status="NO_FIXABLE_FINDINGS",
                warnings=[
                    "No automated patch candidate matched the repository findings."
                    if not issue_norm
                    else f"No automated patch candidate matched '--issue {issue}'."
                ],
            )

        target_file = (project_root / selected_patch.file_path).resolve()
        if not target_file.is_file():
            return FixSessionReport(
                schema_version=self.SCHEMA_VERSION,
                generated_at_utc=now_utc,
                project_root=str(project_root),
                status="NO_FIXABLE_FINDINGS",
                warnings=[f"Target file does not exist: {selected_patch.file_path}"],
            )

        original_text = target_file.read_text(encoding="utf-8")
        updated_text = _apply_unified_diff_to_text(original_text, selected_patch.unified_diff)
        if updated_text is None:
            return FixSessionReport(
                schema_version=self.SCHEMA_VERSION,
                generated_at_utc=now_utc,
                project_root=str(project_root),
                status="NO_FIXABLE_FINDINGS",
                target_file=selected_patch.file_path,
                diff_preview=selected_patch.unified_diff,
                warnings=["Synthesized diff could not be applied cleanly to the current file."],
            )

        diff_preview = "".join(
            difflib.unified_diff(
                original_text.splitlines(keepends=True),
                updated_text.splitlines(keepends=True),
                fromfile=f"a/{selected_patch.file_path}",
                tofile=f"b/{selected_patch.file_path}",
            )
        )

        # Permission gate
        approved = bool(auto_approve)
        if not approved and confirm_fn is not None:
            prompt = (
                f"\nProposed fix for {selected_patch.file_path} ({selected_patch.title}):\n"
                f"{diff_preview}\nApply this change and run verification tests? [y/N]: "
            )
            try:
                approved = bool(confirm_fn(prompt))
            except Exception:
                approved = False

        if not approved:
            return FixSessionReport(
                schema_version=self.SCHEMA_VERSION,
                generated_at_utc=now_utc,
                project_root=str(project_root),
                status="DECLINED",
                selected_finding=selected_finding.to_dict() if selected_finding else None,
                target_file=selected_patch.file_path,
                diff_preview=diff_preview,
                applied=False,
                verified=False,
            )

        # Apply edit and invalidate any existing .pyc for the modified module
        target_file.write_text(updated_text, encoding="utf-8")
        if target_file.suffix.lower() == ".py":
            pycache_dir = target_file.parent / "__pycache__"
            if pycache_dir.is_dir():
                for pyc in pycache_dir.glob(f"{target_file.stem}.*.pyc"):
                    pyc.unlink(missing_ok=True)

        # Verify: Python AST check + pytest if tests exist
        if target_file.suffix.lower() == ".py":
            try:
                ast.parse(updated_text, filename=str(target_file))
            except SyntaxError as exc:
                target_file.write_text(original_text, encoding="utf-8")
                return FixSessionReport(
                    schema_version=self.SCHEMA_VERSION,
                    generated_at_utc=now_utc,
                    project_root=str(project_root),
                    status="ROLLED_BACK_ON_TEST_FAILURE",
                    selected_finding=selected_finding.to_dict() if selected_finding else None,
                    target_file=selected_patch.file_path,
                    diff_preview=diff_preview,
                    applied=False,
                    verified=False,
                    test_output=f"SyntaxError after edit (rolled back): {exc}",
                )

        has_tests = bool(scan_report.structure.test_files)
        test_output = "No existing test suite detected; Python syntax verified."
        if has_tests:
            try:
                proc = subprocess.run(
                    [sys.executable, "-B", "-m", "pytest", "-q"],
                    cwd=str(project_root),
                    capture_output=True,
                    text=True,
                    timeout=60,
                    shell=False,
                )
                test_output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()[-2500:]
                if proc.returncode != 0:
                    target_file.write_text(original_text, encoding="utf-8")
                    return FixSessionReport(
                        schema_version=self.SCHEMA_VERSION,
                        generated_at_utc=now_utc,
                        project_root=str(project_root),
                        status="ROLLED_BACK_ON_TEST_FAILURE",
                        selected_finding=selected_finding.to_dict() if selected_finding else None,
                        target_file=selected_patch.file_path,
                        diff_preview=diff_preview,
                        applied=False,
                        verified=False,
                        test_output=test_output,
                    )
            except subprocess.TimeoutExpired:
                target_file.write_text(original_text, encoding="utf-8")
                return FixSessionReport(
                    schema_version=self.SCHEMA_VERSION,
                    generated_at_utc=now_utc,
                    project_root=str(project_root),
                    status="ROLLED_BACK_ON_TEST_FAILURE",
                    selected_finding=selected_finding.to_dict() if selected_finding else None,
                    target_file=selected_patch.file_path,
                    diff_preview=diff_preview,
                    applied=False,
                    verified=False,
                    test_output="pytest timed out after 60s; edit rolled back.",
                )

        return FixSessionReport(
            schema_version=self.SCHEMA_VERSION,
            generated_at_utc=now_utc,
            project_root=str(project_root),
            status="APPLIED_AND_VERIFIED",
            selected_finding=selected_finding.to_dict() if selected_finding else None,
            target_file=selected_patch.file_path,
            diff_preview=diff_preview,
            applied=True,
            verified=True,
            test_output=test_output,
        )


def format_fix_report(report: FixSessionReport) -> str:
    """Human-readable terminal output for `workee fix`."""
    lines = [
        f"Workee Agentic Fix Report [{report.status}]",
        f"  Project Root: {report.project_root}",
    ]
    if report.target_file:
        lines.append(f"  Target File:  {report.target_file}")
    lines.append(f"  Applied:      {'YES' if report.applied else 'NO'}")
    lines.append(f"  Verified:     {'YES' if report.verified else 'NO'}")
    if report.diff_preview:
        lines.extend(["", "Diff Preview:", report.diff_preview.rstrip()])
    if report.test_output:
        lines.extend(["", "Verification Output:", report.test_output])
    if report.warnings:
        lines.append("")
        lines.append("Warnings:")
        for w in report.warnings:
            lines.append(f"  - {w}")
    return "\n".join(lines)
