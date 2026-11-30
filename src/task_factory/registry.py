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


APPROVED_REPOSITORIES = _APPROVED_REPOSITORIES
