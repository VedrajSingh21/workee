"""
Click repository AST and public API analyzer.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

from task_factory.analyzers.base import BaseRepositoryAnalyzer
from task_factory.analyzers.models import (
    AnalysisResult,
    ClassSymbol,
    ExtensionPointInfo,
    FunctionSymbol,
    ModuleInventory,
    RepositoryInventory,
    SourceLocation,
)
from task_factory.analyzers.python_ast import PythonASTParser
from task_factory.errors import TaskFactoryError

CLICK_ANALYZER_NAME = "click_analyzer"
CLICK_ANALYZER_VERSION = "0.1.0"
SCHEMA_VERSION = "1.0"

# Files and directories to ignore during AST exploration
IGNORED_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "env",
    ".tox",
    "build",
    "dist",
    "egg-info",
}


class ClickAnalyzer(BaseRepositoryAnalyzer):
    """
    Dedicated analyzer for Pallets/Click repositories.

    Extracts comprehensive AST symbol inventories, verifies public exports from
    click/__init__.py, documents inheritance hierarchies, and catalogs extension points
    across Command, Group, Context, Option, and Parameter.
    """

    @property
    def language(self) -> str:
        return "Python"

    @property
    def analyzer_name(self) -> str:
        return CLICK_ANALYZER_NAME

    @property
    def analyzer_version(self) -> str:
        return CLICK_ANALYZER_VERSION

    def __init__(self, parser: PythonASTParser | None = None):
        self.parser = parser or PythonASTParser()

    def analyze(self, checkout_dir: Path, repo_id: str, commit_sha: str) -> AnalysisResult:
        """
        Executes static AST analysis of Click at the specified pinned commit.
        """
        resolved_dir = checkout_dir.resolve()
        if not resolved_dir.is_dir():
            raise TaskFactoryError(f"Checkout directory does not exist: {checkout_dir}")

        src_dir = resolved_dir / "src" / "click"
        if not src_dir.is_dir():
            # Fallback if src layout is not used (e.g. direct click/ package)
            src_dir = resolved_dir / "click"
        if not src_dir.is_dir():
            raise TaskFactoryError(f"Click source directory not found in checkout: {checkout_dir}")

        tests_dir = resolved_dir / "tests"

        # 1. Collect and parse all Python modules deterministically
        modules: list[ModuleInventory] = []
        warnings: list[str] = []
        errors: list[str] = []

        # Find all python files under src_dir
        py_files: list[Path] = []
        for root, dirs, files in os.walk(src_dir):
            dirs[:] = [d for d in dirs if d not in IGNORED_DIRS and not d.endswith(".egg-info")]
            for file in files:
                if file.endswith(".py"):
                    py_files.append(Path(root) / file)

        py_files.sort(key=lambda p: p.as_posix())

        for py_file in py_files:
            rel_path = py_file.relative_to(resolved_dir).as_posix()
            mod_name = rel_path.replace("/", ".").replace("\\", ".")
            if mod_name.endswith(".py"):
                mod_name = mod_name[:-3]
            if mod_name.startswith("src."):
                mod_name = mod_name[4:]

            mod_inv = self.parser.parse_file(py_file, rel_path, mod_name)
            modules.append(mod_inv)

            if mod_inv.parsing_status == "SYNTAX_ERROR":
                errors.append(f"Syntax error in {rel_path}: {mod_inv.syntax_error}")
            elif mod_inv.parsing_status == "SKIPPED":
                warnings.append(f"Skipped file {rel_path}: {mod_inv.syntax_error}")

        # 2. Extract public re-exports from click/__init__.py
        public_exports: set[str] = set()
        init_file = src_dir / "__init__.py"
        if init_file.is_file():
            init_inv = next((m for m in modules if m.file_path.endswith("__init__.py")), None)
            if init_inv:
                for imp in init_inv.imports:
                    for name in imp.names:
                        alias = imp.alias_map.get(name, name)
                        public_exports.add(alias)

        # 3. Corroborate symbol visibility using package export evidence
        updated_modules: list[ModuleInventory] = []
        all_public_symbols: list[str] = []

        for mod in modules:
            updated_classes: list[ClassSymbol] = []
            for cls_sym in mod.classes:
                evidence = list(cls_sym.visibility_evidence)
                if cls_sym.name in public_exports:
                    visibility = "PUBLIC"
                    evidence.append("Explicitly re-exported in click/__init__.py")
                    all_public_symbols.append(f"click.{cls_sym.name}")
                elif cls_sym.name.startswith("_"):
                    visibility = "INTERNAL"
                else:
                    visibility = cls_sym.visibility

                # Update methods inside class
                updated_methods: list[FunctionSymbol] = []
                for method in cls_sym.methods:
                    m_evidence = list(method.visibility_evidence)
                    if method.name.startswith("_") and not (method.name.startswith("__") and method.name.endswith("__")):
                        m_vis = "INTERNAL"
                    else:
                        m_vis = "PUBLIC" if visibility == "PUBLIC" else method.visibility
                    updated_methods.append(
                        FunctionSymbol(
                            name=method.name,
                            qualified_name=method.qualified_name,
                            module_path=method.module_path,
                            kind=method.kind,
                            visibility=m_vis,
                            visibility_evidence=m_evidence,
                            signature=method.signature,
                            decorators=method.decorators,
                            docstring=method.docstring,
                            location=method.location,
                            parent_symbol=method.parent_symbol,
                            is_async=method.is_async,
                        )
                    )

                updated_classes.append(
                    ClassSymbol(
                        name=cls_sym.name,
                        qualified_name=cls_sym.qualified_name,
                        module_path=cls_sym.module_path,
                        visibility=visibility,
                        visibility_evidence=evidence,
                        bases=cls_sym.bases,
                        decorators=cls_sym.decorators,
                        docstring=cls_sym.docstring,
                        location=cls_sym.location,
                        methods=updated_methods,
                        class_variables=cls_sym.class_variables,
                    )
                )

            updated_functions: list[FunctionSymbol] = []
            for fn_sym in mod.functions:
                evidence = list(fn_sym.visibility_evidence)
                if fn_sym.name in public_exports:
                    visibility = "PUBLIC"
                    evidence.append("Explicitly re-exported in click/__init__.py")
                    all_public_symbols.append(f"click.{fn_sym.name}")
                elif fn_sym.name.startswith("_"):
                    visibility = "INTERNAL"
                else:
                    visibility = fn_sym.visibility

                updated_functions.append(
                    FunctionSymbol(
                        name=fn_sym.name,
                        qualified_name=fn_sym.qualified_name,
                        module_path=fn_sym.module_path,
                        kind=fn_sym.kind,
                        visibility=visibility,
                        visibility_evidence=evidence,
                        signature=fn_sym.signature,
                        decorators=fn_sym.decorators,
                        docstring=fn_sym.docstring,
                        location=fn_sym.location,
                        parent_symbol=fn_sym.parent_symbol,
                        is_async=fn_sym.is_async,
                    )
                )

            updated_modules.append(
                ModuleInventory(
                    file_path=mod.file_path,
                    module_name=mod.module_name,
                    imports=mod.imports,
                    classes=updated_classes,
                    functions=updated_functions,
                    parsing_status=mod.parsing_status,
                    syntax_error=mod.syntax_error,
                    file_size_bytes=mod.file_size_bytes,
                    line_count=mod.line_count,
                )
            )

        all_public_symbols = sorted(set(all_public_symbols))

        # 4. Map existing tests for traceability
        test_files_map = self._map_test_files(tests_dir, resolved_dir)

        # 5. Extract extension points
        extension_points = self._extract_extension_points(updated_modules, test_files_map)
        extension_points.sort(key=lambda ep: ep.name)

        # 6. Repository inventory and project structure
        repo_inv = RepositoryInventory(
            repository_id=repo_id,
            canonical_repo_url="https://github.com/pallets/click.git",
            commit_sha=commit_sha,
            language="Python",
            python_version_support=">=3.7",
            source_directories=[src_dir.relative_to(resolved_dir).as_posix()],
            test_directories=[tests_dir.relative_to(resolved_dir).as_posix()] if tests_dir.is_dir() else [],
            test_configuration={"framework": "pytest", "runner": "pytest"},
        )

        total_classes = sum(len(m.classes) for m in updated_modules)
        total_functions = sum(len(m.functions) + sum(len(c.methods) for c in m.classes) for m in updated_modules)

        summary = {
            "total_modules": len(updated_modules),
            "total_classes": total_classes,
            "total_functions_and_methods": total_functions,
            "public_symbols_count": len(all_public_symbols),
            "extension_points_count": len(extension_points),
            "parsing_warnings_count": len(warnings),
            "parsing_errors_count": len(errors),
        }

        return AnalysisResult(
            schema_version=SCHEMA_VERSION,
            analyzer_name=CLICK_ANALYZER_NAME,
            analyzer_version=CLICK_ANALYZER_VERSION,
            analysis_timestamp_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            repository=repo_inv,
            modules=updated_modules,
            public_api_symbols=all_public_symbols,
            extension_points=extension_points,
            warnings=warnings,
            errors=errors,
            summary=summary,
        )

    def _map_test_files(self, tests_dir: Path, repo_root: Path) -> dict[str, list[str]]:
        """Scans test directory to map test files to relevant Click API concepts."""
        mappings: dict[str, list[str]] = {
            "Option": [],
            "Command": [],
            "Group": [],
            "Context": [],
            "Parameter": [],
            "ParamType": [],
            "parser": [],
        }
        if not tests_dir.is_dir():
            return mappings

        for root, _, files in os.walk(tests_dir):
            for file in sorted(files):
                if file.startswith("test_") and file.endswith(".py"):
                    rel = Path(root, file).relative_to(repo_root).as_posix()
                    lower_file = file.lower()
                    if "option" in lower_file:
                        mappings["Option"].append(rel)
                    if "command" in lower_file:
                        mappings["Command"].append(rel)
                        mappings["Group"].append(rel)
                    if "context" in lower_file:
                        mappings["Context"].append(rel)
                    if "param" in lower_file:
                        mappings["Parameter"].append(rel)
                    if "type" in lower_file:
                        mappings["ParamType"].append(rel)
                    if "parser" in lower_file:
                        mappings["parser"].append(rel)

        return mappings

    def _extract_extension_points(
        self,
        modules: list[ModuleInventory],
        test_files_map: dict[str, list[str]],
    ) -> list[ExtensionPointInfo]:
        """Identifies and classifies all Click extension points and hooks."""
        extension_points: list[ExtensionPointInfo] = []

        # Find core.py module
        core_mod = next((m for m in modules if m.file_path.endswith("core.py")), None)

        def make_loc(mod: ModuleInventory | None, lineno: int = 1) -> SourceLocation:
            return SourceLocation(
                file_path=mod.file_path if mod else "src/click/core.py",
                lineno=lineno,
                end_lineno=None,
                col_offset=0,
                end_col_offset=None,
            )

        # 1. Option Declaration & Attributes
        opt_class = next((c for c in core_mod.classes if c.name == "Option"), None) if core_mod else None
        opt_init = next((m for m in opt_class.methods if m.name == "__init__"), None) if opt_class else None
        opt_loc = opt_init.location if opt_init else make_loc(core_mod, 1400)

        opt_params = [p.name for p in opt_init.signature.parameters] if opt_init else []
        extension_points.append(
            ExtensionPointInfo(
                name="click.Option.declaration_and_attributes",
                target_class_or_function="click.Option",
                category="OPTION_EXTENSION",
                classification="CONFIRMED_PUBLIC_API",
                description="Constructor parameters and declarations defining option behavior, flags, multiple occurrences, and prompt integration.",
                declaration_location=opt_loc,
                relevant_parameters_or_methods=opt_params,
                relevant_tests=test_files_map.get("Option", ["tests/test_options.py"]),
            )
        )

        # 2. Parameter Callback and Type Conversion
        param_class = next((c for c in core_mod.classes if c.name == "Parameter"), None) if core_mod else None
        param_loc = param_class.location if param_class else make_loc(core_mod, 600)
        param_methods = [m.name for m in param_class.methods] if param_class else []
        extension_points.append(
            ExtensionPointInfo(
                name="click.Parameter.processing_and_callbacks",
                target_class_or_function="click.Parameter",
                category="CALLBACK_HOOK",
                classification="CONFIRMED_PUBLIC_API",
                description="Parameter value processing pipeline: type casting, custom callbacks, and value exposition.",
                declaration_location=param_loc,
                relevant_parameters_or_methods=["type_cast_value", "process_value", "handle_parse_result"],
                relevant_tests=test_files_map.get("Parameter", ["tests/test_parameters.py"]),
            )
        )

        # 3. Command Argument Parsing Hook
        cmd_class = next((c for c in core_mod.classes if c.name == "Command"), None) if core_mod else None
        cmd_parse = next((m for m in cmd_class.methods if m.name == "parse_args"), None) if cmd_class else None
        cmd_loc = cmd_parse.location if cmd_parse else make_loc(core_mod, 1000)
        extension_points.append(
            ExtensionPointInfo(
                name="click.Command.parse_args",
                target_class_or_function="click.Command.parse_args",
                category="PARAMETER_PARSING",
                classification="CONFIRMED_PUBLIC_API",
                description="Core command argument parsing method where option parsing and cross-parameter validation hooks execute.",
                declaration_location=cmd_loc,
                relevant_parameters_or_methods=["parse_args", "make_parser", "get_params"],
                relevant_tests=test_files_map.get("Command", ["tests/test_commands.py"]),
            )
        )

        # 4. Group Subcommand Resolution
        grp_class = next((c for c in core_mod.classes if c.name == "Group"), None) if core_mod else None
        grp_loc = grp_class.location if grp_class else make_loc(core_mod, 1800)
        extension_points.append(
            ExtensionPointInfo(
                name="click.Group.command_resolution",
                target_class_or_function="click.Group",
                category="COMMAND_EXTENSION",
                classification="CONFIRMED_PUBLIC_API",
                description="Multi-command and sub-command routing: dynamic command resolution via list_commands and get_command.",
                declaration_location=grp_loc,
                relevant_parameters_or_methods=["add_command", "command", "group", "get_command", "list_commands"],
                relevant_tests=test_files_map.get("Group", ["tests/test_commands.py"]),
            )
        )

        # 5. Context Parameter Source Lifecycle
        ctx_class = next((c for c in core_mod.classes if c.name == "Context"), None) if core_mod else None
        ctx_loc = ctx_class.location if ctx_class else make_loc(core_mod, 200)
        extension_points.append(
            ExtensionPointInfo(
                name="click.Context.parameter_sources",
                target_class_or_function="click.Context",
                category="CONTEXT_LIFECYCLE",
                classification="CONFIRMED_PUBLIC_API",
                description="Context execution state tracking parameter origins (COMMANDLINE, ENVIRONMENT, DEFAULT, DEFAULT_MAP).",
                declaration_location=ctx_loc,
                relevant_parameters_or_methods=["get_parameter_source", "set_parameter_source", "params", "args"],
                relevant_tests=test_files_map.get("Context", ["tests/test_context.py"]),
            )
        )

        # 6. ParamType Conversion
        types_mod = next((m for m in modules if m.file_path.endswith("types.py")), None)
        pt_class = next((c for c in types_mod.classes if c.name == "ParamType"), None) if types_mod else None
        pt_loc = pt_class.location if pt_class else make_loc(types_mod, 50)
        extension_points.append(
            ExtensionPointInfo(
                name="click.ParamType.custom_types",
                target_class_or_function="click.ParamType",
                category="TYPE_CONVERSION",
                classification="CONFIRMED_PUBLIC_API",
                description="Custom parameter types: convert value from raw string, handle errors, and provide shell completion.",
                declaration_location=pt_loc,
                relevant_parameters_or_methods=["convert", "fail", "shell_complete"],
                relevant_tests=test_files_map.get("ParamType", ["tests/test_types.py"]),
            )
        )

        # 7. Internal OptionParser Hook
        parser_mod = next((m for m in modules if m.file_path.endswith("parser.py")), None)
        opt_parser_cls = next((c for c in parser_mod.classes if c.name == "OptionParser"), None) if parser_mod else None
        parser_loc = opt_parser_cls.location if opt_parser_cls else make_loc(parser_mod, 100)
        extension_points.append(
            ExtensionPointInfo(
                name="click.parser.OptionParser.internal_parsing",
                target_class_or_function="click.parser.OptionParser",
                category="PARAMETER_PARSING",
                classification="INTERNAL_IMPLEMENTATION",
                description="Internal token-level CLI parsing machinery responsible for mapping sys.argv flags to parameter names.",
                declaration_location=parser_loc,
                relevant_parameters_or_methods=["_process_opts", "_process_args", "parse_args"],
                relevant_tests=test_files_map.get("parser", ["tests/test_parser.py"]),
            )
        )

        return extension_points
