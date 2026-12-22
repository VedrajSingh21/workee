"""
Static AST parsing and symbol extraction for Python source files.
"""

from __future__ import annotations

import ast
from pathlib import Path

from task_factory.analyzers.models import (
    ClassSymbol,
    FunctionSymbol,
    ImportInfo,
    ModuleInventory,
    ParameterInfo,
    SignatureInfo,
    SourceLocation,
)

DEFAULT_MAX_FILE_SIZE = 2 * 1024 * 1024  # 2 MB limit


def _safe_unparse(node: ast.AST | None) -> str | None:
    """Safely converts an AST expression to source text representation."""
    if node is None:
        return None
    try:
        return ast.unparse(node)
    except Exception:
        return "<complex expression>"


def _classify_initial_visibility(name: str) -> tuple[str, list[str]]:
    """Determines initial visibility classification and rationale based on naming convention."""
    if name.startswith("__") and name.endswith("__"):
        return "PUBLIC" if name in {"__init__", "__call__", "__enter__", "__exit__", "__iter__", "__repr__", "__str__"} else "INTERNAL", [f"Python dunder protocol method: {name}"]
    elif name.startswith("_"):
        return "INTERNAL", [f"Identifier '{name}' has leading underscore"]
    else:
        return "PUBLIC", [f"Identifier '{name}' has no leading underscore"]


class PythonASTParser:
    """
    Parses Python source files using Python's standard `ast` module.

    Extracts comprehensive signatures, classes, functions, docstrings, imports,
    and source locations without ever executing untrusted repository code.
    """

    def __init__(self, max_file_size: int = DEFAULT_MAX_FILE_SIZE):
        self.max_file_size = max_file_size

    def parse_file(self, file_path: Path, rel_path: str, module_name: str) -> ModuleInventory:
        """
        Parses a single Python file into a structured ModuleInventory.

        Handles syntax errors, non-UTF-8 encodings, and size limits safely.
        """
        try:
            file_size = file_path.stat().st_size
        except OSError as exc:
            return ModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                imports=[],
                classes=[],
                functions=[],
                parsing_status="SKIPPED",
                syntax_error=f"Cannot stat file: {exc}",
                file_size_bytes=0,
                line_count=0,
            )

        if file_size > self.max_file_size:
            return ModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                imports=[],
                classes=[],
                functions=[],
                parsing_status="SKIPPED",
                syntax_error=f"File size {file_size} exceeds limit {self.max_file_size} bytes",
                file_size_bytes=file_size,
                line_count=0,
            )

        try:
            source_code = file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            try:
                source_code = file_path.read_text(encoding="latin-1")
            except OSError as exc:
                return ModuleInventory(
                    file_path=rel_path,
                    module_name=module_name,
                    imports=[],
                    classes=[],
                    functions=[],
                    parsing_status="SKIPPED",
                    syntax_error=f"Cannot read file with encoding fallback: {exc}",
                    file_size_bytes=file_size,
                    line_count=0,
                )
        except OSError as exc:
            return ModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                imports=[],
                classes=[],
                functions=[],
                parsing_status="SKIPPED",
                syntax_error=f"Cannot read file: {exc}",
                file_size_bytes=file_size,
                line_count=0,
            )

        line_count = len(source_code.splitlines())

        try:
            tree = ast.parse(source_code, filename=rel_path)
        except SyntaxError as exc:
            return ModuleInventory(
                file_path=rel_path,
                module_name=module_name,
                imports=[],
                classes=[],
                functions=[],
                parsing_status="SYNTAX_ERROR",
                syntax_error=f"SyntaxError at line {exc.lineno}, col {exc.offset}: {exc.msg}",
                file_size_bytes=file_size,
                line_count=line_count,
            )

        imports: list[ImportInfo] = []
        classes: list[ClassSymbol] = []
        functions: list[FunctionSymbol] = []

        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                imports.append(self._extract_import(node))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.append(self._extract_function(node, rel_path, parent_name=None))
            elif isinstance(node, ast.ClassDef):
                classes.append(self._extract_class(node, rel_path, parent_name=None))

        return ModuleInventory(
            file_path=rel_path,
            module_name=module_name,
            imports=imports,
            classes=classes,
            functions=functions,
            parsing_status="SUCCESS",
            syntax_error=None,
            file_size_bytes=file_size,
            line_count=line_count,
        )

    def _extract_import(self, node: ast.Import | ast.ImportFrom) -> ImportInfo:
        """Extracts import details from Import or ImportFrom AST node."""
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
            alias_map = {alias.name: alias.asname for alias in node.names if alias.asname}
            return ImportInfo(
                module=None,
                names=names,
                alias_map=alias_map,
                is_relative=False,
                level=0,
            )
        else:
            names = [alias.name for alias in node.names]
            alias_map = {alias.name: alias.asname for alias in node.names if alias.asname}
            return ImportInfo(
                module=node.module,
                names=names,
                alias_map=alias_map,
                is_relative=node.level > 0,
                level=node.level,
            )

    def _extract_signature(self, args_node: ast.arguments, returns_node: ast.expr | None) -> SignatureInfo:
        """Extracts complete parameter information across all Python calling conventions."""
        parameters: list[ParameterInfo] = []

        # Positional-only args and standard args share defaults from the right
        pos_args = list(args_node.posonlyargs) + list(args_node.args)
        num_pos_args = len(pos_args)
        defaults = list(args_node.defaults)
        num_defaults = len(defaults)
        default_offset = num_pos_args - num_defaults

        # 1. Positional-only arguments (Python 3.8+)
        for idx, arg in enumerate(args_node.posonlyargs):
            default_idx = idx - default_offset
            has_default = default_idx >= 0
            default_repr = _safe_unparse(defaults[default_idx]) if has_default else None
            parameters.append(
                ParameterInfo(
                    name=arg.arg,
                    kind="POSITIONAL_ONLY",
                    has_default=has_default,
                    default_repr=default_repr,
                    type_annotation=_safe_unparse(arg.annotation),
                )
            )

        # 2. Positional or Keyword arguments
        num_posonly = len(args_node.posonlyargs)
        for idx, arg in enumerate(args_node.args):
            overall_idx = num_posonly + idx
            default_idx = overall_idx - default_offset
            has_default = default_idx >= 0
            default_repr = _safe_unparse(defaults[default_idx]) if has_default else None
            parameters.append(
                ParameterInfo(
                    name=arg.arg,
                    kind="POSITIONAL_OR_KEYWORD",
                    has_default=has_default,
                    default_repr=default_repr,
                    type_annotation=_safe_unparse(arg.annotation),
                )
            )

        # 3. Variadic positional (*args)
        if args_node.vararg is not None:
            parameters.append(
                ParameterInfo(
                    name=args_node.vararg.arg,
                    kind="VAR_POSITIONAL",
                    has_default=False,
                    default_repr=None,
                    type_annotation=_safe_unparse(args_node.vararg.annotation),
                )
            )

        # 4. Keyword-only arguments
        for arg, default in zip(args_node.kwonlyargs, args_node.kw_defaults, strict=False):
            has_default = default is not None
            default_repr = _safe_unparse(default) if has_default else None
            parameters.append(
                ParameterInfo(
                    name=arg.arg,
                    kind="KEYWORD_ONLY",
                    has_default=has_default,
                    default_repr=default_repr,
                    type_annotation=_safe_unparse(arg.annotation),
                )
            )

        # 5. Variadic keyword (**kwargs)
        if args_node.kwarg is not None:
            parameters.append(
                ParameterInfo(
                    name=args_node.kwarg.arg,
                    kind="VAR_KEYWORD",
                    has_default=False,
                    default_repr=None,
                    type_annotation=_safe_unparse(args_node.kwarg.annotation),
                )
            )

        return SignatureInfo(
            parameters=parameters,
            return_annotation=_safe_unparse(returns_node),
        )

    def _extract_function(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        file_path: str,
        parent_name: str | None,
    ) -> FunctionSymbol:
        """Extracts a function or method symbol with qualified name and signature."""
        name = node.name
        qualified_name = f"{parent_name}.{name}" if parent_name else name
        is_async = isinstance(node, ast.AsyncFunctionDef)

        decorators = [_safe_unparse(d) or "" for d in node.decorator_list]

        # Determine method kind
        if parent_name is None:
            kind = "FUNCTION"
        elif "staticmethod" in decorators:
            kind = "STATIC_METHOD"
        elif "classmethod" in decorators:
            kind = "CLASS_METHOD"
        else:
            kind = "METHOD"

        visibility, evidence = _classify_initial_visibility(name)
        signature = self._extract_signature(node.args, node.returns)
        docstring = ast.get_docstring(node)

        location = SourceLocation(
            file_path=file_path,
            lineno=node.lineno,
            end_lineno=getattr(node, "end_lineno", None),
            col_offset=node.col_offset,
            end_col_offset=getattr(node, "end_col_offset", None),
        )

        return FunctionSymbol(
            name=name,
            qualified_name=qualified_name,
            module_path=file_path,
            kind=kind,
            visibility=visibility,
            visibility_evidence=evidence,
            signature=signature,
            decorators=decorators,
            docstring=docstring,
            location=location,
            parent_symbol=parent_name,
            is_async=is_async,
        )

    def _extract_class(
        self,
        node: ast.ClassDef,
        file_path: str,
        parent_name: str | None,
    ) -> ClassSymbol:
        """Extracts a class symbol including base classes, decorators, methods, and nested members."""
        name = node.name
        qualified_name = f"{parent_name}.{name}" if parent_name else name

        bases = [_safe_unparse(base) or "" for base in node.bases]
        decorators = [_safe_unparse(d) or "" for d in node.decorator_list]
        docstring = ast.get_docstring(node)
        visibility, evidence = _classify_initial_visibility(name)

        methods: list[FunctionSymbol] = []
        class_variables: list[str] = []

        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods.append(self._extract_function(item, file_path, parent_name=qualified_name))
            elif isinstance(item, ast.Assign):
                for target in item.targets:
                    if isinstance(target, ast.Name):
                        class_variables.append(target.id)
            elif isinstance(item, ast.AnnAssign):
                if isinstance(item.target, ast.Name):
                    class_variables.append(item.target.id)

        location = SourceLocation(
            file_path=file_path,
            lineno=node.lineno,
            end_lineno=getattr(node, "end_lineno", None),
            col_offset=node.col_offset,
            end_col_offset=getattr(node, "end_col_offset", None),
        )

        return ClassSymbol(
            name=name,
            qualified_name=qualified_name,
            module_path=file_path,
            visibility=visibility,
            visibility_evidence=evidence,
            bases=bases,
            decorators=decorators,
            docstring=docstring,
            location=location,
            methods=methods,
            class_variables=class_variables,
        )
