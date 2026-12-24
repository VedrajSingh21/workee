"""
Report-only deterministic + optional-LLM Code Quality Analysis Engine.

Analyzes local repositories or sandbox-cloned GitHub repositories without
ever modifying the target codebase. Produces severity-ranked findings with
explicit epistemic separation (`CONFIRMED` deterministic vs `INFERRED` LLM).
"""

from __future__ import annotations

import ast
import datetime
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from task_factory.agent.knowledge_models import redact_secrets_in_text

from .go_analyzer import analyze_go_quality
from .js_analyzer import analyze_js_ts_quality
from .llm_reviewer import LLMCodeQualityReviewer, LLM_PROVIDER_NAMES
from .models import ProjectScanReport
from .patch_verifier import SuggestedPatch, synthesize_and_verify_patches

LOCKFILE_NAMES: Set[str] = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "uv.lock",
    "poetry.lock",
    "pipfile.lock",
    "cargo.lock",
    "go.sum",
}

TEMP_AND_JUNK_NAMES: Set[str] = {
    ".ds_store",
    "thumbs.db",
    "desktop.ini",
}
TEMP_AND_JUNK_SUFFIXES: Tuple[str, ...] = (".tmp", ".bak", ".swp", ".swo", ".orig", ".log")
BINARY_SUFFIXES: Set[str] = {
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".o",
    ".a",
    ".pyc",
    ".pyo",
    ".class",
    ".jar",
    ".zip",
    ".tar",
    ".gz",
}
OVERSIZED_TEXT_BYTES = 262_144  # 256 KB
MAX_MODULE_LINES = 500
MAX_FUNCTION_LINES = 80
HIGH_COMPLEXITY_THRESHOLD = 12
_SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


@dataclass
class QualityFinding:
    """Single code quality, bug, or security finding."""

    id: str
    severity: str  # "CRITICAL" | "HIGH" | "MEDIUM" | "LOW"
    category: str
    status: str  # "CONFIRMED" | "INFERRED"
    file_path: str
    line_start: int
    line_end: int
    title: str
    evidence: str
    recommended_action: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class UnusualFileFinding:
    """Flagged unusual, generated, binary, oversized, or sensitive file."""

    path: str
    category: str  # "binary" | "temp_or_os_junk" | "oversized" | "sensitive_redacted"
    reason: str
    size_bytes: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TestExecutionSummary:
    """Result of optional opted-in test execution."""

    status: str  # "NOT_RUN" | "PASSED" | "FAILED" | "SKIPPED" | "ERROR"
    command: Optional[str] = None
    exit_code: Optional[int] = None
    summary: str = "Test execution not requested (use --run-tests to opt in)."

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class CodeQualityReport:
    """Complete report-only output of `workee quality`."""

    schema_version: str
    generated_at_utc: str
    target: str
    source_type: str  # "local" | "github"
    repo_name: str
    report_only_guaranteed: bool
    llm_review_status: str
    test_execution: TestExecutionSummary
    summary_counts: Dict[str, int] = field(default_factory=dict)
    findings: List[QualityFinding] = field(default_factory=list)
    unusual_files: List[UnusualFileFinding] = field(default_factory=list)
    recommended_patches: List[SuggestedPatch] = field(default_factory=list)
    unsupported_notes: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "generated_at_utc": self.generated_at_utc,
            "target": self.target,
            "source_type": self.source_type,
            "repo_name": self.repo_name,
            "report_only_guaranteed": self.report_only_guaranteed,
            "llm_review_status": self.llm_review_status,
            "test_execution": self.test_execution.to_dict(),
            "summary_counts": dict(self.summary_counts),
            "findings": [f.to_dict() for f in self.findings],
            "unusual_files": [u.to_dict() for u in self.unusual_files],
            "recommended_patches": [p.to_dict() for p in self.recommended_patches],
            "unsupported_notes": list(self.unsupported_notes),
            "warnings": list(self.warnings),
        }


def _estimate_cyclomatic_complexity(fn_node: ast.AST) -> int:
    """Compute a deterministic branch-based complexity score for a Python function."""
    score = 1
    for node in ast.walk(fn_node):
        if isinstance(node, (ast.If, ast.While, ast.For, ast.AsyncFor, ast.ExceptHandler, ast.With, ast.AsyncWith, ast.IfExp)):
            score += 1
        elif isinstance(node, ast.BoolOp):
            score += max(0, len(node.values) - 1)
    return score


def _call_name(node: ast.Call) -> str:
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
        return f"{node.func.value.id}.{node.func.attr}"
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return ""


def _is_shell_true(node: ast.Call) -> bool:
    for kw in node.keywords:
        if kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
            return True
    return False


def _is_binary_sample(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            chunk = fh.read(1024)
        return b"\x00" in chunk
    except OSError:
        return False


class CodeQualityAnalyzer:
    """Deterministic + optional-LLM code quality analyzer (strictly report-only)."""

    SCHEMA_VERSION = "1.0"

    def analyze(
        self,
        root: Path,
        scan_report: ProjectScanReport,
        *,
        source_type: str = "local",
        target_label: str = ".",
        provider_name: str = "mock",
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        run_tests: bool = False,
        suggest_fixes: bool = True,
    ) -> CodeQualityReport:
        if source_type == "github" and run_tests:
            raise ValueError("GitHub URL audits are read-only; use a trusted local checkout for test execution.")
        unusual = self._detect_unusual_files(root, scan_report)
        findings = self._analyze_python_ast_quality(root, scan_report)
        findings.extend(analyze_js_ts_quality(root, scan_report, QualityFinding))
        findings.extend(analyze_go_quality(root, scan_report, QualityFinding))

        llm_status = "SKIPPED_OFFLINE (deterministic checks only; select an explicit --provider for optional AI review)"
        llm_patches: List[SuggestedPatch] = []
        if provider_name in LLM_PROVIDER_NAMES:
            llm_findings, llm_patches, llm_status = LLMCodeQualityReviewer().review(
                root,
                scan_report,
                findings,
                QualityFinding,
                provider_name=provider_name,
                api_key=api_key,
                model_name=model_name,
                run_tests=run_tests,
            )
            findings.extend(llm_findings)

        # Sort findings by severity then file/line
        findings.sort(
            key=lambda f: (_SEVERITY_ORDER.get(f.severity, 99), f.file_path, f.line_start, f.id)
        )
        # Re-number IDs sequentially for clean reporting
        for idx, finding in enumerate(findings, start=1):
            finding.id = f"QUAL-{idx:03d}"

        deterministic_patches = (
            synthesize_and_verify_patches(root, findings, run_tests=run_tests)
            if suggest_fixes
            else []
        )
        recommended_patches = deterministic_patches + (llm_patches if suggest_fixes else [])

        counts = {
            "CRITICAL": sum(1 for f in findings if f.severity == "CRITICAL"),
            "HIGH": sum(1 for f in findings if f.severity == "HIGH"),
            "MEDIUM": sum(1 for f in findings if f.severity == "MEDIUM"),
            "LOW": sum(1 for f in findings if f.severity == "LOW"),
            "TOTAL": len(findings),
            "UNUSUAL_FILES": len(unusual),
            "VERIFIED_FIXES": sum(1 for p in recommended_patches if p.verification_status == "VERIFIED_FIX"),
        }

        test_summary = (
            self._run_optional_tests(root, scan_report)
            if run_tests
            else TestExecutionSummary(status="NOT_RUN")
        )

        return CodeQualityReport(
            schema_version=self.SCHEMA_VERSION,
            generated_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            target=target_label,
            source_type=source_type,
            repo_name=scan_report.repo_name,
            report_only_guaranteed=True,
            llm_review_status=llm_status,
            test_execution=test_summary,
            summary_counts=counts,
            findings=findings,
            unusual_files=unusual,
            recommended_patches=recommended_patches,
            unsupported_notes=list(scan_report.technologies.unknown_or_unsupported),
            warnings=list(scan_report.warnings),
        )

    def _detect_unusual_files(
        self, root: Path, scan_report: ProjectScanReport
    ) -> List[UnusualFileFinding]:
        unusual: List[UnusualFileFinding] = []
        seen: Set[str] = set()

        for sens in scan_report.structure.sensitive_files_redacted:
            if sens not in seen:
                seen.add(sens)
                unusual.append(
                    UnusualFileFinding(
                        path=sens,
                        category="sensitive_redacted",
                        reason="Matches credential/secret filename pattern (content not read).",
                    )
                )

        # Inspect top-level files + source/doc/config paths safely
        candidate_paths = list(scan_report.structure.top_level_files) + [
            m.rel_path for m in scan_report.modules
        ]
        # Also walk non-ignored files lightly via root rglob? No—stick to fast stat on known files + top_level
        for rel in candidate_paths:
            if rel in seen:
                continue
            fpath = root / rel
            if not fpath.is_file():
                continue
            lower_name = fpath.name.lower()
            try:
                size = fpath.stat().st_size
            except OSError:
                continue

            if lower_name in TEMP_AND_JUNK_NAMES or lower_name.endswith(TEMP_AND_JUNK_SUFFIXES):
                seen.add(rel)
                unusual.append(
                    UnusualFileFinding(
                        path=rel,
                        category="temp_or_os_junk",
                        reason="Temporary, backup, log, or OS metadata file.",
                        size_bytes=size,
                    )
                )
            elif fpath.suffix.lower() in BINARY_SUFFIXES or _is_binary_sample(fpath):
                seen.add(rel)
                unusual.append(
                    UnusualFileFinding(
                        path=rel,
                        category="binary",
                        reason="Binary or compiled artifact detected inside repository.",
                        size_bytes=size,
                    )
                )
            elif size > OVERSIZED_TEXT_BYTES and lower_name not in LOCKFILE_NAMES:
                seen.add(rel)
                unusual.append(
                    UnusualFileFinding(
                        path=rel,
                        category="oversized",
                        reason=f"File size ({size} bytes) exceeds {OVERSIZED_TEXT_BYTES} byte threshold.",
                        size_bytes=size,
                    )
                )

        # Also check root directory for stray temp/junk/binary files missed above
        try:
            for entry in sorted(root.iterdir(), key=lambda p: p.name.lower()):
                if entry.is_symlink() or not entry.is_file():
                    continue
                rel = entry.name
                if rel in seen:
                    continue
                lower_name = rel.lower()
                if lower_name in TEMP_AND_JUNK_NAMES or lower_name.endswith(TEMP_AND_JUNK_SUFFIXES):
                    seen.add(rel)
                    unusual.append(
                        UnusualFileFinding(
                            path=rel,
                            category="temp_or_os_junk",
                            reason="Temporary, backup, log, or OS metadata file.",
                            size_bytes=entry.stat().st_size,
                        )
                    )
                elif entry.suffix.lower() in BINARY_SUFFIXES:
                    seen.add(rel)
                    unusual.append(
                        UnusualFileFinding(
                            path=rel,
                            category="binary",
                            reason="Binary or compiled artifact detected at repository root.",
                            size_bytes=entry.stat().st_size,
                        )
                    )
        except OSError:
            pass

        return unusual

    def _analyze_python_ast_quality(
        self, root: Path, scan_report: ProjectScanReport
    ) -> List[QualityFinding]:
        findings: List[QualityFinding] = []
        source_modules = [
            m for m in scan_report.modules
            if m.language == "Python"
            and not any(part in {"tests", "test"} for part in Path(m.rel_path).parts)
            and not Path(m.rel_path).name.startswith("test_")
        ]

        if source_modules and not scan_report.structure.test_files:
            findings.append(
                QualityFinding(
                    id="QUAL-000",
                    severity="HIGH",
                    category="testing_gap",
                    status="CONFIRMED",
                    file_path="(repository)",
                    line_start=1,
                    line_end=1,
                    title="No automated test files detected",
                    evidence=f"Found {len(source_modules)} Python source module(s) and 0 test files.",
                    recommended_action="Add a tests/ directory with pytest unit tests for core modules.",
                )
            )

        for mod in scan_report.modules:
            if mod.language != "Python":
                continue
            if mod.parsing_status == "SYNTAX_ERROR":
                findings.append(
                    QualityFinding(
                        id="QUAL-000",
                        severity="CRITICAL",
                        category="syntax_error",
                        status="CONFIRMED",
                        file_path=mod.rel_path,
                        line_start=1,
                        line_end=1,
                        title="Python syntax error prevents parsing",
                        evidence=mod.syntax_error or "SyntaxError",
                        recommended_action="Fix syntax error before running or shipping this module.",
                    )
                )
                continue

            if mod.parsing_status != "SUCCESS":
                continue

            if mod.line_count > MAX_MODULE_LINES:
                findings.append(
                    QualityFinding(
                        id="QUAL-000",
                        severity="MEDIUM",
                        category="maintainability",
                        status="CONFIRMED",
                        file_path=mod.rel_path,
                        line_start=1,
                        line_end=mod.line_count,
                        title=f"Oversized module ({mod.line_count} lines)",
                        evidence=f"Module exceeds {MAX_MODULE_LINES} lines.",
                        recommended_action="Split cohesive responsibilities into smaller submodules.",
                    )
                )

            fpath = root / mod.rel_path
            try:
                source = fpath.read_text(encoding="utf-8", errors="replace")
                tree = ast.parse(source, filename=mod.rel_path)
            except (OSError, SyntaxError):
                continue

            self._inspect_module_ast(mod.rel_path, tree, findings)

        return findings

    def _inspect_module_ast(
        self, rel_path: str, tree: ast.Module, findings: List[QualityFinding]
    ) -> None:
        is_init = Path(rel_path).name == "__init__.py"
        imported_bindings: List[Tuple[str, int]] = []
        used_names: Set[str] = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Load, ast.Del)):
                used_names.add(node.id)
            elif isinstance(node, ast.ExceptHandler):
                if node.type is None:
                    findings.append(
                        QualityFinding(
                            id="QUAL-000",
                            severity="HIGH",
                            category="error_handling",
                            status="CONFIRMED",
                            file_path=rel_path,
                            line_start=node.lineno,
                            line_end=getattr(node, "end_lineno", node.lineno),
                            title="Bare 'except:' clause catches SystemExit/KeyboardInterrupt",
                            evidence=f"Bare except at line {node.lineno}.",
                            recommended_action="Catch specific exception classes (e.g. ValueError, OSError).",
                        )
                    )
                elif len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
                    findings.append(
                        QualityFinding(
                            id="QUAL-000",
                            severity="MEDIUM",
                            category="error_handling",
                            status="CONFIRMED",
                            file_path=rel_path,
                            line_start=node.lineno,
                            line_end=getattr(node, "end_lineno", node.lineno),
                            title="Swallowed exception ('except ...: pass')",
                            evidence=f"Exception handler silently passes at line {node.lineno}.",
                            recommended_action="Log, re-raise, or handle the failure explicitly.",
                        )
                    )
            elif isinstance(node, ast.Call):
                cname = _call_name(node)
                if cname in {"eval", "exec"}:
                    findings.append(
                        QualityFinding(
                            id="QUAL-000",
                            severity="CRITICAL",
                            category="security",
                            status="CONFIRMED",
                            file_path=rel_path,
                            line_start=node.lineno,
                            line_end=getattr(node, "end_lineno", node.lineno),
                            title=f"Dynamic code execution via '{cname}()'",
                            evidence=f"Call to {cname}() at line {node.lineno}.",
                            recommended_action="Replace with safe parsing (e.g. ast.literal_eval or explicit dispatch).",
                        )
                    )
                elif cname in {"pickle.loads", "pickle.load"}:
                    findings.append(
                        QualityFinding(
                            id="QUAL-000",
                            severity="HIGH",
                            category="security",
                            status="CONFIRMED",
                            file_path=rel_path,
                            line_start=node.lineno,
                            line_end=getattr(node, "end_lineno", node.lineno),
                            title=f"Unsafe deserialization via '{cname}()'",
                            evidence=f"Call to {cname}() at line {node.lineno}.",
                            recommended_action="Use JSON or another non-executable serialization format.",
                        )
                    )
                elif cname.startswith("subprocess.") and _is_shell_true(node):
                    findings.append(
                        QualityFinding(
                            id="QUAL-000",
                            severity="HIGH",
                            category="security",
                            status="CONFIRMED",
                            file_path=rel_path,
                            line_start=node.lineno,
                            line_end=getattr(node, "end_lineno", node.lineno),
                            title="Subprocess invoked with shell=True",
                            evidence=f"{cname}(..., shell=True) at line {node.lineno}.",
                            recommended_action="Pass an argument list with shell=False.",
                        )
                    )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                # Mutable default arguments
                for default in list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]:
                    if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                        findings.append(
                            QualityFinding(
                                id="QUAL-000",
                                severity="HIGH",
                                category="bug_risk",
                                status="CONFIRMED",
                                file_path=rel_path,
                                line_start=node.lineno,
                                line_end=node.lineno,
                                title=f"Mutable default argument in '{node.name}()'",
                                evidence=f"Mutable literal default in '{node.name}' at line {node.lineno}.",
                                recommended_action="Use None as default and initialize inside the function body.",
                            )
                        )
                        break

                # High complexity or oversized function
                fn_lines = (getattr(node, "end_lineno", node.lineno) - node.lineno) + 1
                complexity = _estimate_cyclomatic_complexity(node)
                if complexity >= HIGH_COMPLEXITY_THRESHOLD or fn_lines > MAX_FUNCTION_LINES:
                    findings.append(
                        QualityFinding(
                            id="QUAL-000",
                            severity="MEDIUM",
                            category="complexity",
                            status="CONFIRMED",
                            file_path=rel_path,
                            line_start=node.lineno,
                            line_end=getattr(node, "end_lineno", node.lineno),
                            title=f"High-complexity or long function '{node.name}' (complexity={complexity}, lines={fn_lines})",
                            evidence=f"Function '{node.name}' at lines {node.lineno}-{getattr(node, 'end_lineno', node.lineno)}.",
                            recommended_action="Extract helper functions and use early returns to flatten nesting.",
                        )
                    )

        if not is_init:
            for stmt in tree.body:
                if isinstance(stmt, ast.Import):
                    for alias in stmt.names:
                        bound = alias.asname or alias.name.split(".")[0]
                        imported_bindings.append((bound, stmt.lineno))
                elif isinstance(stmt, ast.ImportFrom) and stmt.module != "__future__":
                    for alias in stmt.names:
                        if alias.name != "*":
                            bound = alias.asname or alias.name
                            imported_bindings.append((bound, stmt.lineno))

            for bound, lineno in imported_bindings:
                if bound not in used_names:
                    findings.append(
                        QualityFinding(
                            id="QUAL-000",
                            severity="LOW",
                            category="dead_code",
                            status="CONFIRMED",
                            file_path=rel_path,
                            line_start=lineno,
                            line_end=lineno,
                            title=f"Unused import '{bound}'",
                            evidence=f"Imported symbol '{bound}' at line {lineno} is not referenced.",
                            recommended_action="Remove unused import to keep module dependencies clean.",
                        )
                    )

    def _run_optional_tests(
        self, root: Path, scan_report: ProjectScanReport
    ) -> TestExecutionSummary:
        if not scan_report.structure.test_files:
            return TestExecutionSummary(
                status="SKIPPED",
                summary="No test files detected in target repository.",
            )
        cmd = [sys.executable, "-m", "pytest", "-q"]
        try:
            proc = subprocess.run(
                cmd,
                cwd=root,
                capture_output=True,
                text=True,
                timeout=120.0,
                check=False,
            )
            lines = (proc.stdout or proc.stderr or "").strip().splitlines()
            tail = lines[-1] if lines else f"exit code {proc.returncode}"
            return TestExecutionSummary(
                status="PASSED" if proc.returncode == 0 else "FAILED",
                command=" ".join(cmd),
                exit_code=proc.returncode,
                summary=redact_secrets_in_text(tail)[:200],
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return TestExecutionSummary(
                status="ERROR",
                command=" ".join(cmd),
                summary=f"Test execution error: {exc}",
            )


def format_quality_report(report: CodeQualityReport) -> str:
    """Format a `CodeQualityReport` for terminal display."""
    c = report.summary_counts
    lines: List[str] = [
        "============================================================",
        f"WORKEE CODE QUALITY REPORT: {report.repo_name}",
        "============================================================",
        f"Target:       {report.target} ({report.source_type})",
        f"Report-Only:  {report.report_only_guaranteed} (no source files modified)",
        f"LLM Review:   {report.llm_review_status}",
        f"Test Run:     {report.test_execution.status} ({report.test_execution.summary})",
        f"Summary:      CRITICAL={c.get('CRITICAL', 0)} | HIGH={c.get('HIGH', 0)} | "
        f"MEDIUM={c.get('MEDIUM', 0)} | LOW={c.get('LOW', 0)} | "
        f"UNUSUAL_FILES={c.get('UNUSUAL_FILES', 0)} | VERIFIED_FIXES={c.get('VERIFIED_FIXES', 0)}",
    ]

    if report.findings:
        lines.append("")
        lines.append("FINDINGS:")
        for f in report.findings[:30]:
            lines.append(
                f"  [{f.severity}] ({f.status}) {f.id} {f.file_path}:{f.line_start} - {f.title}"
            )
            lines.append(f"      Fix: {f.recommended_action}")

    if report.recommended_patches:
        lines.append("")
        lines.append("RECOMMENDED VERIFIED PATCHES (REPORT-ONLY; NOT APPLIED):")
        for p in report.recommended_patches[:5]:
            lines.append(f"  * [{p.verification_status}] {p.finding_id} ({p.file_path}) - {p.title}")
            lines.append(f"      {p.verification_notes}")
            for diff_line in p.unified_diff.splitlines()[:10]:
                lines.append(f"      {diff_line}")

    if report.unusual_files:
        lines.append("")
        lines.append("UNUSUAL / SENSITIVE FILES:")
        for u in report.unusual_files[:20]:
            lines.append(f"  - [{u.category}] {u.path}: {u.reason}")

    if report.unsupported_notes or report.warnings:
        lines.append("")
        lines.append("NOTES & WARNINGS:")
        for note in report.unsupported_notes:
            lines.append(f"  [UNSUPPORTED] {note}")
        for w in report.warnings:
            lines.append(f"  [WARN] {w}")

    lines.append("============================================================")
    return "\n".join(lines)


def format_quality_markdown(report: CodeQualityReport) -> str:
    """Render a `CodeQualityReport` as a clean Markdown report."""
    c = report.summary_counts
    lines: List[str] = [
        f"# Workee Code Quality Report: {report.repo_name}",
        "",
        f"- **Target:** `{report.target}` (`{report.source_type}`)",
        f"- **Report-Only Guaranteed:** `{report.report_only_guaranteed}` (no source files modified)",
        f"- **LLM Review:** {report.llm_review_status}",
        f"- **Test Execution:** `{report.test_execution.status}` — {report.test_execution.summary}",
        f"- **Summary:** CRITICAL={c.get('CRITICAL', 0)}, HIGH={c.get('HIGH', 0)}, "
        f"MEDIUM={c.get('MEDIUM', 0)}, LOW={c.get('LOW', 0)}, "
        f"UNUSUAL_FILES={c.get('UNUSUAL_FILES', 0)}, VERIFIED_FIXES={c.get('VERIFIED_FIXES', 0)}",
        "",
    ]

    if report.findings:
        lines.append("## Findings")
        lines.append("")
        for f in report.findings:
            lines.append(
                f"- **[{f.severity}] ({f.status}) {f.id}** `{f.file_path}:{f.line_start}` — {f.title}\n"
                f"  - *Evidence:* {f.evidence}\n"
                f"  - *Recommended Fix:* {f.recommended_action}"
            )
        lines.append("")

    if report.recommended_patches:
        lines.append("## Recommended Verified Patches (Not Applied)")
        lines.append("")
        for p in report.recommended_patches:
            lines.append(f"### {p.finding_id} — `{p.file_path}` (`{p.verification_status}`)")
            lines.append(f"{p.verification_notes}")
            lines.append("")
            lines.append("```diff")
            lines.append(p.unified_diff.rstrip())
            lines.append("```")
            lines.append("")

    if report.unusual_files:
        lines.append("## Unusual & Sensitive Files")
        lines.append("")
        for u in report.unusual_files:
            lines.append(f"- **[{u.category}]** `{u.path}`: {u.reason}")
        lines.append("")

    if report.unsupported_notes or report.warnings:
        lines.append("## Notes & Uncertainties")
        lines.append("")
        for note in report.unsupported_notes:
            lines.append(f"- [UNSUPPORTED] {note}")
        for w in report.warnings:
            lines.append(f"- [WARN] {w}")

    return "\n".join(lines)
