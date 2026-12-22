"""
Deterministic static pattern checks for JavaScript and TypeScript files.

Note: This provides pattern-based static quality checks (security, error
handling, debug leftovers, oversized modules, missing test scripts) without
claiming full JS/TS AST symbol-graph parsing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, List, Set

_JS_TS_EXTENSIONS: Set[str] = {".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx"}
_EVAL_RE = re.compile(r"\b(?:eval|Function)\s*\(")
_DANGEROUS_HTML_RE = re.compile(r"(?:dangerouslySetInnerHTML|\.innerHTML\s*=)")
_CHILD_PROC_EXEC_RE = re.compile(r"\b(?:exec|execSync)\s*\(")
_EMPTY_CATCH_RE = re.compile(r"\bcatch\s*(?:\([^)]*\))?\s*\{\s*\}")
_DEBUGGER_RE = re.compile(r"^\s*debugger\s*;?\s*$")
_CONSOLE_LOG_RE = re.compile(r"\bconsole\.log\s*\(")

MAX_JS_MODULE_LINES = 500
MAX_JS_FILES_TO_SCAN = 300


def analyze_js_ts_quality(
    root: Path,
    scan_report: Any,
    finding_cls: type,
) -> List[Any]:
    """Run deterministic static quality checks across JS/TS files and package.json."""
    findings: List[Any] = []

    js_files: List[str] = []
    for lang_stat in scan_report.technologies.languages:
        if lang_stat.language in {"JavaScript", "TypeScript"}:
            # Collect from directory walk of non-ignored files? Wait: scan_report.modules is Python only,
            # so collect JS/TS files safely via root.rglob or pass fs_result?
            pass

    # Safely discover JS/TS files from root respecting ignored dirs
    from .filesystem import FilesystemScanner

    fs_res = FilesystemScanner(
        max_files=scan_report.limits_applied.get("max_files", 5000),
        max_depth=scan_report.limits_applied.get("max_depth", 12),
    ).scan(root)

    for lang in ("JavaScript", "TypeScript"):
        js_files.extend(fs_res.source_files_by_language.get(lang, []))

    if not js_files:
        return findings

    # Check package.json for missing test script
    if "package.json" in scan_report.technologies.dependency_manifests:
        pkg_path = root / "package.json"
        try:
            pkg_data = json.loads(pkg_path.read_text(encoding="utf-8", errors="replace"))
            scripts = pkg_data.get("scripts", {}) if isinstance(pkg_data, dict) else {}
            if not isinstance(scripts, dict) or "test" not in scripts:
                findings.append(
                    finding_cls(
                        id="QUAL-000",
                        severity="HIGH",
                        category="testing_gap",
                        status="CONFIRMED",
                        file_path="package.json",
                        line_start=1,
                        line_end=1,
                        title="No 'test' script defined in package.json",
                        evidence=f"Found {len(js_files)} JS/TS file(s) with no 'scripts.test' entry.",
                        recommended_action="Add a 'test' script (e.g. vitest or jest) to package.json.",
                    )
                )
        except (OSError, json.JSONDecodeError):
            pass

    for rel_posix in sorted(js_files)[:MAX_JS_FILES_TO_SCAN]:
        fpath = root / rel_posix
        try:
            if fpath.stat().st_size > 262_144:
                continue
            raw = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        lines = raw.splitlines()
        # Structural AST checks: syntax errors and high branch complexity
        from .js_ast import JSASTParser

        lang_label = "TypeScript" if fpath.suffix.lower() in {".ts", ".tsx"} else "JavaScript"
        ast_inv = JSASTParser().parse_source(raw, rel_posix, fpath.stem, lang_label)
        if ast_inv.parsing_status == "SYNTAX_ERROR" and ast_inv.syntax_error:
            findings.append(
                finding_cls(
                    id="QUAL-000",
                    severity="HIGH",
                    category="syntax",
                    status="CONFIRMED",
                    file_path=rel_posix,
                    line_start=1,
                    line_end=max(1, len(lines)),
                    title=f"JS/TS structural syntax error: {ast_inv.syntax_error}",
                    evidence=ast_inv.syntax_error,
                    recommended_action="Fix the unbalanced delimiter or unterminated literal before shipping.",
                )
            )
        else:
            for fn in ast_inv.functions:
                if fn.complexity_branches >= 10:
                    findings.append(
                        finding_cls(
                            id="QUAL-000",
                            severity="MEDIUM",
                            category="complexity",
                            status="CONFIRMED",
                            file_path=rel_posix,
                            line_start=fn.line_start,
                            line_end=fn.line_end,
                            title=f"High-complexity JS/TS function '{fn.name}' ({fn.complexity_branches} branches)",
                            evidence=f"Function '{fn.name}' has {fn.complexity_branches} decision branches.",
                            recommended_action="Extract helper functions or use early returns to reduce nesting.",
                        )
                    )

        if len(lines) > MAX_JS_MODULE_LINES:
            findings.append(
                finding_cls(
                    id="QUAL-000",
                    severity="MEDIUM",
                    category="maintainability",
                    status="CONFIRMED",
                    file_path=rel_posix,
                    line_start=1,
                    line_end=len(lines),
                    title=f"Oversized JS/TS module ({len(lines)} lines)",
                    evidence=f"File exceeds {MAX_JS_MODULE_LINES} lines.",
                    recommended_action="Split large components or modules into smaller units.",
                )
            )

        has_child_process = "child_process" in raw
        for idx, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("//") or stripped.startswith("*"):
                continue

            if _EVAL_RE.search(line):
                findings.append(
                    finding_cls(
                        id="QUAL-000",
                        severity="CRITICAL",
                        category="security",
                        status="CONFIRMED",
                        file_path=rel_posix,
                        line_start=idx,
                        line_end=idx,
                        title="Dynamic code execution in JS/TS (eval / Function)",
                        evidence=f"Pattern matched at line {idx}.",
                        recommended_action="Replace eval/new Function with safe parsing or explicit logic.",
                    )
                )
            if _DANGEROUS_HTML_RE.search(line):
                findings.append(
                    finding_cls(
                        id="QUAL-000",
                        severity="HIGH",
                        category="security",
                        status="CONFIRMED",
                        file_path=rel_posix,
                        line_start=idx,
                        line_end=idx,
                        title="Potential XSS sink (innerHTML / dangerouslySetInnerHTML)",
                        evidence=f"DOM HTML injection sink at line {idx}.",
                        recommended_action="Sanitize HTML with DOMPurify or render safe text nodes.",
                    )
                )
            if has_child_process and _CHILD_PROC_EXEC_RE.search(line):
                findings.append(
                    finding_cls(
                        id="QUAL-000",
                        severity="HIGH",
                        category="security",
                        status="CONFIRMED",
                        file_path=rel_posix,
                        line_start=idx,
                        line_end=idx,
                        title="Shell command execution via child_process exec/execSync",
                        evidence=f"child_process exec/execSync call at line {idx}.",
                        recommended_action="Use execFile/spawn with an argument array instead of shell interpolation.",
                    )
                )
            if _EMPTY_CATCH_RE.search(line):
                findings.append(
                    finding_cls(
                        id="QUAL-000",
                        severity="MEDIUM",
                        category="error_handling",
                        status="CONFIRMED",
                        file_path=rel_posix,
                        line_start=idx,
                        line_end=idx,
                        title="Swallowed exception (empty catch block)",
                        evidence=f"Empty catch block at line {idx}.",
                        recommended_action="Log or handle the caught error explicitly.",
                    )
                )
            if _DEBUGGER_RE.match(line):
                findings.append(
                    finding_cls(
                        id="QUAL-000",
                        severity="MEDIUM",
                        category="debug_leftover",
                        status="CONFIRMED",
                        file_path=rel_posix,
                        line_start=idx,
                        line_end=idx,
                        title="Leftover 'debugger' statement",
                        evidence=f"debugger statement at line {idx}.",
                        recommended_action="Remove debugger statement before shipping.",
                    )
                )
            if _CONSOLE_LOG_RE.search(line):
                # Cap noisy console.log reports to 3 per file
                if sum(1 for f in findings if f.file_path == rel_posix and f.category == "debug_leftover") < 3:
                    findings.append(
                        finding_cls(
                            id="QUAL-000",
                            severity="LOW",
                            category="debug_leftover",
                            status="CONFIRMED",
                            file_path=rel_posix,
                            line_start=idx,
                            line_end=idx,
                            title="Debug 'console.log()' statement",
                            evidence=f"console.log() call at line {idx}.",
                            recommended_action="Remove debug logging or route through a structured logger.",
                        )
                    )

    return findings
