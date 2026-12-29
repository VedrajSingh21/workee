"""
Extensible language analyzer interface for Workee local project scanning.

Currently implements Python AST analysis by reusing `PythonASTParser`.
Additional languages must implement `BaseLanguageAnalyzer` and be tested
before being marked as AST-supported.
"""

from __future__ import annotations

import ast
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Optional

from task_factory.analyzers.python_ast import PythonASTParser

from .go_ast import GoASTParser
from .js_ast import JSASTParser
from .java_ast import JavaASTParser
from .rust_ast import RustASTParser
from .structural_ast import StructuralParser
from .models import ModuleAnalysisSummary

DEFAULT_MAX_ANALYZED_MODULES = 300


class BaseLanguageAnalyzer(ABC):
    """Abstract base class for language-specific static AST analyzers."""

    language: str

    @abstractmethod
    def analyze_files(self, root: Path, rel_paths: List[str]) -> List[ModuleAnalysisSummary]:
        """Analyze a list of workspace-relative source files."""


def _detect_python_main_guard(file_path: Path, max_bytes: int) -> bool:
    """Safely check if a Python file contains an `if __name__ == '__main__':` guard."""
    try:
        if file_path.stat().st_size > max_bytes:
            return False
        source = file_path.read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(source)
    except (OSError, SyntaxError):
        return False

    for node in tree.body:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            left = node.test.left
            comparators = node.test.comparators
            if (
                isinstance(left, ast.Name)
                and left.id == "__name__"
                and len(comparators) == 1
                and isinstance(node.test.ops[0], ast.Eq)
                and isinstance(comparators[0], ast.Constant)
                and comparators[0].value == "__main__"
            ):
                return True
    return False


def _rel_path_to_module_name(rel_posix: str) -> str:
    """Convert a relative Python file path to a dotted module name."""
    parts = list(Path(rel_posix).parts)
    if parts and parts[0] == "src":
        parts = parts[1:]
    if not parts:
        return Path(rel_posix).stem
    if parts[-1] == "__init__.py":
        parts = parts[:-1]
    elif parts[-1].endswith(".py"):
        parts[-1] = parts[-1][:-3]
    return ".".join(p for p in parts if p) or Path(rel_posix).stem


class PythonLanguageAnalyzer(BaseLanguageAnalyzer):
    """Static AST analyzer for Python files reusing `PythonASTParser`."""

    language = "Python"

    def __init__(self, max_modules: int = DEFAULT_MAX_ANALYZED_MODULES) -> None:
        self.max_modules = max(1, max_modules)
        self._parser = PythonASTParser()

    def analyze_files(self, root: Path, rel_paths: List[str]) -> List[ModuleAnalysisSummary]:
        summaries: List[ModuleAnalysisSummary] = []
        for rel_posix in rel_paths[: self.max_modules]:
            fpath = root / rel_posix
            mod_name = _rel_path_to_module_name(rel_posix)
            inv = self._parser.parse_file(fpath, rel_posix, mod_name)

            imports = [
                imp.module if imp.module else ", ".join(imp.names)
                for imp in inv.imports
                if imp.module or imp.names
            ]
            classes = [cls.name for cls in inv.classes]
            functions = [fn.name for fn in inv.functions]
            has_main = (
                _detect_python_main_guard(fpath, self._parser.max_file_size)
                if inv.parsing_status == "SUCCESS"
                else False
            )

            summaries.append(
                ModuleAnalysisSummary(
                    rel_path=inv.file_path,
                    module_name=inv.module_name,
                    language=self.language,
                    line_count=inv.line_count,
                    parsing_status=inv.parsing_status,
                    imports=imports,
                    classes=classes,
                    functions=functions,
                    has_main_guard=has_main,
                    syntax_error=inv.syntax_error,
                )
            )
        return summaries


class GoLanguageAnalyzer(BaseLanguageAnalyzer):
    """Static structural AST analyzer for Go source files."""

    language = "Go"

    def __init__(self, max_modules: int = DEFAULT_MAX_ANALYZED_MODULES) -> None:
        self.max_modules = max(1, max_modules)
        self._parser = GoASTParser()

    def analyze_files(self, root: Path, rel_paths: List[str]) -> List[ModuleAnalysisSummary]:
        summaries: List[ModuleAnalysisSummary] = []
        for rel_posix in rel_paths[: self.max_modules]:
            fpath = root / rel_posix
            mod_name = str(Path(rel_posix).with_suffix("")).replace("/", ".").replace("\\", ".")
            inv = self._parser.parse_file(fpath, rel_posix, mod_name)
            summaries.append(
                ModuleAnalysisSummary(
                    rel_path=inv.file_path,
                    module_name=inv.module_name,
                    language=self.language,
                    line_count=inv.line_count,
                    parsing_status=inv.parsing_status,
                    imports=inv.imports,
                    classes=inv.types,
                    functions=inv.functions,
                    has_main_guard=False,
                    syntax_error=inv.syntax_error,
                )
            )
        return summaries


class JSTSLanguageAnalyzer(BaseLanguageAnalyzer):
    """Static structural AST analyzer for JavaScript and TypeScript files."""

    def __init__(
        self,
        language: str = "JavaScript",
        max_modules: int = DEFAULT_MAX_ANALYZED_MODULES,
    ) -> None:
        self.language = language
        self.max_modules = max(1, max_modules)
        self._parser = JSASTParser()

    def analyze_files(self, root: Path, rel_paths: List[str]) -> List[ModuleAnalysisSummary]:
        summaries: List[ModuleAnalysisSummary] = []
        for rel_posix in rel_paths[: self.max_modules]:
            fpath = root / rel_posix
            mod_name = str(Path(rel_posix).with_suffix("")).replace("/", ".").replace("\\", ".")
            inv = self._parser.parse_file(fpath, rel_posix, mod_name, self.language)
            summaries.append(
                ModuleAnalysisSummary(
                    rel_path=inv.file_path,
                    module_name=inv.module_name,
                    language=self.language,
                    line_count=inv.line_count,
                    parsing_status=inv.parsing_status,
                    imports=[imp.module for imp in inv.imports if imp.module],
                    classes=[c.name for c in inv.classes],
                    functions=[f.name for f in inv.functions],
                    has_main_guard=False,
                    syntax_error=inv.syntax_error,
                )
            )
        return summaries


class _StructuralLanguageAnalyzer(BaseLanguageAnalyzer):
    parser_type: type[StructuralParser]

    def __init__(self, max_modules: int = DEFAULT_MAX_ANALYZED_MODULES) -> None:
        self.max_modules = max(1, max_modules)
        self._parser = self.parser_type()

    def analyze_files(self, root: Path, rel_paths: List[str]) -> List[ModuleAnalysisSummary]:
        summaries: List[ModuleAnalysisSummary] = []
        for rel_posix in rel_paths[: self.max_modules]:
            mod_name = str(Path(rel_posix).with_suffix("")).replace("/", ".").replace("\\", ".")
            inv = self._parser.parse_file(root / rel_posix, rel_posix, mod_name)
            summaries.append(
                ModuleAnalysisSummary(
                    rel_path=inv.file_path, module_name=inv.module_name,
                    language=self.language, line_count=inv.line_count,
                    parsing_status=inv.parsing_status, imports=inv.imports,
                    classes=inv.types, functions=inv.functions,
                    has_main_guard=False, syntax_error=inv.syntax_error,
                    function_signatures=inv.function_signatures,
                )
            )
        return summaries


class RustLanguageAnalyzer(_StructuralLanguageAnalyzer):
    language = "Rust"
    parser_type = RustASTParser


class JavaLanguageAnalyzer(_StructuralLanguageAnalyzer):
    language = "Java"
    parser_type = JavaASTParser


_ANALYZER_REGISTRY: Dict[str, type[BaseLanguageAnalyzer]] = {
    "Python": PythonLanguageAnalyzer,
    "JavaScript": JSTSLanguageAnalyzer,
    "TypeScript": JSTSLanguageAnalyzer,
    "Go": GoLanguageAnalyzer,
    "Rust": RustLanguageAnalyzer,
    "Java": JavaLanguageAnalyzer,
}


def get_language_analyzer(language: str) -> Optional[BaseLanguageAnalyzer]:
    """Return an instantiated language analyzer if AST support is implemented."""
    cls = _ANALYZER_REGISTRY.get(language)
    if cls is None:
        return None
    if cls is JSTSLanguageAnalyzer:
        return JSTSLanguageAnalyzer(language=language)
    return cls()
