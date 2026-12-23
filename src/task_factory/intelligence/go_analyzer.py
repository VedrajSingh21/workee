"""Conservative, report-only Go quality checks (no Go toolchain required)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .models import ProjectScanReport
from .structural_ast import mask_noncode

MAX_GO_QUALITY_BYTES = 262_144
MAX_GO_MODULE_LINES = 500

_EXEC_RE = re.compile(r'\bexec\s*\.\s*(?P<name>Command(?:Context)?)\s*\(')
_SHELL_RE = re.compile(
    r'\s*(?P<quote>["`])(?:[^"`]*[/\\])?(?P<shell>sh|bash|dash|zsh|ksh|cmd(?:\.exe)?|powershell(?:\.exe)?|pwsh(?:\.exe)?)(?P=quote)\s*,',
    re.IGNORECASE,
)
_STATIC_ARG_RE = re.compile(r'\s*(?P<quote>["`])(?P<value>[^"`\n]*)(?P=quote)\s*(?P<separator>,|\))')
_POWERSHELL_SWITCHES = {"-noprofile", "-nologo", "-noninteractive", "-noexit"}
_POWERSHELL_VALUE_SWITCHES = {"-executionpolicy", "-inputformat", "-outputformat", "-windowstyle", "-workingdirectory"}
_POSIX_SWITCHES = {"--noprofile", "--norc", "--login", "-l", "-i", "-e", "-u", "-x"}

# Only known standard-library functions with documented error return positions.
_VALUE_ERROR = (
    r'(?:os\.(?:Open|OpenFile|Create|ReadFile|ReadDir|Stat|Lstat)|'
    r'io\.ReadAll|strconv\.(?:Atoi|ParseInt|ParseFloat|ParseBool)|json\.Marshal)'
)
_ERROR = r'(?:os\.(?:Remove|RemoveAll|Mkdir|MkdirAll|WriteFile|Rename|Chmod)|json\.Unmarshal)'
_DISCARD_VALUE_ERROR = re.compile(
    rf'(?m)(?:^|[;{{}}])[ \t]*[A-Za-z_]\w*[ \t]*,[ \t]*_[ \t]*:?=[ \t]*{_VALUE_ERROR}\s*\('
)
_DISCARD_ERROR = re.compile(
    rf'(?m)(?:^|[;{{}}])[ \t]*_[ \t]*=[ \t]*{_ERROR}\s*\('
)
_BARE_ERROR = re.compile(
    rf'(?m)(?:^|[;{{}}])[ \t]*(?:(?:go|defer)[ \t]+)?(?P<call>{_VALUE_ERROR}|{_ERROR})\s*\('
)


def _argument_boundary(code: str, start: int) -> int | None:
    """Find the next depth-zero argument comma or call-closing parenthesis."""
    stack: list[str] = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for i in range(start, len(code)):
        ch = code[i]
        if ch in "([{":
            stack.append(ch)
        elif ch in pairs:
            if not stack:
                return i if ch == ")" else None
            if stack.pop() != pairs[ch]:
                return None
        elif ch == "," and not stack:
            return i
    return None


def _is_shell_invocation(arguments: str, start: int) -> bool:
    shell_match = _SHELL_RE.match(arguments, start)
    if not shell_match:
        return False
    shell = shell_match["shell"].lower().removesuffix(".exe")
    # Allow a bounded number of common interpreter switches preceding the
    # command flag, not arbitrary later literals in the argument list.
    offset = shell_match.end()
    for _ in range(8):
        arg = _STATIC_ARG_RE.match(arguments, offset)
        if not arg:
            return False
        flag = arg["value"].lower()
        if shell in {"powershell", "pwsh"}:
            if flag in {"-command", "-c", "-encodedcommand", "-enc", "-ec", "-commandwithargs", "-cwa"}:
                return True
            # Some startup switches take a static value before the command.
            if flag in _POWERSHELL_VALUE_SWITCHES and arg["separator"] == ",":
                value = _STATIC_ARG_RE.match(arguments, arg.end())
                if not value or value["separator"] != ",":
                    return False
                offset = value.end()
                continue
            switches = _POWERSHELL_SWITCHES
        elif shell == "cmd":
            if flag in {"/c", "/k"}:
                return True
            switches = {"/d", "/q", "/s"}
        else:
            if re.fullmatch(r'-[a-z]*c[a-z]*', flag):
                return True
            switches = _POSIX_SWITCHES
        if flag not in switches or arg["separator"] != ",":
            return False
        offset = arg.end()
    return False


def _call_end(code: str, start: int) -> int | None:
    """Find a call's closing parenthesis, including nested arguments."""
    depth = 1
    for i in range(start, len(code)):
        if code[i] == "(":
            depth += 1
        elif code[i] == ")":
            depth -= 1
            if depth == 0:
                return i
    return None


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
            start = match.end()
            if match["name"] == "CommandContext":
                boundary = _argument_boundary(code, start)
                if boundary is None or code[boundary] != ",":
                    continue
                start = boundary + 1
            if _is_shell_invocation(comment_free, start):
                line = code.count("\n", 0, match.start()) + 1
                method = match["name"]
                add("HIGH", "security", f"Go shell command invocation via exec.{method}",
                    f"An explicit shell interpreter and command flag are passed to exec.{method}; review command construction.",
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
        for match in _BARE_ERROR.finditer(code):
            close = _call_end(code, match.end())
            if close is None:
                continue
            # Require the call to be a whole expression statement; never match
            # a value used in an assignment, return, nested call, or selector.
            tail = code[close + 1:].lstrip(" \t\r")
            if tail and tail[0] not in "\n;}":
                continue
            line = code.count("\n", 0, match.start("call")) + 1
            add("MEDIUM", "error_handling", "Go error return explicitly discarded",
                "A known standard-library call is used as a statement without capturing its error return.",
                "Capture and handle the error explicitly, or document why ignoring it is safe.", line, line)
    return findings
