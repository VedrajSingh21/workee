"""
Automatic Workspace Awareness and Repository Inspection for RepoMind.
Delegates deep workspace indexing to repo_intelligence while preserving
concise WorkspaceContext and architecture inspection APIs.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .repo_intelligence import (
    RepositoryIndex,
    build_repository_index,
    get_or_build_repository_index,
    is_sensitive_path,
)

EXCLUDED_NAMES = {
    ".git",
    ".venv",
    "venv",
    "env",
    ".env",
    ".idea",
    ".vscode",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    "build",
    "dist",
    "*.egg-info",
}

SENSITIVE_PATTERNS = {
    ".env",
    "id_rsa",
    "id_ed25519",
    "credentials",
    "secret",
    "token",
    ".pem",
    ".key",
}


def _is_sensitive(name: str) -> bool:
    return is_sensitive_path(name)


@dataclass
class WorkspaceContext:
    """Encapsulates detected workspace and repository metadata."""

    workspace_root: Path
    repo_name: str
    is_git: bool
    git_root: Optional[Path] = None
    origin_url: Optional[str] = None
    active_branch: Optional[str] = None
    head_commit: Optional[str] = None
    is_clean: bool = True
    modified_files_count: int = 0
    changed_files: List[str] = field(default_factory=list)
    project_name: Optional[str] = None
    project_version: Optional[str] = None
    project_description: Optional[str] = None
    layout_type: str = "unknown"  # "src_layout", "flat_package", "generic"
    key_directories: List[str] = field(default_factory=list)
    key_files: List[str] = field(default_factory=list)
    entry_points: Dict[str, str] = field(default_factory=dict)
    dependencies: List[str] = field(default_factory=list)
    ci_workflows: List[str] = field(default_factory=list)
    detected_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["workspace_root"] = str(self.workspace_root)
        if self.git_root:
            d["git_root"] = str(self.git_root)
        return d

    def to_summary_prompt(self, max_chars: int = 1500) -> str:
        """Formats a concise, bounded workspace summary for context injection."""
        lines: List[str] = [
            f"[Active Workspace: '{self.repo_name}']",
            f"  - Root Path: {self.workspace_root}",
        ]
        if self.is_git:
            branch_str = self.active_branch or "detached HEAD"
            sha_str = self.head_commit[:8] if self.head_commit else "unknown"
            tree_str = "clean" if self.is_clean else f"{self.modified_files_count} modified/untracked item(s)"
            lines.append(f"  - Git Repository: Branch '{branch_str}', Commit {sha_str}, Working tree: {tree_str}")
            if self.origin_url:
                lines.append(f"  - Git Remote: {self.origin_url}")
        else:
            lines.append("  - Git Repository: False (Not a recognized Git repository)")

        if self.project_name:
            v_str = f" v{self.project_version}" if self.project_version else ""
            desc_str = f" - {self.project_description}" if self.project_description else ""
            lines.append(f"  - Package Metadata: {self.project_name}{v_str}{desc_str}")

        if self.entry_points:
            ep_str = ", ".join(f"{k}={v}" for k, v in self.entry_points.items())
            lines.append(f"  - Entry Points: {ep_str}")

        if self.dependencies:
            lines.append(f"  - Dependencies: {', '.join(self.dependencies[:8])}")

        if self.layout_type != "unknown":
            lines.append(f"  - Project Layout: {self.layout_type}")

        if self.key_directories:
            lines.append(f"  - Key Directories: {', '.join(self.key_directories[:8])}")

        if self.key_files:
            lines.append(f"  - Key Files: {', '.join(self.key_files[:10])}")

        summary = "\n".join(lines)
        if len(summary) > max_chars:
            summary = summary[: max_chars - 20] + "... [truncated]"
        return summary

    @classmethod
    def from_index(cls, index: RepositoryIndex) -> "WorkspaceContext":
        return cls(
            workspace_root=index.workspace_root,
            repo_name=index.repo_name,
            is_git=index.is_git,
            git_root=index.git_root,
            origin_url=index.origin_url,
            active_branch=index.active_branch,
            head_commit=index.head_commit,
            is_clean=index.is_clean,
            modified_files_count=index.modified_files_count,
            changed_files=list(index.changed_files),
            project_name=index.project_name,
            project_version=index.project_version,
            project_description=index.project_description,
            layout_type=index.layout_type,
            key_directories=list(index.key_directories),
            key_files=list(index.key_files),
            entry_points=dict(index.entry_points),
            dependencies=list(index.dependencies),
            ci_workflows=list(index.ci_workflows),
            detected_at=index.indexed_at,
        )


def detect_workspace(cwd: Optional[Path] = None, force_refresh: bool = False) -> WorkspaceContext:
    """
    Detects current working directory, Git state, project metadata,
    and important project files using incremental RepositoryIndex caching.
    """
    idx = get_or_build_repository_index(workspace_root=cwd, force_refresh=force_refresh)
    return WorkspaceContext.from_index(idx)


def inspect_workspace_architecture(
    workspace_root: Optional[Path] = None,
    max_depth: int = 2,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """
    Performs a deterministic, safe, read-only inspection of the repository
    architecture, dependencies, entry points, modules, tests, and CI workflows.
    Never executes arbitrary shell or modifies files.
    """
    idx = get_or_build_repository_index(workspace_root=workspace_root, force_refresh=force_refresh)
    root = idx.workspace_root

    # Build backward-compatible packages summary alongside richer module/dep info
    package_summary: Dict[str, Any] = {}
    src_dir = root / "src"
    if src_dir.is_dir():
        for item in sorted(src_dir.iterdir()):
            if item.is_dir() and not item.name.startswith((".", "_")) and not _is_sensitive(item.name):
                submodules: List[str] = []
                for sub in sorted(item.iterdir()):
                    if sub.is_dir() and not sub.name.startswith((".", "_")) and not _is_sensitive(sub.name):
                        submodules.append(sub.name)
                    elif sub.is_file() and sub.name.endswith(".py") and not _is_sensitive(sub.name):
                        submodules.append(sub.name)
                package_summary[item.name] = {
                    "path": str(item.relative_to(root)),
                    "subcomponents": sorted(submodules)[:15],
                }

    summary_text = (
        f"Repository '{idx.repo_name}' ({idx.project_name or 'project'} v{idx.project_version or '0.1.0'}): "
        f"Layout: {idx.layout_type}. Packages: {', '.join(package_summary.keys()) or 'None'}. "
        f"Modules: {len(idx.modules)}. Tests: {', '.join(idx.test_categories) or 'None'} ({len(idx.test_files)} files). "
        f"Packaged Tasks: {len(idx.packaged_tasks)}."
    )

    return {
        "repository_name": idx.repo_name,
        "workspace_root": str(root),
        "is_git": idx.is_git,
        "git_state": {
            "remote": idx.origin_url,
            "branch": idx.active_branch,
            "head_commit": idx.head_commit,
            "is_clean": idx.is_clean,
            "modified_files": idx.modified_files_count,
            "changed_files": idx.changed_files[:20],
        },
        "metadata": {
            "name": idx.project_name,
            "version": idx.project_version,
            "description": idx.project_description,
            "entry_points": idx.entry_points,
            "dependencies": idx.dependencies,
            "optional_dependencies": idx.optional_dependencies,
        },
        "layout_type": idx.layout_type,
        "packages": package_summary,
        "modules_count": len(idx.modules),
        "top_modules": [m.to_dict() for m in sorted(idx.modules, key=lambda m: m.lines, reverse=True)[:12]],
        "test_categories": idx.test_categories,
        "test_files_count": len(idx.test_files),
        "ci_workflows": idx.ci_workflows,
        "documentation_files": idx.documentation_files,
        "packaged_tasks": idx.packaged_tasks,
        "key_directories": idx.key_directories,
        "key_files": idx.key_files,
        "summary": summary_text,
    }
