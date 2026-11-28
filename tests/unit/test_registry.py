"""
Unit tests for approved repository registry.
"""

import pytest

from task_factory.errors import RepositoryNotApprovedError
from task_factory.registry import (
    get_approved_repository,
    is_approved_repository,
    list_approved_repositories,
)


def test_approved_repositories_resolution():
    """All three approved repository IDs resolve correctly with canonical metadata."""
    click_repo = get_approved_repository("click")
    assert click_repo.id == "click"
    assert click_repo.owner == "pallets"
    assert click_repo.name == "click"
    assert click_repo.owner_name == "pallets/click"
    assert click_repo.repo_url == "https://github.com/pallets/click.git"
    assert click_repo.language == "Python"
    assert click_repo.test_ecosystem == "pytest"

    zod_repo = get_approved_repository("zod")
    assert zod_repo.id == "zod"
    assert zod_repo.owner == "colinhacks"
    assert zod_repo.name == "zod"
    assert zod_repo.owner_name == "colinhacks/zod"
    assert zod_repo.repo_url == "https://github.com/colinhacks/zod.git"
    assert zod_repo.language == "TypeScript"
    assert zod_repo.test_ecosystem == "vitest"

    jsoncpp_repo = get_approved_repository("jsoncpp")
    assert jsoncpp_repo.id == "jsoncpp"
    assert jsoncpp_repo.owner == "open-source-parsers"
    assert jsoncpp_repo.name == "jsoncpp"
    assert jsoncpp_repo.owner_name == "open-source-parsers/jsoncpp"
    assert jsoncpp_repo.repo_url == "https://github.com/open-source-parsers/jsoncpp.git"
    assert jsoncpp_repo.language == "C++"
    assert jsoncpp_repo.test_ecosystem == "CMake/CTest"


def test_case_insensitivity_and_strip():
    """Repository IDs resolve case-insensitively with stripped whitespace."""
    assert get_approved_repository("CLICK").id == "click"
    assert get_approved_repository("  zod  ").id == "zod"
    assert get_approved_repository("JsonCpp").id == "jsoncpp"


def test_unknown_repository_ids_rejected():
    """Unapproved repository IDs raise RepositoryNotApprovedError."""
    unapproved_ids = ["requests", "flask", "numpy", "unknown", "123", ""]
    for unapproved in unapproved_ids:
        with pytest.raises(RepositoryNotApprovedError):
            get_approved_repository(unapproved)
        assert not is_approved_repository(unapproved)


def test_non_string_repository_id_rejected():
    """Non-string inputs raise RepositoryNotApprovedError."""
    for invalid in [None, 123, ["click"], {"id": "click"}]:
        with pytest.raises(RepositoryNotApprovedError):
            get_approved_repository(invalid)  # type: ignore


def test_arbitrary_urls_and_paths_rejected():
    """Arbitrary Git URLs, SSH endpoints, and local paths are rejected."""
    injections = [
        "https://github.com/attacker/malicious.git",
        "git@github.com:pallets/click.git",
        "file:///tmp/repo",
        "../pallets/click",
        "C:\\Users\\workspace\\click",
        "/etc/passwd",
        "click.git",
    ]
    for injection in injections:
        with pytest.raises(RepositoryNotApprovedError) as exc_info:
            get_approved_repository(injection)
        assert "Arbitrary repository URLs or paths are not permitted" in str(exc_info.value)
        assert not is_approved_repository(injection)


def test_list_approved_repositories():
    """list_approved_repositories returns exactly the three approved definitions."""
    repos = list_approved_repositories()
    assert len(repos) == 3
    ids = {r.id for r in repos}
    assert ids == {"click", "zod", "jsoncpp"}
