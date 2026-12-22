"""
Pure-Python structural AST/lexer parser for Go (`.go`) source files.

Extracts `package`, `import`s (single and grouped), `struct`/`interface` types,
functions, receiver methods, and unbalanced-brace syntax errors with zero
external dependencies.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

DEFAULT_MAX_GO_AST_BYTES = 512 * 1024

_GO_SINGLE_IMPORT_RE = re.compile(r"""^\s*import\s+(?:[A-Za-z_][\w]*\s+)?["']([^"']+)["']""")
_GO_FUNC_RE = re.compile(
    r"""^\s*func\s+(?:\(\s*[A-Za-z_][\w]*\s+\*?(?P<recv>[A-Za-z_][\w]*)\s*\)\s*)?(?P<name>[A-Za-z_][\w]*)\s*\("""
)
_GO_TYPE_RE = re.compile(r"""^\s*type\s+(?P<name>[A-Za-z_][\w]*)\s+(?:struct|interface)\b""")


def _strip_go_comments_and_strings(source: str) -> Tuple[str, Optional[str]]:
    """Strip Go comments/strings/raw-strings and verify balanced `{}`/`()` delimiters."""
    out: List[str] = []
    n = len(source)
    i = 0
    brace_depth = 0
    paren_depth = 0
    in_line = False
    in_block = False
    in_double = False
    in_raw = False

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if in_line:
            if ch == "\n":
                in_line = False
                out.append("\n")
            else:
                out.append(" ")
            i += 1
            continue
        if in_block:
            if ch == "*" and nxt == "/":
                in_block = False
                out.extend((" ", " "))
                i += 2
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n:
                out.extend((" ", "\n" if nxt == "\n" else " "))
                i += 2
                continue
            if ch == '"':
                in_double = False
            out.append("\n" if ch == "\n" else " ")
            i += 1
            continue
        if in_raw:
            if ch == "`":
                in_raw = False
            out.append("\n" if ch == "\n" else " ")
            i += 1
            continue
        if ch == "/" and nxt == "/":
            in_line = True
            out.extend((" ", " "))
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block = True
            out.extend((" ", " "))
            i += 2
            continue
        if ch == '"':
            in_double = True
            out.append(" ")
            i += 1
            continue
        if ch == "`":
            in_raw = True
            out.append(" ")
            i += 1
            continue
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth -= 1
            if brace_depth < 0:
                return "".join(out), "Unmatched closing brace '}'"
        elif ch == "(":
            paren_depth += 1
        elif ch == ")":
            paren_depth -= 1
            if paren_depth < 0:
                return "".join(out), "Unmatched closing parenthesis ')'"
        out.append(ch)
        i += 1

    if in_block:
        return "".join(out), "Unterminated block comment '/*'"
    if in_double or in_raw:
        return "".join(out), "Unterminated string literal"
    if brace_depth != 0:
        return "".join(out), f"Unbalanced braces (depth {brace_depth})"
    if paren_depth != 0:
        return "".join(out), f"Unbalanced parentheses (depth {paren_depth})"
    return "".join(out), None


@dataclass
class GoModuleInventory:
    """Extracted structural inventory for a Go file."""

    file_path: str
    module_name: str
    line_count: int
    parsing_status: str  # "SUCCESS" | "SYNTAX_ERROR" | "SKIPPED_TOO_LARGE" | "READ_ERROR"
    imports: List[str] = field(default_factory=list)
    types: List[str] = field(default_factory=list)
    functions: List[str] = field(default_factory=list)
    syntax_error: Optional[str] = None


class GoASTParser:
    """Structural AST analyzer for Go source files."""

    def __init__(self, max_file_size: int = DEFAULT_MAX_GO_AST_BYTES) -> None:
        self.max_file_size = max(1, max_file_size)

    def parse_file(self, file_path: Path, rel_path: str, module_name: str) -> GoModuleInventory:
        try:
            size = file_path.stat().st_size
        except OSError as exc:
            return GoModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                line_count=0,
                parsing_status="READ_ERROR",
                syntax_error=str(exc),
            )

        if size > self.max_file_size:
            return GoModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                line_count=0,
                parsing_status="SKIPPED_TOO_LARGE",
            )

        try:
            source = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return GoModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                line_count=0,
                parsing_status="READ_ERROR",
                syntax_error=str(exc),
            )

        return self.parse_source(source, rel_path, module_name)

    def parse_source(self, source: str, rel_path: str, module_name: str) -> GoModuleInventory:
        lines = source.splitlines()
        sanitized, err = _strip_go_comments_and_strings(source)
        if err is not None:
            return GoModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                line_count=len(lines),
                parsing_status="SYNTAX_ERROR",
                syntax_error=err,
            )

        imports: List[str] = []
        in_import_block = False
        for line in lines:
            stripped = line.strip()
            if stripped.startswith("//"):
                continue
            if re.match(r"""^import\s*\(""", stripped):
                in_import_block = True
                continue
            if in_import_block:
                if stripped.startswith(")"):
                    in_import_block = False
                    continue
                if m_imp := re.search(r"""["']([^"']+)["']""", stripped):
                    if m_imp.group(1) not in imports:
                        imports.append(m_imp.group(1))
                continue
            if m_single := _GO_SINGLE_IMPORT_RE.match(stripped):
                if m_single.group(1) not in imports:
                    imports.append(m_single.group(1))

        types: List[str] = []
        functions: List[str] = []
        for san_line in sanitized.splitlines():
            if m_type := _GO_TYPE_RE.match(san_line):
                t_name = m_type.group("name")
                if t_name not in types:
                    types.append(t_name)
            elif m_fn := _GO_FUNC_RE.match(san_line):
                recv = m_fn.group("recv")
                fn_name = m_fn.group("name")
                sym = f"{recv}.{fn_name}" if recv else fn_name
                if sym not in functions:
                    functions.append(sym)

        return GoModuleInventory(
            file_path=rel_path,
            module_name=module_name,
            line_count=len(lines),
            parsing_status="SUCCESS",
            imports=imports,
            types=types,
            functions=functions,
        )
