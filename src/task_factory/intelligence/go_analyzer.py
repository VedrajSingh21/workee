"""Conservative, report-only Go quality checks (no Go toolchain required)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .models import ProjectScanReport
from .structural_ast import mask_noncode

MAX_GO_QUALITY_BYTES = 262_144
MAX_GO_MODULE_LINES = 500

_EXEC_RE = re.compile(r'\bexec\s*\.\s*Command\s*\(')
_SHELL_RE = re.compile(
    r'\s*["`](?:[^"`]*[/\\])?(?:sh|bash|dash|zsh|ksh|cmd(?:\.exe)?|powershell(?:\.exe)?|pwsh(?:\.exe)?)["`]\s*,\s*["`](?:-[\w]*c|/c|-command)["`]',
    re.IGNORECASE,
)
# Only known standard-library functions with documented error return positions.
_DISCARD_VALUE_ERROR = re.compile(
    r'(?m)(?:^|[;{}])[ \t]*[A-Za-z_]\w*[ \t]*,[ \t]*_[ \t]*:?=[ \t]*'
    r'(?:os\.(?:Open|OpenFile|Create|ReadFile|ReadDir|Stat|Lstat)|'
    r'io\.ReadAll|strconv\.(?:Atoi|ParseInt|ParseFloat|ParseBool)|json\.Marshal)\s*\('
)
_DISCARD_ERROR = re.compile(
    r'(?m)(?:^|[;{}])[ \t]*_[ \t]*=[ \t]*'
    r'(?:os\.(?:Remove|RemoveAll|Mkdir|MkdirAll|WriteFile|Rename|Chmod)|json\.Unmarshal)\s*\('
)


def analyze_go_quality(root: Path, scan_report: ProjectScanReport, finding_cls: type) -> list[Any]:
    """Inspect Go modules discovered by the safe project scanner."""
    findings: list[Any] = []
    for mod in scan_report.modules:
        if mod.language != "Go":
            continue
        fpath = root / mod.rel_path

        def add(severity: str, category: str, title: str, evidence: str, action: str, start: int, end: int, rel_path: str = mod.rel_path) -> None:
            findings.append(finding_cls(
                id="QUAL-000", severity=severity, category=category, status="CONFIRMED",
                file_path=rel_path, line_start=start, line_end=end,
                title=title, evidence=evidence, recommended_action=action,
            ))

        try:
            size = fpath.stat().st_size
            if size > MAX_GO_QUALITY_BYTES:
                add("MEDIUM", "maintainability", "Oversized Go file",
                    f"Go source is {size} bytes; quality scan limit is {MAX_GO_QUALITY_BYTES} bytes.",
                    "Split the file into smaller packages or modules.", 1, max(1, mod.line_count))
                continue
            source = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        line_count = len(source.splitlines())
        if line_count > MAX_GO_MODULE_LINES:
            add("MEDIUM", "maintainability", f"Oversized Go module ({line_count} lines)",
                f"Go source exceeds {MAX_GO_MODULE_LINES} lines.",
                "Extract cohesive responsibilities into smaller files.", 1, line_count)

        code, error = mask_noncode(source, "Go")
        if error:
            continue
        # Preserve command argument literals while blanking comments, but find
        # call sites in fully masked code so quoted example code is ignored.
        comment_free, _ = mask_noncode(source, "Go", preserve_literals=True)
        for match in _EXEC_RE.finditer(code):
            if _SHELL_RE.match(comment_free, match.end()):
                line = code.count("\n", 0, match.start()) + 1
                add("HIGH", "security", "Go shell command invocation via exec.Command",
                    "An explicit shell interpreter and command flag are passed to exec.Command; review command construction.",
                    "Prefer direct executable invocation with separate arguments; never interpolate untrusted input.", line, line)
        for pattern in (_DISCARD_VALUE_ERROR, _DISCARD_ERROR):
            for match in pattern.finditer(code):
                # Delimiter-based matches can start on the preceding line; find the
                # actual discarded-error assignment for the location and evidence.
                offset = code.find("_", match.start(), match.end())
                line = code.count("\n", 0, offset) + 1
                add("MEDIUM", "error_handling", "Go error return explicitly discarded",
                    "A known standard-library error return is assigned to the blank identifier.",
                    "Capture and handle the error explicitly, or document why ignoring it is safe.", line, line)
    return findings
