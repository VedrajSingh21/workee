"""
Safe, bounded local filesystem discovery for Workee project scanning.

Reuses `is_sensitive_path` from `task_factory.agent.repo_intelligence` to ensure
credential files and secrets are never read or exposed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set

from task_factory.agent.repo_intelligence import is_sensitive_path

DEFAULT_MAX_FILES = 5000
DEFAULT_MAX_DEPTH = 12

IGNORED_DIRS: Set[str] = {
    ".git",
    ".hg",
    ".svn",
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
    ".tox",
    ".nox",
    "node_modules",
    "build",
    "dist",
    "target",
    "coverage",
    "htmlcov",
    ".eggs",
    "site-packages",
}

MANIFEST_FILENAMES: Set[str] = {
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "requirements-dev.txt",
    "requirements-ci.txt",
    "pipfile",
    "pipfile.lock",
    "poetry.lock",
    "uv.lock",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "cargo.toml",
    "cargo.lock",
    "go.mod",
    "go.sum",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "gemfile",
    "composer.json",
}

CONFIG_FILENAMES: Set[str] = {
    ".gitignore",
    ".gitattributes",
    ".editorconfig",
    ".pre-commit-config.yaml",
    ".flake8",
    ".pylintrc",
    "mypy.ini",
    "pytest.ini",
    "tox.ini",
    "ruff.toml",
    ".ruff.toml",
    "tsconfig.json",
    "jsconfig.json",
    "dockerfile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "makefile",
    ".taskfactory.toml",
    "task_factory.toml",
}

LANGUAGE_EXTENSIONS: Dict[str, str] = {
    ".py": "Python",
    ".pyi": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".c": "C",
    ".h": "C/C++",
    ".cpp": "C++",
    ".hpp": "C++",
    ".cs": "C#",
    ".rb": "Ruby",
    ".php": "PHP",
    ".sh": "Shell",
    ".ps1": "PowerShell",
    ".sql": "SQL",
}


def resolve_scan_root(target: str | Path) -> Path:
    """
    Validate and resolve a local scan target directory.

    Raises ValueError for invalid paths/null bytes or FileNotFoundError/NotADirectoryError
    when the target does not exist or is not a directory.
    """
    raw = str(target)
    if "\x00" in raw:
        raise ValueError("Scan path contains invalid null byte.")
    candidate = Path(target).expanduser()
    if not candidate.exists():
        raise FileNotFoundError(f"Scan target does not exist: {candidate}")
    if not candidate.is_dir():
        raise NotADirectoryError(f"Scan target is not a directory: {candidate}")
    return candidate.resolve()


@dataclass
class FilesystemScanResult:
    """Raw bounded filesystem inventory produced by `FilesystemScanner`."""

    root: Path
    total_files_scanned: int = 0
    total_directories_scanned: int = 0
    top_level_directories: List[str] = field(default_factory=list)
    top_level_files: List[str] = field(default_factory=list)
    all_files: List[str] = field(default_factory=list)
    source_files_by_language: Dict[str, List[str]] = field(default_factory=dict)
    extensions_by_language: Dict[str, Set[str]] = field(default_factory=dict)
    source_directories: Set[str] = field(default_factory=set)
    test_directories: Set[str] = field(default_factory=set)
    test_files: List[str] = field(default_factory=list)
    manifest_files: List[str] = field(default_factory=list)
    config_files: List[str] = field(default_factory=list)
    documentation_files: List[str] = field(default_factory=list)
    ci_workflows: List[str] = field(default_factory=list)
    ignored_directories_skipped: Set[str] = field(default_factory=set)
    sensitive_files_redacted: List[str] = field(default_factory=list)
    symlinks_skipped: int = 0
    permission_errors: int = 0
    truncated: bool = False
    warnings: List[str] = field(default_factory=list)


def _is_ignored_dir(name: str) -> bool:
    lower = name.lower()
    return lower in IGNORED_DIRS or lower.endswith(".egg-info")


def _is_test_file(rel_posix: str, filename: str) -> bool:
    lower_rel = rel_posix.lower()
    lower_name = filename.lower()
    parts = lower_rel.split("/")
    if any(p in {"tests", "test", "__tests__"} for p in parts[:-1]):
        return True
    if lower_name.startswith("test_") and lower_name.endswith(".py"):
        return True
    if lower_name.endswith("_test.py") or lower_name.endswith("_test.go"):
        return True
    if any(lower_name.endswith(sfx) for sfx in (".test.js", ".spec.js", ".test.ts", ".spec.ts", ".test.tsx", ".spec.tsx")):
        return True
    return False


class FilesystemScanner:
    """Safely walks a local project tree without following symlinks or reading secrets."""

    def __init__(
        self,
        max_files: int = DEFAULT_MAX_FILES,
        max_depth: int = DEFAULT_MAX_DEPTH,
    ) -> None:
        self.max_files = max(1, max_files)
        self.max_depth = max(1, max_depth)

    def scan(self, root: Path) -> FilesystemScanResult:
        result = FilesystemScanResult(root=root)

        def _on_walk_error(exc: OSError) -> None:
            result.permission_errors += 1
            result.warnings.append(f"Directory traversal error: {exc.strerror or exc}")

        try:
            top_entries = sorted(root.iterdir(), key=lambda p: p.name.lower())
        except OSError as exc:
            result.permission_errors += 1
            result.warnings.append(f"Cannot list project root {root}: {exc}")
            return result

        for entry in top_entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir():
                    if not _is_ignored_dir(entry.name) and not is_sensitive_path(entry.name):
                        result.top_level_directories.append(entry.name)
                elif entry.is_file():
                    if is_sensitive_path(entry.name):
                        result.sensitive_files_redacted.append(entry.name)
                    else:
                        result.top_level_files.append(entry.name)
            except OSError as exc:
                result.permission_errors += 1
                result.warnings.append(f"Cannot inspect top-level entry '{entry.name}': {exc.strerror or exc}")

        for dirpath, dirnames, filenames in os.walk(
            root, topdown=True, followlinks=False, onerror=_on_walk_error
        ):
            cur_dir = Path(dirpath)
            rel_dir = cur_dir.relative_to(root)
            depth = 0 if rel_dir == Path(".") else len(rel_dir.parts)

            if depth > self.max_depth:
                dirnames[:] = []
                result.truncated = True
                continue

            if depth > 0:
                result.total_directories_scanned += 1

            # Prune symlinks, ignored dirs, and sensitive directories before descending
            kept_dirs: List[str] = []
            for dname in sorted(dirnames):
                sub_path = cur_dir / dname
                rel_sub = sub_path.relative_to(root).as_posix()
                try:
                    if sub_path.is_symlink():
                        result.symlinks_skipped += 1
                        continue
                except OSError as exc:
                    result.permission_errors += 1
                    result.warnings.append(f"Cannot inspect directory '{rel_sub}': {exc.strerror or exc}")
                    continue
                if _is_ignored_dir(dname):
                    result.ignored_directories_skipped.add(rel_sub)
                    continue
                if is_sensitive_path(rel_sub):
                    result.sensitive_files_redacted.append(rel_sub)
                    continue
                if depth >= self.max_depth:
                    result.truncated = True
                    continue
                kept_dirs.append(dname)
            dirnames[:] = kept_dirs

            for fname in sorted(filenames):
                if result.total_files_scanned >= self.max_files:
                    result.truncated = True
                    dirnames[:] = []
                    break

                fpath = cur_dir / fname
                rel_posix = fpath.relative_to(root).as_posix()

                try:
                    if fpath.is_symlink():
                        result.symlinks_skipped += 1
                        continue
                except OSError as exc:
                    result.permission_errors += 1
                    result.warnings.append(f"Cannot access file '{rel_posix}': {exc.strerror or exc}")
                    continue

                if is_sensitive_path(rel_posix):
                    result.sensitive_files_redacted.append(rel_posix)
                    continue

                try:
                    # Verify file metadata is accessible
                    fpath.stat()
                except OSError as exc:
                    result.permission_errors += 1
                    result.warnings.append(f"Cannot access file '{rel_posix}': {exc.strerror or exc}")
                    continue

                result.total_files_scanned += 1
                result.all_files.append(rel_posix)
                self._classify_file(result, rel_posix, fname)

        if result.truncated:
            result.warnings.append(
                f"Scan hit traversal limits (max_files={self.max_files}, max_depth={self.max_depth}); inventory may be incomplete."
            )
        if result.symlinks_skipped:
            result.warnings.append(
                f"Skipped {result.symlinks_skipped} symlink(s) for workspace safety."
            )
        if result.permission_errors:
            result.warnings.append(
                f"Encountered {result.permission_errors} permission/access error(s) during traversal."
            )
        if result.sensitive_files_redacted:
            result.warnings.append(
                f"Excluded {len(result.sensitive_files_redacted)} sensitive file/directory path(s) from content inspection."
            )

        return result

    def _classify_file(self, result: FilesystemScanResult, rel_posix: str, fname: str) -> None:
        lower_name = fname.lower()
        lower_rel = rel_posix.lower()
        parts = rel_posix.split("/")
        top_dir = parts[0] if len(parts) > 1 else ""

        if lower_rel.startswith(".github/workflows/") and lower_name.endswith((".yml", ".yaml")):
            result.ci_workflows.append(rel_posix)

        if lower_name in MANIFEST_FILENAMES or (
            lower_name.startswith("requirements") and lower_name.endswith(".txt")
        ):
            result.manifest_files.append(rel_posix)

        if lower_name in CONFIG_FILENAMES or (
            len(parts) >= 2 and parts[0].lower() in {"config", "configs"} and lower_name.endswith((".toml", ".yaml", ".yml", ".json", ".ini"))
        ):
            if rel_posix not in result.config_files:
                result.config_files.append(rel_posix)

        if lower_name.endswith((".md", ".rst", ".txt")) and (
            lower_name.startswith("readme")
            or lower_name in {"changelog.md", "contributing.md", "license", "license.md", "security.md"}
            or (len(parts) >= 2 and parts[0].lower() in {"docs", "doc"})
        ):
            if rel_posix not in result.manifest_files:
                result.documentation_files.append(rel_posix)

        is_test = _is_test_file(rel_posix, fname)
        if is_test:
            result.test_files.append(rel_posix)
            if top_dir:
                result.test_directories.add(top_dir)

        ext = Path(fname).suffix.lower()
        lang = LANGUAGE_EXTENSIONS.get(ext)
        if lang:
            result.source_files_by_language.setdefault(lang, []).append(rel_posix)
            result.extensions_by_language.setdefault(lang, set()).add(ext)
            if not is_test and top_dir and top_dir.lower() not in {"docs", "doc", "scripts"}:
                result.source_directories.add(top_dir)
