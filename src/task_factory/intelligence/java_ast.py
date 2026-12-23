"""Structural Java inventory for imports, named types and declared methods."""
from __future__ import annotations

import re

from .structural_ast import StructuralParser

_IDENT = r"[A-Za-z_$][\w$]*"
_TYPE_RE = re.compile(rf"\b(?:class|interface|enum|record)\s+({_IDENT})\b")
_IMPORT_RE = re.compile(rf"\bimport\s+(static\s+)?({_IDENT}(?:\s*\.\s*(?:{_IDENT}|\*))*)\s*;")
_TOKEN_RE = re.compile(rf"{_IDENT}|[^\s]")
_CONTROL = {"if", "for", "while", "switch", "catch", "synchronized", "new", "return", "throw", "assert"}


class JavaASTParser(StructuralParser):
    language = "Java"

    def extract(self, code: str) -> tuple[list[str], list[str], list[str], list[str]]:
        imports = [
            ("static " if static else "") + re.sub(r"\s+", "", path)
            for static, path in _IMPORT_RE.findall(code)
        ]
        types = _TYPE_RE.findall(code)
        matches = list(_TOKEN_RE.finditer(code))
        tokens = [m.group() for m in matches]
        methods: list[str] = []
        signatures: list[str] = []
        scopes: list[str | None] = []
        pending_type: str | None = None
        paren_depth = 0
        member_start = 0
        for idx, token in enumerate(tokens):
            if token == "(":
                paren_depth += 1
                if paren_depth != 1 or not scopes or scopes[-1] != "type" or idx < 2:
                    continue
                name = tokens[idx - 1]
                prefix = tokens[member_start:idx - 1]
                if not re.fullmatch(_IDENT, name) or name in _CONTROL or (not prefix and name not in types):
                    continue
                if prefix and prefix[-1] in {".", "=", "@", "new", "return"}:
                    continue
                # A top-level assignment means a field initializer, but a named
                # annotation argument (e.g. @Route(path="/")) is not one.
                annotation_depth = 0
                assignment = False
                for preceding in prefix:
                    if preceding == "(":
                        annotation_depth += 1
                    elif preceding == ")":
                        annotation_depth -= 1
                    elif preceding == "=" and annotation_depth == 0:
                        assignment = True
                if assignment:
                    continue
                # Ignore annotation argument lists; method declarations end with a body,
                # a semicolon, or a throws clause after their parameter list.
                close = idx + 1
                depth = 1
                while close < len(tokens) and depth:
                    depth += int(tokens[close] == "(") - int(tokens[close] == ")")
                    close += 1
                if close < len(tokens) and tokens[close] in {"{", ";", "throws", "default", "["}:
                    methods.append(name)
                    signatures.append(" ".join(code[matches[idx - 1].start():matches[close - 1].end()].split()))
            elif token == ")":
                paren_depth -= 1
            elif paren_depth == 0:
                if token in {"class", "interface", "enum", "record"} and idx + 1 < len(tokens) and re.fullmatch(_IDENT, tokens[idx + 1]):
                    pending_type = "enum_constants" if token == "enum" else "type"
                elif token == "{":
                    scopes.append(pending_type)
                    pending_type = None
                    member_start = idx + 1
                elif token == "}":
                    scopes.pop()
                    pending_type = None
                    member_start = idx + 1
                elif token == ";":
                    # The first top-level semicolon of an enum ends its constant
                    # list; only subsequent parentheses can declare members.
                    if scopes and scopes[-1] == "enum_constants":
                        scopes[-1] = "type"
                    pending_type = None
                    member_start = idx + 1
        return imports, types, methods, signatures
