"""
Pure-Python structural AST/lexer parser for JavaScript and TypeScript files.

Zero external runtime dependencies. Strips comments and string/template literals
during brace-scope analysis so declarations, imports, exports, classes,
functions, branch complexity, and unbalanced-brace syntax errors are extracted
deterministically without executing target code.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

DEFAULT_MAX_JS_AST_BYTES = 512 * 1024

_ES_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:type\s+)?(?:(?P<spec>[\s\S]*?)\s+from\s+)?['"](?P<mod>[^'"]+)['"]""",
    re.MULTILINE,
)
_CJS_REQUIRE_RE = re.compile(r"""\brequire\s*\(\s*['"](?P<mod>[^'"]+)['"]\s*\)""")
_FUNC_DECL_RE = re.compile(
    r"""^(?P<export>export\s+(?:default\s+)?)?(?P<async>async\s+)?function\s*\*?\s*(?P<name>[A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\((?P<params>[^)]*)\)"""
)
_ARROW_OR_EXPR_RE = re.compile(
    r"""^(?P<export>export\s+)?(?:const|let|var)\s+(?P<name>[A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?P<async>async\s+)?(?:\((?P<params>[^)]*)\)|(?P<single_param>[A-Za-z_$][\w$]*))\s*(?::[^=]+)?=>"""
)
_FUNC_EXPR_RE = re.compile(
    r"""^(?P<export>export\s+)?(?:const|let|var)\s+(?P<name>[A-Za-z_$][\w$]*)\s*=\s*(?P<async>async\s+)?function\s*\((?P<params>[^)]*)\)"""
)
_CLASS_DECL_RE = re.compile(
    r"""^(?P<export>export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+(?P<name>[A-Za-z_$][\w$]*)"""
)
_METHOD_DECL_RE = re.compile(
    r"""^(?:(?:public|private|protected|static|readonly|async|override|get|set)\s+)*(?P<name>[A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\([^)]*\)\s*(?::\s*[^{]+)?\{"""
)
_TS_TYPE_OR_IFACE_RE = re.compile(
    r"""^(?:export\s+)?(?:interface|type)\s+(?P<name>[A-Za-z_$][\w$]*)"""
)
_BRANCH_TOKEN_RE = re.compile(
    r"""\b(?:if|else\s+if|for|while|case|catch)\b|\?\s*[^:?]+\s*:|&&|\|\|"""
)

_NON_METHOD_KEYWORDS = frozenset({
    "if", "else", "for", "while", "switch", "catch", "finally", "return", "throw", "new",
})


@dataclass
class JSImportInfo:
    """Extracted ES module or CommonJS import."""

    module: str
    names: List[str] = field(default_factory=list)
    kind: str = "es_import"  # "es_import" | "commonjs_require"
    line_start: int = 1


@dataclass
class JSFunctionInfo:
    """Extracted JS/TS function or arrow-function symbol."""

    name: str
    parameters: List[str] = field(default_factory=list)
    line_start: int = 1
    line_end: int = 1
    is_exported: bool = False
    is_async: bool = False
    complexity_branches: int = 1


@dataclass
class JSClassInfo:
    """Extracted JS/TS class and its method names."""

    name: str
    methods: List[str] = field(default_factory=list)
    line_start: int = 1
    line_end: int = 1
    is_exported: bool = False


@dataclass
class JSModuleInventory:
    """Complete structural AST inventory for a JS/TS file."""

    file_path: str
    module_name: str
    language: str
    line_count: int
    parsing_status: str  # "SUCCESS" | "SYNTAX_ERROR" | "SKIPPED_TOO_LARGE" | "READ_ERROR"
    imports: List[JSImportInfo] = field(default_factory=list)
    exports: List[str] = field(default_factory=list)
    classes: List[JSClassInfo] = field(default_factory=list)
    functions: List[JSFunctionInfo] = field(default_factory=list)
    interfaces_and_types: List[str] = field(default_factory=list)
    syntax_error: Optional[str] = None


def _strip_comments_and_strings(source: str) -> Tuple[str, Optional[str]]:
    """
    Replace comments and string/template literals with spaces (preserving newlines)
    and verify balanced `{}` / `()` delimiters.
    """
    out: List[str] = []
    n = len(source)
    i = 0
    brace_depth = 0
    paren_depth = 0
    in_single = False
    in_double = False
    in_template = False
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
                out.append("\n")
            else:
                out.append(" ")
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                out.extend((" ", " "))
                i += 2
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
            continue

        if in_single:
            if ch == "\\" and i + 1 < n:
                out.extend((" ", "\n" if nxt == "\n" else " "))
                i += 2
                continue
            if ch == "'":
                in_single = False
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

        if in_template:
            if ch == "\\" and i + 1 < n:
                out.extend((" ", "\n" if nxt == "\n" else " "))
                i += 2
                continue
            if ch == "`":
                in_template = False
            out.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        if ch == "/" and nxt == "/":
            in_line_comment = True
            out.extend((" ", " "))
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            out.extend((" ", " "))
            i += 2
            continue
        if ch == "'":
            in_single = True
            out.append(" ")
            i += 1
            continue
        if ch == '"':
            in_double = True
            out.append(" ")
            i += 1
            continue
        if ch == "`":
            in_template = True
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

    if in_block_comment:
        return "".join(out), "Unterminated block comment '/*'"
    if in_single or in_double or in_template:
        return "".join(out), "Unterminated string or template literal"
    if brace_depth != 0:
        return "".join(out), f"Unbalanced braces (depth {brace_depth})"
    if paren_depth != 0:
        return "".join(out), f"Unbalanced parentheses (depth {paren_depth})"
    return "".join(out), None


def _parse_params(raw_params: str) -> List[str]:
    params: List[str] = []
    for part in raw_params.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        cleaned = cleaned.lstrip(".")  # rest ...args
        name_part = cleaned.split("=")[0].split(":")[0].strip()
        if name_part and re.match(r"^[A-Za-z_$][\w$]*$", name_part):
            params.append(name_part)
    return params


def _find_block_end_line(sanitized_lines: List[str], start_idx: int) -> int:
    """Find 1-indexed closing line for the `{ ... }` block starting at `start_idx`."""
    depth = 0
    seen_open = False
    for idx in range(start_idx, len(sanitized_lines)):
        line = sanitized_lines[idx]
        for ch in line:
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
                if seen_open and depth <= 0:
                    return idx + 1
    return start_idx + 1


class JSASTParser:
    """Structural AST/scope analyzer for JavaScript and TypeScript files."""

    def __init__(self, max_file_size: int = DEFAULT_MAX_JS_AST_BYTES) -> None:
        self.max_file_size = max(1, max_file_size)

    def parse_file(
        self,
        file_path: Path,
        rel_path: str,
        module_name: str,
        language: str,
    ) -> JSModuleInventory:
        try:
            size = file_path.stat().st_size
        except OSError as exc:
            return JSModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                language=language,
                line_count=0,
                parsing_status="READ_ERROR",
                syntax_error=str(exc),
            )

        if size > self.max_file_size:
            return JSModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                language=language,
                line_count=0,
                parsing_status="SKIPPED_TOO_LARGE",
            )

        try:
            source = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return JSModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                language=language,
                line_count=0,
                parsing_status="READ_ERROR",
                syntax_error=str(exc),
            )

        return self.parse_source(source, rel_path, module_name, language)

    def parse_source(
        self,
        source: str,
        rel_path: str,
        module_name: str,
        language: str,
    ) -> JSModuleInventory:
        raw_lines = source.splitlines()
        line_count = len(raw_lines)
        sanitized, err = _strip_comments_and_strings(source)
        if err is not None:
            return JSModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                language=language,
                line_count=line_count,
                parsing_status="SYNTAX_ERROR",
                syntax_error=err,
            )

        imports: List[JSImportInfo] = []
        seen_imports: set[tuple[str, str]] = set()
        for m in _ES_IMPORT_RE.finditer(source):
            mod = m.group("mod")
            spec = (m.group("spec") or "").strip()
            names = [n.strip() for n in re.split(r"[{},\s]+", spec) if n.strip() and n.strip() not in {"as", "*"}]
            line_no = source[: m.start()].count("\n") + 1
            if ("es_import", mod) not in seen_imports:
                seen_imports.add(("es_import", mod))
                imports.append(JSImportInfo(module=mod, names=names, kind="es_import", line_start=line_no))

        for m in _CJS_REQUIRE_RE.finditer(source):
            mod = m.group("mod")
            line_no = source[: m.start()].count("\n") + 1
            if ("commonjs_require", mod) not in seen_imports:
                seen_imports.add(("commonjs_require", mod))
                imports.append(JSImportInfo(module=mod, names=[], kind="commonjs_require", line_start=line_no))

        sanitized_lines = sanitized.splitlines()
        exports: List[str] = []
        classes: List[JSClassInfo] = []
        functions: List[JSFunctionInfo] = []
        interfaces_and_types: List[str] = []

        depth = 0
        for idx, san_line in enumerate(sanitized_lines):
            stripped = san_line.strip()
            if depth == 0 and stripped:
                # Top-level declarations
                if m_ts := _TS_TYPE_OR_IFACE_RE.match(stripped):
                    interfaces_and_types.append(m_ts.group("name"))
                elif m_cls := _CLASS_DECL_RE.match(stripped):
                    cls_name = m_cls.group("name")
                    is_exp = bool(m_cls.group("export"))
                    end_line = _find_block_end_line(sanitized_lines, idx)
                    methods: List[str] = []
                    for c_idx in range(idx + 1, min(end_line, len(sanitized_lines))):
                        c_str = sanitized_lines[c_idx].strip()
                        if m_meth := _METHOD_DECL_RE.match(c_str):
                            m_name = m_meth.group("name")
                            if m_name not in _NON_METHOD_KEYWORDS and m_name not in methods:
                                methods.append(m_name)
                    classes.append(
                        JSClassInfo(
                            name=cls_name,
                            methods=methods,
                            line_start=idx + 1,
                            line_end=end_line,
                            is_exported=is_exp,
                        )
                    )
                    if is_exp:
                        exports.append(cls_name)
                else:
                    fn_match = (
                        _FUNC_DECL_RE.match(stripped)
                        or _ARROW_OR_EXPR_RE.match(stripped)
                        or _FUNC_EXPR_RE.match(stripped)
                    )
                    if fn_match:
                        fn_name = fn_match.group("name")
                        is_exp = bool(fn_match.group("export"))
                        is_async = bool(fn_match.group("async"))
                        group_dict = fn_match.groupdict()
                        if group_dict.get("params") is not None:
                            params = _parse_params(group_dict["params"] or "")
                        elif group_dict.get("single_param"):
                            params = [group_dict["single_param"]]
                        else:
                            params = []

                        end_line = _find_block_end_line(sanitized_lines, idx) if "{" in san_line else idx + 1
                        body_text = "\n".join(sanitized_lines[idx:end_line])
                        branches = 1 + len(_BRANCH_TOKEN_RE.findall(body_text))
                        functions.append(
                            JSFunctionInfo(
                                name=fn_name,
                                parameters=params,
                                line_start=idx + 1,
                                line_end=end_line,
                                is_exported=is_exp,
                                is_async=is_async,
                                complexity_branches=branches,
                            )
                        )
                        if is_exp:
                            exports.append(fn_name)

            depth += san_line.count("{") - san_line.count("}")
            if depth < 0:
                depth = 0

        # Also detect CommonJS `module.exports = ...` or `exports.foo = ...`
        for exp_m in re.finditer(r"""\bexports\.([A-Za-z_$][\w$]*)\s*=""", sanitized):
            name = exp_m.group(1)
            if name not in exports:
                exports.append(name)
            for fn in functions:
                if fn.name == name:
                    fn.is_exported = True

        return JSModuleInventory(
            file_path=rel_path,
            module_name=module_name,
            language=language,
            line_count=line_count,
            parsing_status="SUCCESS",
            imports=imports,
            exports=exports,
            classes=classes,
            functions=functions,
            interfaces_and_types=interfaces_and_types,
        )
