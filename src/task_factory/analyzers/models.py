"""
Core data models for Repository AST & Public API Analyzers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class SourceLocation:
    """Exact source coordinates within a file."""

    file_path: str
    lineno: int
    end_lineno: int | None
    col_offset: int
    end_col_offset: int | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ParameterInfo:
    """Detailed parameter metadata from function/method signature."""

    name: str
    kind: str  # POSITIONAL_ONLY, POSITIONAL_OR_KEYWORD, VAR_POSITIONAL, KEYWORD_ONLY, VAR_KEYWORD
    has_default: bool
    default_repr: str | None
    type_annotation: str | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SignatureInfo:
    """Full signature specification."""

    parameters: list[ParameterInfo]
    return_annotation: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "parameters": [p.to_dict() for p in self.parameters],
            "return_annotation": self.return_annotation,
        }


@dataclass(frozen=True)
class FunctionSymbol:
    """Extracted function or method symbol."""

    name: str
    qualified_name: str
    module_path: str
    kind: str  # FUNCTION, METHOD, STATIC_METHOD, CLASS_METHOD
    visibility: str  # PUBLIC, INTERNAL, UNDETERMINED
    visibility_evidence: list[str]
    signature: SignatureInfo
    decorators: list[str]
    docstring: str | None
    location: SourceLocation
    parent_symbol: str | None
    is_async: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "qualified_name": self.qualified_name,
            "module_path": self.module_path,
            "kind": self.kind,
            "visibility": self.visibility,
            "visibility_evidence": list(self.visibility_evidence),
            "signature": self.signature.to_dict(),
            "decorators": list(self.decorators),
            "docstring": self.docstring,
            "location": self.location.to_dict(),
            "parent_symbol": self.parent_symbol,
            "is_async": self.is_async,
        }


@dataclass(frozen=True)
class ClassSymbol:
    """Extracted class symbol."""

    name: str
    qualified_name: str
    module_path: str
    visibility: str  # PUBLIC, INTERNAL, UNDETERMINED
    visibility_evidence: list[str]
    bases: list[str]
    decorators: list[str]
    docstring: str | None
    location: SourceLocation
    methods: list[FunctionSymbol]
    class_variables: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "qualified_name": self.qualified_name,
            "module_path": self.module_path,
            "visibility": self.visibility,
            "visibility_evidence": list(self.visibility_evidence),
            "bases": list(self.bases),
            "decorators": list(self.decorators),
            "docstring": self.docstring,
            "location": self.location.to_dict(),
            "methods": [m.to_dict() for m in self.methods],
            "class_variables": list(self.class_variables),
        }


@dataclass(frozen=True)
class ImportInfo:
    """Import statement details."""

    module: str | None
    names: list[str]
    alias_map: dict[str, str]
    is_relative: bool
    level: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "module": self.module,
            "names": list(self.names),
            "alias_map": dict(self.alias_map),
            "is_relative": self.is_relative,
            "level": self.level,
        }


@dataclass(frozen=True)
class ModuleInventory:
    """Structural inventory of a parsed source file."""

    file_path: str
    module_name: str
    imports: list[ImportInfo]
    classes: list[ClassSymbol]
    functions: list[FunctionSymbol]
    parsing_status: str  # SUCCESS, SYNTAX_ERROR, SKIPPED
    syntax_error: str | None
    file_size_bytes: int
    line_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "file_path": self.file_path,
            "module_name": self.module_name,
            "imports": [i.to_dict() for i in self.imports],
            "classes": [c.to_dict() for c in self.classes],
            "functions": [f.to_dict() for f in self.functions],
            "parsing_status": self.parsing_status,
            "syntax_error": self.syntax_error,
            "file_size_bytes": self.file_size_bytes,
            "line_count": self.line_count,
        }


@dataclass(frozen=True)
class ExtensionPointInfo:
    """Identified extension point or customization hook in public API."""

    name: str
    target_class_or_function: str
    category: str  # OPTION_EXTENSION, COMMAND_EXTENSION, CONTEXT_LIFECYCLE, PARAMETER_PARSING, TYPE_CONVERSION, CALLBACK_HOOK
    classification: str  # CONFIRMED_PUBLIC_API, INTERNAL_IMPLEMENTATION, POTENTIAL_EXTENSION_POINT
    description: str
    declaration_location: SourceLocation
    relevant_parameters_or_methods: list[str]
    relevant_tests: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "target_class_or_function": self.target_class_or_function,
            "category": self.category,
            "classification": self.classification,
            "description": self.description,
            "declaration_location": self.declaration_location.to_dict(),
            "relevant_parameters_or_methods": list(self.relevant_parameters_or_methods),
            "relevant_tests": list(self.relevant_tests),
        }


@dataclass(frozen=True)
class RepositoryInventory:
    """Repository identity and project structure metadata."""

    repository_id: str
    canonical_repo_url: str
    commit_sha: str
    language: str
    python_version_support: str | None
    source_directories: list[str]
    test_directories: list[str]
    test_configuration: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "repository_id": self.repository_id,
            "canonical_repo_url": self.canonical_repo_url,
            "commit_sha": self.commit_sha,
            "language": self.language,
            "python_version_support": self.python_version_support,
            "source_directories": list(self.source_directories),
            "test_directories": list(self.test_directories),
            "test_configuration": dict(self.test_configuration),
        }


@dataclass(frozen=True)
class AnalysisResult:
    """Complete, serializable repository analysis deliverable."""

    schema_version: str
    analyzer_name: str
    analyzer_version: str
    analysis_timestamp_utc: str
    repository: RepositoryInventory
    modules: list[ModuleInventory]
    public_api_symbols: list[str]
    extension_points: list[ExtensionPointInfo]
    warnings: list[str]
    errors: list[str]
    summary: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "analyzer_name": self.analyzer_name,
            "analyzer_version": self.analyzer_version,
            "analysis_timestamp_utc": self.analysis_timestamp_utc,
            "repository": self.repository.to_dict(),
            "modules": [m.to_dict() for m in self.modules],
            "public_api_symbols": list(self.public_api_symbols),
            "extension_points": [ep.to_dict() for ep in self.extension_points],
            "warnings": list(self.warnings),
            "errors": list(self.errors),
            "summary": dict(self.summary),
        }
