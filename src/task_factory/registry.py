"""
Approved target repository registry for Coding Task Factory.
"""

from __future__ import annotations

from task_factory.errors import RepositoryNotApprovedError
from task_factory.models import RepositoryDefinition

# Centralized, immutable specification of approved target repositories
_APPROVED_REPOSITORIES: dict[str, RepositoryDefinition] = {
    "click": RepositoryDefinition(
        id="click",
        owner="pallets",
        name="click",
        repo_url="https://github.com/pallets/click.git",
        language="Python",
        test_ecosystem="pytest",
    ),
    "zod": RepositoryDefinition(
        id="zod",
        owner="colinhacks",
        name="zod",
        repo_url="https://github.com/colinhacks/zod.git",
        language="TypeScript",
        test_ecosystem="vitest",
    ),
    "jsoncpp": RepositoryDefinition(
        id="jsoncpp",
        owner="open-source-parsers",
        name="jsoncpp",
        repo_url="https://github.com/open-source-parsers/jsoncpp.git",
        language="C++",
        test_ecosystem="CMake/CTest",
    ),
}


def get_approved_repository(repo_id: str) -> RepositoryDefinition:
    """
    Resolves the canonical metadata for an approved repository ID.

    Rejects:
    - Unknown or unapproved repository IDs
    - Arbitrary Git URLs, SSH strings, or local directory paths

    Raises RepositoryNotApprovedError on any unapproved identifier.
    """
    if not isinstance(repo_id, str):
        raise RepositoryNotApprovedError(
            f"Repository ID must be a string, got {type(repo_id).__name__}"
        )

    normalized_id = repo_id.strip().lower()

    # Reject attempt to pass an arbitrary URL or path instead of an approved ID
    if any(sep in repo_id for sep in ("://", "/", "\\", "@", ".git")):
        raise RepositoryNotApprovedError(
            f"Arbitrary repository URLs or paths are not permitted: {repo_id!r}. "
            f"Use one of the approved repository IDs: {sorted(_APPROVED_REPOSITORIES.keys())}"
        )

    if normalized_id not in _APPROVED_REPOSITORIES:
        raise RepositoryNotApprovedError(
            f"Repository '{repo_id}' is not in the approved repository registry. "
            f"Approved IDs: {sorted(_APPROVED_REPOSITORIES.keys())}"
        )

    return _APPROVED_REPOSITORIES[normalized_id]


def is_approved_repository(repo_id: str) -> bool:
    """Returns True if repo_id matches an approved repository definition."""
    try:
        get_approved_repository(repo_id)
        return True
    except RepositoryNotApprovedError:
        return False


def list_approved_repositories() -> list[RepositoryDefinition]:
    """Returns a list of all registered approved repositories."""
    return list(_APPROVED_REPOSITORIES.values())


import posixpath
import re
from pathlib import PurePosixPath
from typing import Tuple

APPROVED_REPOSITORIES = _APPROVED_REPOSITORIES

_REPO_ALLOWED_SOURCE_PATTERNS: dict[str, re.Pattern[str]] = {
    "click": re.compile(r"^src/click/.+\.py$"),
    "zod": re.compile(r"^packages/zod/src/.+\.ts$"),
    "jsoncpp": re.compile(r"^(?:src|include)/.+\.(?:cpp|h|hpp)$"),
}

_FORBIDDEN_BASENAMES = {
    "conftest.py",
    "sitecustomize.py",
    "usercustomize.py",
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "task.toml",
}


def get_repo_allowed_source_globs(repo_id: str) -> Tuple[str, ...]:
    """Returns canonical source-only globs permitted for candidate patches on an approved repo."""
    repo = get_approved_repository(repo_id)
    if repo.id == "click":
        return ("src/click/**/*.py",)
    if repo.id == "zod":
        return ("packages/zod/src/**/*.ts",)
    if repo.id == "jsoncpp":
        return ("src/**/*.cpp", "include/**/*.h", "include/**/*.hpp")
    raise RepositoryNotApprovedError(f"No source allowlist configured for repository '{repo.id}'.")


def is_path_in_source_allowlist(rel_path: str, repo_id: str) -> bool:
    """Strictly validates that a relative POSIX path targets only approved production source files."""
    if not isinstance(rel_path, str) or not rel_path or "\x00" in rel_path:
        return False
    if "\\" in rel_path or rel_path.startswith("/") or ":" in rel_path:
        return False
    normalized = posixpath.normpath(rel_path)
    if normalized != rel_path or normalized in (".", "..") or normalized.startswith("../"):
        return False
    parts = PurePosixPath(normalized).parts
    if not parts:
        return False
    if any(
        part in ("", ".", "..", ".git", "__pycache__")
        or part.startswith(".")
        or part.endswith(".egg-info")
        for part in parts
    ):
        return False
    if "tests" in parts or "solution" in parts or "environment" in parts:
        return False
    filename = parts[-1]
    if filename in _FORBIDDEN_BASENAMES or filename.endswith(".pth"):
        return False
    if filename.startswith("test_") or filename.endswith("_test.py"):
        return False

    repo = get_approved_repository(repo_id)
    pattern = _REPO_ALLOWED_SOURCE_PATTERNS.get(repo.id)
    return bool(pattern and pattern.match(normalized))
