"""
Local project scanning orchestrator for `workee scan`.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import List

from task_factory.agent.knowledge_models import redact_secrets_in_text
from task_factory.git import (
    get_head_commit_sha,
    get_origin_url,
    is_valid_git_repository,
    run_git,
)

from .analyzers import get_language_analyzer
from .filesystem import DEFAULT_MAX_DEPTH, DEFAULT_MAX_FILES, FilesystemScanner, resolve_scan_root
from .models import (
    DirectorySummary,
    EntryPointInfo,
    GitSummary,
    ModuleAnalysisSummary,
    ProjectScanReport,
)
from .tech_detector import TechDetector


def _inspect_git(root: Path) -> GitSummary:
    """Safely inspect Git state without modifying the repository."""
    if not is_valid_git_repository(root):
        return GitSummary(is_git=False)

    branch: str | None = None
    head_sha: str | None = None
    origin: str | None = None
    is_clean: bool | None = None
    changed_count = 0

    try:
        head_sha = get_head_commit_sha(root)
    except Exception:
        head_sha = None

    try:
        b_proc = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=root, timeout=5.0, check=False)
        if b_proc.returncode == 0:
            b_name = b_proc.stdout.strip()
            branch = None if b_name == "HEAD" else b_name
    except Exception:
        branch = None

    try:
        origin = get_origin_url(root)
        if origin:
            origin = redact_secrets_in_text(origin)
    except Exception:
        origin = None

    try:
        s_proc = run_git(["status", "--porcelain"], cwd=root, timeout=5.0, check=False)
        if s_proc.returncode == 0:
            lines = [ln for ln in s_proc.stdout.splitlines() if ln.strip()]
            changed_count = len(lines)
            is_clean = changed_count == 0
    except Exception:
        is_clean = None

    return GitSummary(
        is_git=True,
        git_root=str(root),
        active_branch=branch,
        head_commit=head_sha,
        origin_url=origin,
        is_clean=is_clean,
        changed_files_count=changed_count,
    )


class ProjectScanner:
    """Coordinates safe, read-only scanning of an arbitrary local project directory."""

    SCHEMA_VERSION = "1.0"

    def __init__(
        self,
        max_files: int = DEFAULT_MAX_FILES,
        max_depth: int = DEFAULT_MAX_DEPTH,
    ) -> None:
        self.max_files = max_files
        self.max_depth = max_depth
        self._fs_scanner = FilesystemScanner(max_files=max_files, max_depth=max_depth)
        self._tech_detector = TechDetector()

    def scan(self, target: str | Path = ".") -> ProjectScanReport:
        root = resolve_scan_root(target)
        fs_result = self._fs_scanner.scan(root)
        git_summary = _inspect_git(root)

        # Run registered language AST analyzers
        modules: List[ModuleAnalysisSummary] = []
        ast_supported_languages: set[str] = set()
        for lang, files in sorted(fs_result.source_files_by_language.items()):
            analyzer = get_language_analyzer(lang)
            if analyzer is not None:
                ast_supported_languages.add(lang)
                modules.extend(analyzer.analyze_files(root, files))

        tech, metadata, entry_points, tech_warnings = self._tech_detector.detect(
            root=root,
            fs_result=fs_result,
            ast_supported_languages=ast_supported_languages,
        )

        # Add Python __main__ / __main__.py entry points discovered via AST
        for mod in modules:
            if mod.has_main_guard:
                entry_points.append(
                    EntryPointInfo(
                        name=Path(mod.rel_path).stem,
                        kind="python_main",
                        target=mod.rel_path,
                        source=f"{mod.rel_path} (__main__ guard)",
                    )
                )
            elif Path(mod.rel_path).name == "__main__.py":
                entry_points.append(
                    EntryPointInfo(
                        name=mod.module_name,
                        kind="module_main",
                        target=mod.rel_path,
                        source=mod.rel_path,
                    )
                )

        env_info = self._tech_detector.detect_environment(
            [lang.language for lang in tech.languages]
        )

        structure = DirectorySummary(
            total_files_scanned=fs_result.total_files_scanned,
            total_directories_scanned=fs_result.total_directories_scanned,
            top_level_directories=fs_result.top_level_directories,
            top_level_files=fs_result.top_level_files,
            source_directories=sorted(fs_result.source_directories),
            test_directories=sorted(fs_result.test_directories),
            test_files=fs_result.test_files,
            documentation_files=fs_result.documentation_files,
            config_files=fs_result.config_files,
            ci_workflows=fs_result.ci_workflows,
            ignored_directories_skipped=sorted(fs_result.ignored_directories_skipped),
            sensitive_files_redacted=fs_result.sensitive_files_redacted,
            symlinks_skipped=fs_result.symlinks_skipped,
            permission_errors=fs_result.permission_errors,
            truncated=fs_result.truncated,
        )

        warnings = list(fs_result.warnings) + tech_warnings
        if fs_result.total_files_scanned == 0:
            warnings.append("Project directory contains no scannable files.")

        return ProjectScanReport(
            schema_version=self.SCHEMA_VERSION,
            scanned_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            project_root=str(root),
            repo_name=metadata.name or root.name,
            git=git_summary,
            environment=env_info,
            structure=structure,
            technologies=tech,
            metadata=metadata,
            entry_points=entry_points,
            modules=modules,
            warnings=warnings,
            limits_applied={"max_files": self.max_files, "max_depth": self.max_depth},
        )
