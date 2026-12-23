"""
Structured data models for local project scanning and explanation.

Every model supports deterministic JSON serialization via `to_dict()` and
preserves explicit epistemic boundaries (`CONFIRMED`, `INFERRED`, `UNKNOWN`).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class EpistemicItem:
    """Statement tagged with epistemic certainty and supporting evidence."""

    statement: str
    status: str  # "CONFIRMED" | "INFERRED" | "UNKNOWN"
    evidence: List[str] = field(default_factory=list)
    note: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class GitSummary:
    """Read-only Git repository state for a scanned project."""

    is_git: bool
    git_root: Optional[str] = None
    active_branch: Optional[str] = None
    head_commit: Optional[str] = None
    origin_url: Optional[str] = None
    is_clean: Optional[bool] = None
    changed_files_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EnvironmentInfo:
    """Detected local host/tool versions relevant to the scanned project."""

    os_name: str
    os_release: str
    python_version: str
    python_executable: str
    git_version: Optional[str] = None
    detected_tools: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class LanguageStats:
    """Per-language file counts and AST support status."""

    language: str
    file_count: int
    extensions: List[str] = field(default_factory=list)
    ast_supported: bool = False
    note: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DependencyInfo:
    """A detected project dependency with its declared version specifier."""

    name: str
    specifier: str = ""
    scope: str = "runtime"  # "runtime" | "dev" | "optional"
    source_manifest: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TechnologyDetection:
    """Detected languages, frameworks, package managers, and manifests."""

    languages: List[LanguageStats] = field(default_factory=list)
    frameworks_and_libraries: List[DependencyInfo] = field(default_factory=list)
    package_managers: List[str] = field(default_factory=list)
    dependency_manifests: List[str] = field(default_factory=list)
    test_frameworks: List[str] = field(default_factory=list)
    unknown_or_unsupported: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "languages": [lang.to_dict() for lang in self.languages],
            "frameworks_and_libraries": [dep.to_dict() for dep in self.frameworks_and_libraries],
            "package_managers": list(self.package_managers),
            "dependency_manifests": list(self.dependency_manifests),
            "test_frameworks": list(self.test_frameworks),
            "unknown_or_unsupported": list(self.unknown_or_unsupported),
        }


@dataclass
class ProjectMetadata:
    """Extracted project metadata from manifests and documentation."""

    name: Optional[str] = None
    version: Optional[str] = None
    description: Optional[str] = None
    requires_python: Optional[str] = None
    license_name: Optional[str] = None
    readme_summary: Optional[str] = None
    metadata_sources: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class EntryPointInfo:
    """Detected application or CLI entry point."""

    name: str
    kind: str  # "cli_script" | "python_main" | "package_main" | "module_main"
    target: str
    source: str
    status: str = "CONFIRMED"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DirectorySummary:
    """Structured inventory of scanned directories and files."""

    total_files_scanned: int
    total_directories_scanned: int
    top_level_directories: List[str] = field(default_factory=list)
    top_level_files: List[str] = field(default_factory=list)
    source_directories: List[str] = field(default_factory=list)
    test_directories: List[str] = field(default_factory=list)
    test_files: List[str] = field(default_factory=list)
    documentation_files: List[str] = field(default_factory=list)
    config_files: List[str] = field(default_factory=list)
    ci_workflows: List[str] = field(default_factory=list)
    ignored_directories_skipped: List[str] = field(default_factory=list)
    sensitive_files_redacted: List[str] = field(default_factory=list)
    symlinks_skipped: int = 0
    permission_errors: int = 0
    truncated: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ModuleAnalysisSummary:
    """AST summary for an analyzed source module."""

    rel_path: str
    module_name: str
    language: str
    line_count: int
    parsing_status: str  # "SUCCESS" | "SYNTAX_ERROR" | "SKIPPED"
    imports: List[str] = field(default_factory=list)
    classes: List[str] = field(default_factory=list)
    functions: List[str] = field(default_factory=list)
    has_main_guard: bool = False
    syntax_error: Optional[str] = None
    function_signatures: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ProjectScanReport:
    """Complete structured output produced by `workee scan`."""

    schema_version: str
    scanned_at_utc: str
    project_root: str
    repo_name: str
    git: GitSummary
    environment: EnvironmentInfo
    structure: DirectorySummary
    technologies: TechnologyDetection
    metadata: ProjectMetadata
    entry_points: List[EntryPointInfo] = field(default_factory=list)
    modules: List[ModuleAnalysisSummary] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    limits_applied: Dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "scanned_at_utc": self.scanned_at_utc,
            "project_root": self.project_root,
            "repo_name": self.repo_name,
            "git": self.git.to_dict(),
            "environment": self.environment.to_dict(),
            "structure": self.structure.to_dict(),
            "technologies": self.technologies.to_dict(),
            "metadata": self.metadata.to_dict(),
            "entry_points": [ep.to_dict() for ep in self.entry_points],
            "modules": [mod.to_dict() for mod in self.modules],
            "warnings": list(self.warnings),
            "limits_applied": dict(self.limits_applied),
        }


@dataclass
class ComponentSummary:
    """Describes a major module/package component in the repository."""

    name: str
    path: str
    module_count: int
    total_lines: int
    key_symbols: List[str] = field(default_factory=list)
    internal_dependencies: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ProjectExplanationReport:
    """Evidence-backed project explanation produced by `workee explain`."""

    schema_version: str
    generated_at_utc: str
    project_root: str
    repo_name: str
    purpose: EpistemicItem
    primary_technologies: List[str] = field(default_factory=list)
    architecture_overview: EpistemicItem = field(
        default_factory=lambda: EpistemicItem(statement="Unknown", status="UNKNOWN")
    )
    major_components: List[ComponentSummary] = field(default_factory=list)
    directory_organization: List[str] = field(default_factory=list)
    key_dependencies: List[str] = field(default_factory=list)
    likely_execution_flow: EpistemicItem = field(
        default_factory=lambda: EpistemicItem(statement="Unknown", status="UNKNOWN")
    )
    testing_structure: EpistemicItem = field(
        default_factory=lambda: EpistemicItem(statement="Unknown", status="UNKNOWN")
    )
    observations_and_uncertainties: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "generated_at_utc": self.generated_at_utc,
            "project_root": self.project_root,
            "repo_name": self.repo_name,
            "purpose": self.purpose.to_dict(),
            "primary_technologies": list(self.primary_technologies),
            "architecture_overview": self.architecture_overview.to_dict(),
            "major_components": [c.to_dict() for c in self.major_components],
            "directory_organization": list(self.directory_organization),
            "key_dependencies": list(self.key_dependencies),
            "likely_execution_flow": self.likely_execution_flow.to_dict(),
            "testing_structure": self.testing_structure.to_dict(),
            "observations_and_uncertainties": list(self.observations_and_uncertainties),
        }
