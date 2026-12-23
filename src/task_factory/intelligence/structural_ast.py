"""Bounded, dependency-free structural extraction (not a compiler AST)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

MAX_STRUCTURAL_BYTES = 512 * 1024
_RUST_RAW = re.compile(r'(?:br|cr|r)(#*)"')
_RUST_LIFETIME = re.compile(r"'[A-Za-z_][\w]*(?![\w'])")


def mask_noncode(
    source: str, language: str, *, preserve_literals: bool = False
) -> tuple[str, Optional[str]]:
    """Blank comments and optionally literals, keeping original offsets and newlines.

    Rust block comments can nest; Rust lifetime labels are not char literals.
    Java text blocks and Rust raw strings are handled explicitly.
    """
    out = list(source)
    i = 0
    n = len(source)
    while i < n:
        end = i
        literal = False
        if source.startswith("//", i):
            newline = source.find("\n", i)
            end = n if newline < 0 else newline
        elif source.startswith("/*", i):
            depth = 1
            end = i + 2
            while end < n and depth:
                if language == "Rust" and source.startswith("/*", end):
                    depth += 1
                    end += 2
                elif source.startswith("*/", end):
                    depth -= 1
                    end += 2
                else:
                    end += 1
            if depth:
                return "".join(out), "Unterminated block comment"
        else:
            raw = _RUST_RAW.match(source, i) if language == "Rust" and source[i] in "bcr" and (i == 0 or not (source[i-1].isalnum() or source[i-1] == "_")) else None
            if raw:
                literal = True
                closing = '"' + raw[1]
                last = source.find(closing, raw.end())
                if last < 0:
                    return "".join(out), "Unterminated raw string"
                end = last + len(closing)
            elif language == "Java" and source.startswith('"""', i):
                literal = True
                last = source.find('"""', i + 3)
                while last >= 0:
                    previous = last - 1
                    while previous >= i + 3 and source[previous] == "\\":
                        previous -= 1
                    # A delimiter is escaped only by an odd backslash run.
                    if (last - 1 - previous) % 2 == 0:
                        break
                    # A fourth quote can complete an unescaped triple after
                    # the first quote was escaped.
                    last = source.find('"""', last + 1)
                if last < 0:
                    return "".join(out), "Unterminated text block"
                end = last + 3
            elif source[i] in "\"'" or (language == "Go" and source[i] == "`"):
                literal = True
                quote = source[i]
                if language == "Rust" and quote == "'" and _RUST_LIFETIME.match(source, i):
                    i += 1
                    continue
                end = i + 1
                while end < n:
                    if quote != "`" and source[end] == "\\":
                        end += 2
                    elif source[end] == quote:
                        end += 1
                        break
                    else:
                        end += 1
                else:
                    return "".join(out), "Unterminated literal"
                if end > n:
                    return "".join(out), "Unterminated literal"
        if end > i:
            if not (literal and preserve_literals):
                for j in range(i, end):
                    if out[j] != "\n":
                        out[j] = " "
            i = end
        else:
            i += 1
    return "".join(out), None


def delimiter_error(code: str) -> Optional[str]:
    stack: list[str] = []
    matching = {")": "(", "]": "[", "}": "{"}
    for ch in code:
        if ch in "([{":
            stack.append(ch)
        elif ch in matching:
            if not stack or stack.pop() != matching[ch]:
                return f"Unmatched closing delimiter {ch!r}"
    return f"Unclosed delimiter {stack[-1]!r}" if stack else None


@dataclass
class StructuralInventory:
    file_path: str
    module_name: str
    line_count: int
    parsing_status: str
    imports: list[str] = field(default_factory=list)
    types: list[str] = field(default_factory=list)
    functions: list[str] = field(default_factory=list)
    syntax_error: Optional[str] = None
    function_signatures: list[str] = field(default_factory=list)


class StructuralParser:
    language: str

    def __init__(self, max_file_size: int = MAX_STRUCTURAL_BYTES) -> None:
        self.max_file_size = max(1, max_file_size)

    def parse_file(self, file_path: Path, rel_path: str, module_name: str) -> StructuralInventory:
        try:
            if file_path.stat().st_size > self.max_file_size:
                return StructuralInventory(rel_path, module_name, 0, "SKIPPED_TOO_LARGE")
            source = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return StructuralInventory(rel_path, module_name, 0, "READ_ERROR", syntax_error=str(exc))
        return self.parse_source(source, rel_path, module_name)

    def parse_source(self, source: str, rel_path: str, module_name: str) -> StructuralInventory:
        lines = len(source.splitlines())
        code, error = mask_noncode(source, self.language)
        error = error or delimiter_error(code)
        if error:
            return StructuralInventory(rel_path, module_name, lines, "SYNTAX_ERROR", syntax_error=error)
        imports, types, funcs, signatures = self.extract(code)
        return StructuralInventory(
            rel_path, module_name, lines, "SUCCESS",
            list(dict.fromkeys(imports)), list(dict.fromkeys(types)), list(dict.fromkeys(funcs)),
            function_signatures=list(dict.fromkeys(signatures)),
        )

    def extract(self, code: str) -> tuple[list[str], list[str], list[str], list[str]]:
        raise NotImplementedError
