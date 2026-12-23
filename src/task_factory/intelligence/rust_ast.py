"""Structural Rust inventory: use paths, named types, aliases, unions, and fn declarations."""
from __future__ import annotations

import re

from .structural_ast import StructuralParser


class RustASTParser(StructuralParser):
    language = "Rust"

    def extract(self, code: str) -> tuple[list[str], list[str], list[str], list[str]]:
        imports = [
            re.sub(r"\s*([,:{}])\s*", r"\1", " ".join(match.split()))
            for match in re.findall(r"\buse\s+([\w:\s{},*]+);", code)
        ]
        types = re.findall(r"\b(?:struct|enum|trait|type|union)\s+((?:r#)?[A-Za-z_]\w*)", code)
        functions: list[str] = []
        signatures: list[str] = []
        for match in re.finditer(r"\bfn\s+((?:r#)?[A-Za-z_]\w*)\s*(?=<|\()", code):
            name = match[1]
            idx = match.end()
            angle_depth = 0
            while idx < len(code):
                ch = code[idx]
                if angle_depth == 0 and ch == "(":
                    break
                if ch == "<":
                    angle_depth += 1
                elif ch == ">":
                    angle_depth = max(0, angle_depth - 1)
                elif ch in "{;}" and angle_depth == 0:
                    break
                idx += 1
            if idx >= len(code) or code[idx] != "(":
                continue
            depth = 1
            idx += 1
            while idx < len(code) and depth:
                depth += int(code[idx] == "(") - int(code[idx] == ")")
                idx += 1
            functions.append(name)
            signatures.append(" ".join(code[match.start():idx].split()))
        return imports, types, functions, signatures
