"""
Unit tests for Repository Intake Service.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from task_factory.errors import (
    CommitShaMismatchError,
    GitOperationError,
    GitTimeoutError,
    ProvenanceError,
    UnsafeCheckoutError,
    WorkspaceCollisionError,
)
from task_factory.intake import RepositoryIntakeService

TEST_SHA = "934813e4d421071a1b3db3973c02fe2721359a6e"


@pytest.fixture
def intake_service(tmp_path: Path):
    """Provides an intake service configured with a clean temporary workspace."""
    workspace = tmp_path / "workspace"
    repo_root = tmp_path / "repo_root"
    workspace.mkdir()
    repo_root.mkdir()
    return RepositoryIntakeService(base_workspace_dir=workspace, repo_root=repo_root)


@patch("task_factory.intake.clone_repository")
@patch("task_factory.intake.checkout_commit_detached")
@patch("task_factory.intake.get_head_commit_sha")
@patch("task_factory.intake.is_detached_head")
@patch("task_factory.intake.get_git_version")
def test_successful_fresh_intake(
    mock_git_ver,
    mock_detached,
    mock_head_sha,
    mock_checkout,
    mock_clone,
    intake_service: RepositoryIntakeService,
):
    """Fresh intake correctly clones, checks out detached commit, and writes provenance."""
    mock_head_sha.return_value = TEST_SHA
    mock_detached.return_value = True
    mock_git_ver.return_value = "git version 2.43.0"

    result = intake_service.intake(repo_id="click", commit_sha=TEST_SHA)

    assert result.success is True
    assert result.repository.id == "click"
    assert result.commit_sha == TEST_SHA

    # Verify clone arguments
    expected_checkout_dir = intake_service.base_workspace_dir / "click"
    mock_clone.assert_called_once_with(
        "https://github.com/pallets/click.git",
        expected_checkout_dir,
        timeout=300.0,
    )
    mock_checkout.assert_called_once_with(expected_checkout_dir, TEST_SHA, timeout=300.0)

    # Verify provenance file exists and contents
    assert result.provenance_file.is_file()
    provenance_data = json.loads(result.provenance_file.read_text(encoding="utf-8"))

    assert provenance_data["schema_version"] == "1.0"
    assert provenance_data["repository_id"] == "click"
    assert provenance_data["canonical_repo_url"] == "https://github.com/pallets/click.git"
    assert provenance_data["requested_commit_sha"] == TEST_SHA
    assert provenance_data["resolved_commit_sha"] == TEST_SHA
    assert provenance_data["detached_head"] is True
    assert provenance_data["intake_status"] == "SUCCESS"

    # Verify no personal absolute paths leaked into provenance
    assert "C:\\Users" not in provenance_data["checkout_path"]
    assert "C:/Users" not in provenance_data["checkout_path"]
    assert not Path(provenance_data["checkout_path"]).is_absolute()


@patch("task_factory.intake.is_valid_git_repository")
@patch("task_factory.intake.get_origin_url")
@patch("task_factory.intake.is_working_tree_clean")
@patch("task_factory.intake.get_head_commit_sha")
@patch("task_factory.intake.is_detached_head")
@patch("task_factory.intake.clone_repository")
@patch("task_factory.intake.fetch_origin")
@patch("task_factory.intake.checkout_commit_detached")
@patch("task_factory.intake.get_git_version")
def test_safe_deterministic_reuse_existing_checkout(
    mock_git_ver,
    mock_checkout,
    mock_fetch,
    mock_clone,
    mock_detached,
    mock_head_sha,
    mock_is_clean,
    mock_origin,
    mock_is_repo,
    intake_service: RepositoryIntakeService,
):
    """Existing valid checkout matching the requested SHA in detached HEAD is reused safely."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)

    mock_is_repo.return_value = True
    mock_origin.return_value = "https://github.com/pallets/click.git"
    mock_is_clean.return_value = True
    mock_head_sha.return_value = TEST_SHA
    mock_detached.return_value = True
    mock_git_ver.return_value = "git version 2.43.0"

    result = intake_service.intake(repo_id="click", commit_sha=TEST_SHA)

    assert result.success is True
    # Clone and fetch should NOT be called on identical existing checkout
    mock_clone.assert_not_called()
    mock_fetch.assert_not_called()
    mock_checkout.assert_not_called()


@patch("task_factory.intake.is_valid_git_repository")
@patch("task_factory.intake.get_origin_url")
@patch("task_factory.intake.is_working_tree_clean")
def test_unsafe_checkout_dirty_working_tree_matching_sha(
    mock_is_clean,
    mock_origin,
    mock_is_repo,
    intake_service: RepositoryIntakeService,
):
    """Existing checkout with uncommitted modifications on matching SHA raises UnsafeCheckoutError."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)

    mock_is_repo.return_value = True
    mock_origin.return_value = "https://github.com/pallets/click.git"
    mock_is_clean.return_value = False

    with pytest.raises(UnsafeCheckoutError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert "contains uncommitted modifications or untracked files" in str(exc_info.value)


@patch("task_factory.intake.is_valid_git_repository")
@patch("task_factory.intake.get_origin_url")
@patch("task_factory.intake.is_working_tree_clean")
def test_unsafe_checkout_dirty_working_tree_different_sha(
    mock_is_clean,
    mock_origin,
    mock_is_repo,
    intake_service: RepositoryIntakeService,
):
    """Existing checkout with uncommitted modifications on different SHA raises UnsafeCheckoutError."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)

    mock_is_repo.return_value = True
    mock_origin.return_value = "https://github.com/pallets/click.git"
    mock_is_clean.return_value = False

    with pytest.raises(UnsafeCheckoutError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha="1111111111111111111111111111111111111111")
    assert "contains uncommitted modifications or untracked files" in str(exc_info.value)


def test_workspace_root_symlink_rejected(intake_service: RepositoryIntakeService):
    """If base workspace directory is a symlink, intake refuses before Git operations."""
    def fake_is_symlink(self):
        return self == intake_service.base_workspace_dir

    with patch("pathlib.Path.is_symlink", fake_is_symlink):
        with pytest.raises(WorkspaceCollisionError) as exc_info:
            intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
        assert "Base workspace directory" in str(exc_info.value)
        assert "is a symbolic link" in str(exc_info.value)


def test_intermediate_directory_symlink_rejected(tmp_path: Path):
    """If an intermediate directory in the workspace hierarchy is a symlink, intake refuses."""
    repo_root = tmp_path / "repo_root"
    base_ws = repo_root / "workspace" / "intake"
    intermediate_dir = repo_root / "workspace"
    service = RepositoryIntakeService(base_workspace_dir=base_ws, repo_root=repo_root)

    def fake_is_symlink(self):
        return self == intermediate_dir

    with patch("pathlib.Path.is_symlink", fake_is_symlink):
        with pytest.raises(WorkspaceCollisionError) as exc_info:
            service.intake(repo_id="click", commit_sha=TEST_SHA)
        assert "is a symbolic link" in str(exc_info.value)


def test_final_checkout_directory_symlink_rejected(intake_service: RepositoryIntakeService):
    """If the final checkout directory is a symlink, intake refuses before Git operations."""
    checkout_dir = intake_service.base_workspace_dir / "click"

    def fake_is_symlink(self):
        return self == checkout_dir

    with patch("pathlib.Path.is_symlink", fake_is_symlink):
        with pytest.raises(WorkspaceCollisionError) as exc_info:
            intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
        assert "Checkout directory" in str(exc_info.value)
        assert "is a symbolic link" in str(exc_info.value)


def test_path_resolves_outside_workspace_rejected(intake_service: RepositoryIntakeService):
    """If a checkout path resolves outside designated workspace root, intake refuses."""
    with patch("task_factory.intake.get_approved_repository") as mock_get_repo:
        from task_factory.models import RepositoryDefinition
        mock_get_repo.return_value = RepositoryDefinition(
            id="../../escaped_repo",
            owner="attacker",
            name="escaped",
            repo_url="https://github.com/attacker/escaped.git",
            language="Python",
            test_ecosystem="pytest",
        )
        with pytest.raises(WorkspaceCollisionError) as exc_info:
            intake_service.intake(repo_id="../../escaped_repo", commit_sha=TEST_SHA)
        assert "escapes base workspace directory" in str(exc_info.value)


@patch("task_factory.intake.clone_repository")
@patch("task_factory.intake.checkout_commit_detached")
@patch("task_factory.intake.get_head_commit_sha")
@patch("task_factory.intake.is_detached_head")
@patch("task_factory.intake.get_git_version")
def test_normal_valid_workspace_path_succeeds(
    mock_git_ver,
    mock_detached,
    mock_head_sha,
    mock_checkout,
    mock_clone,
    intake_service: RepositoryIntakeService,
):
    """Normal valid workspace paths pass all containment checks and succeed."""
    mock_head_sha.return_value = TEST_SHA
    mock_detached.return_value = True
    mock_git_ver.return_value = "git version 2.43.0"

    result = intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert result.success is True
    assert result.checkout_dir == intake_service.base_workspace_dir / "click"


@patch("task_factory.intake.is_valid_git_repository")
@patch("task_factory.intake.get_origin_url")
@patch("task_factory.intake.is_working_tree_clean")
@patch("task_factory.intake.get_head_commit_sha")
@patch("task_factory.intake.is_detached_head")
@patch("task_factory.intake.get_git_version")
def test_valid_existing_provenance_reused_without_overwrite(
    mock_git_ver,
    mock_detached,
    mock_head_sha,
    mock_is_clean,
    mock_origin,
    mock_is_repo,
    intake_service: RepositoryIntakeService,
):
    """A valid, previously generated provenance file matching the checkout is reused and not overwritten."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)
    prov_file = checkout_dir / "provenance.json"

    rel_path = "workspace/intake/click"
    valid_prov_content = json.dumps({
        "schema_version": "1.0",
        "repository_id": "click",
        "canonical_repo_url": "https://github.com/pallets/click.git",
        "repository_owner_name": "pallets/click",
        "requested_commit_sha": TEST_SHA,
        "resolved_commit_sha": TEST_SHA,
        "checkout_path": rel_path,
        "detached_head": True,
        "intake_timestamp_utc": "2026-11-28T12:00:00Z",
        "git_version": "git version 2.43.0",
        "intake_status": "SUCCESS",
    }, indent=2)
    prov_file.write_text(valid_prov_content, encoding="utf-8")

    mock_is_repo.return_value = True
    mock_origin.return_value = "https://github.com/pallets/click.git"
    mock_is_clean.return_value = True
    mock_head_sha.return_value = TEST_SHA
    mock_detached.return_value = True

    with patch.object(intake_service, "_write_provenance_atomic") as mock_write:
        result = intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
        assert result.success is True
        assert result.provenance.requested_commit_sha == TEST_SHA
        assert result.provenance.intake_timestamp_utc == "2026-11-28T12:00:00Z"
        # Atomic write must NOT be called when reusing valid provenance
        mock_write.assert_not_called()


@patch("task_factory.intake.is_valid_git_repository")
@patch("task_factory.intake.get_origin_url")
@patch("task_factory.intake.is_working_tree_clean")
@patch("task_factory.intake.get_head_commit_sha")
@patch("task_factory.intake.is_detached_head")
def test_modified_provenance_fails_closed(
    mock_detached,
    mock_head_sha,
    mock_is_clean,
    mock_origin,
    mock_is_repo,
    intake_service: RepositoryIntakeService,
):
    """User-modified provenance file fails closed with ProvenanceError and is never overwritten."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)
    prov_file = checkout_dir / "provenance.json"

    modified_content = json.dumps({
        "schema_version": "1.0",
        "repository_id": "click",
        "canonical_repo_url": "https://github.com/pallets/click.git",
        "repository_owner_name": "pallets/click",
        "requested_commit_sha": "0000000000000000000000000000000000000000",
        "resolved_commit_sha": TEST_SHA,
        "checkout_path": "workspace/intake/click",
        "detached_head": True,
        "intake_timestamp_utc": "2026-11-28T12:00:00Z",
        "git_version": "git version 2.43.0",
        "intake_status": "SUCCESS",
    })
    prov_file.write_text(modified_content, encoding="utf-8")

    mock_is_repo.return_value = True
    mock_origin.return_value = "https://github.com/pallets/click.git"
    mock_is_clean.return_value = True
    mock_head_sha.return_value = TEST_SHA
    mock_detached.return_value = True

    with pytest.raises(ProvenanceError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert "does not match expected checkout identity" in str(exc_info.value)
    # File content preserved untouched
    assert prov_file.read_text(encoding="utf-8") == modified_content


@patch("task_factory.intake.is_valid_git_repository")
@patch("task_factory.intake.get_origin_url")
@patch("task_factory.intake.is_working_tree_clean")
@patch("task_factory.intake.get_head_commit_sha")
@patch("task_factory.intake.is_detached_head")
def test_malformed_provenance_fails_closed(
    mock_detached,
    mock_head_sha,
    mock_is_clean,
    mock_origin,
    mock_is_repo,
    intake_service: RepositoryIntakeService,
):
    """Malformed provenance JSON fails closed with ProvenanceError."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)
    prov_file = checkout_dir / "provenance.json"
    prov_file.write_text('{"invalid_json": [incomplete...', encoding="utf-8")

    mock_is_repo.return_value = True
    mock_origin.return_value = "https://github.com/pallets/click.git"
    mock_is_clean.return_value = True
    mock_head_sha.return_value = TEST_SHA
    mock_detached.return_value = True

    with pytest.raises(ProvenanceError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert "is malformed JSON" in str(exc_info.value)


@patch("task_factory.intake.is_valid_git_repository")
@patch("task_factory.intake.get_origin_url")
@patch("task_factory.intake.is_working_tree_clean")
@patch("task_factory.intake.get_head_commit_sha")
@patch("task_factory.intake.is_detached_head")
def test_unexpected_structure_provenance_fails_closed(
    mock_detached,
    mock_head_sha,
    mock_is_clean,
    mock_origin,
    mock_is_repo,
    intake_service: RepositoryIntakeService,
):
    """Provenance file with unexpected structure (array, missing fields) fails closed."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)
    prov_file = checkout_dir / "provenance.json"
    prov_file.write_text("[1, 2, 3]", encoding="utf-8")

    mock_is_repo.return_value = True
    mock_origin.return_value = "https://github.com/pallets/click.git"
    mock_is_clean.return_value = True
    mock_head_sha.return_value = TEST_SHA
    mock_detached.return_value = True

    with pytest.raises(ProvenanceError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert "does not contain a JSON object" in str(exc_info.value)




@patch("task_factory.intake.is_valid_git_repository")
def test_workspace_collision_non_git_directory(
    mock_is_repo,
    intake_service: RepositoryIntakeService,
):
    """Target directory that is not a valid git repository raises WorkspaceCollisionError."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)
    mock_is_repo.return_value = False

    with pytest.raises(WorkspaceCollisionError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert "not a valid Git repository" in str(exc_info.value)


@patch("task_factory.intake.is_valid_git_repository")
@patch("task_factory.intake.get_origin_url")
def test_workspace_collision_unrelated_repo(
    mock_origin,
    mock_is_repo,
    intake_service: RepositoryIntakeService,
):
    """Existing checkout with mismatched origin URL raises WorkspaceCollisionError."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)
    mock_is_repo.return_value = True
    mock_origin.return_value = "https://github.com/attacker/malicious.git"

    with pytest.raises(WorkspaceCollisionError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert "unrelated repository" in str(exc_info.value)


@patch("task_factory.intake.clone_repository")
@patch("task_factory.intake.checkout_commit_detached")
@patch("task_factory.intake.get_head_commit_sha")
def test_commit_sha_mismatch_rejected(
    mock_head_sha,
    mock_checkout,
    mock_clone,
    intake_service: RepositoryIntakeService,
):
    """If resolved HEAD SHA differs from requested SHA, fail closed with CommitShaMismatchError."""
    different_sha = "1111111111111111111111111111111111111111"
    mock_head_sha.return_value = different_sha

    with pytest.raises(CommitShaMismatchError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert "does not match requested SHA" in str(exc_info.value)


@patch("task_factory.intake.clone_repository")
@patch("task_factory.intake.checkout_commit_detached")
@patch("task_factory.intake.get_head_commit_sha")
@patch("task_factory.intake.is_detached_head")
def test_non_detached_head_rejected(
    mock_detached,
    mock_head_sha,
    mock_checkout,
    mock_clone,
    intake_service: RepositoryIntakeService,
):
    """If checkout is on a branch rather than detached HEAD, fail closed."""
    mock_head_sha.return_value = TEST_SHA
    mock_detached.return_value = False

    with pytest.raises(CommitShaMismatchError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert "not in a detached HEAD state" in str(exc_info.value)


@patch("task_factory.intake.clone_repository", side_effect=GitOperationError(["git", "clone"], 128, "fatal: repository not found"))
def test_git_operation_error_handled(
    mock_clone,
    intake_service: RepositoryIntakeService,
):
    """Git execution failures propagate cleanly as GitOperationError."""
    with pytest.raises(GitOperationError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert exc_info.value.returncode == 128


@patch("task_factory.intake.clone_repository", side_effect=GitTimeoutError(["git", "clone"], 300.0))
def test_git_timeout_error_handled(
    mock_clone,
    intake_service: RepositoryIntakeService,
):
    """Git execution timeouts propagate cleanly as GitTimeoutError."""
    with pytest.raises(GitTimeoutError) as exc_info:
        intake_service.intake(repo_id="click", commit_sha=TEST_SHA)
    assert exc_info.value.timeout == 300.0


def test_provenance_atomic_write_error_handling(intake_service: RepositoryIntakeService, tmp_path: Path):
    """Atomic provenance writer cleans up tmp file and raises ProvenanceError on failure."""
    target_file = tmp_path / "provenance.json"
    dummy_prov = MagicMock()
    dummy_prov.to_json.return_value = '{"test": true}'

    with patch("os.replace", side_effect=OSError("Disk full")):
        with pytest.raises(ProvenanceError) as exc_info:
            intake_service._write_provenance_atomic(target_file, dummy_prov)
        assert "Failed to atomically write provenance file" in str(exc_info.value)

    # Ensure no leftover temporary files in target directory
    tmp_files = list(tmp_path.glob(".tmp_*"))
    assert len(tmp_files) == 0


def test_validate_checkout_provenance_missing_checkout_dir(intake_service: RepositoryIntakeService):
    """validate_checkout_provenance raises WorkspaceCollisionError if checkout dir does not exist."""
    nonexistent = intake_service.base_workspace_dir / "nonexistent"
    with pytest.raises(WorkspaceCollisionError) as exc_info:
        intake_service.validate_checkout_provenance("click", TEST_SHA, checkout_dir=nonexistent)
    assert "Checkout directory does not exist" in str(exc_info.value)


@patch("task_factory.intake.is_valid_git_repository", return_value=True)
@patch("task_factory.intake.get_origin_url", return_value="https://github.com/pallets/click.git")
@patch("task_factory.intake.is_working_tree_clean", return_value=False)
def test_validate_checkout_provenance_dirty_tree(mock_clean, mock_origin, mock_repo, intake_service: RepositoryIntakeService):
    """validate_checkout_provenance rejects dirty working tree."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)
    with pytest.raises(UnsafeCheckoutError) as exc_info:
        intake_service.validate_checkout_provenance("click", TEST_SHA, checkout_dir=checkout_dir)
    assert "contains uncommitted modifications" in str(exc_info.value)


@patch("task_factory.intake.is_valid_git_repository", return_value=True)
@patch("task_factory.intake.get_origin_url", return_value="https://github.com/pallets/click.git")
@patch("task_factory.intake.is_working_tree_clean", return_value=True)
@patch("task_factory.intake.get_head_commit_sha", return_value=TEST_SHA)
@patch("task_factory.intake.is_detached_head", return_value=True)
def test_validate_checkout_provenance_missing_prov_file(mock_detached, mock_sha, mock_clean, mock_origin, mock_repo, intake_service: RepositoryIntakeService):
    """validate_checkout_provenance rejects checkout missing provenance.json."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)
    with pytest.raises(ProvenanceError) as exc_info:
        intake_service.validate_checkout_provenance("click", TEST_SHA, checkout_dir=checkout_dir)
    assert "Provenance file missing at" in str(exc_info.value)


@patch("task_factory.intake.is_valid_git_repository", return_value=True)
@patch("task_factory.intake.get_origin_url", return_value="https://github.com/pallets/click.git")
@patch("task_factory.intake.is_working_tree_clean", return_value=True)
@patch("task_factory.intake.get_head_commit_sha", return_value=TEST_SHA)
@patch("task_factory.intake.is_detached_head", return_value=True)
def test_validate_checkout_provenance_mismatched_prov_sha(mock_detached, mock_sha, mock_clean, mock_origin, mock_repo, intake_service: RepositoryIntakeService):
    """validate_checkout_provenance rejects checkout with mismatched provenance SHA."""
    checkout_dir = intake_service.base_workspace_dir / "click"
    checkout_dir.mkdir(parents=True)
    prov_file = checkout_dir / "provenance.json"
    prov_file.write_text(json.dumps({
        "schema_version": "1.0",
        "repository_id": "click",
        "canonical_repo_url": "https://github.com/pallets/click.git",
        "repository_owner_name": "pallets/click",
        "requested_commit_sha": TEST_SHA,
        "resolved_commit_sha": "a" * 40,
        "checkout_path": "workspace/intake/click",
        "detached_head": True,
        "intake_timestamp_utc": "2026-11-28T16:00:00Z",
        "git_version": "git version 2.43.0",
        "intake_status": "SUCCESS",
    }), encoding="utf-8")
    with pytest.raises(ProvenanceError) as exc_info:
        intake_service.validate_checkout_provenance("click", TEST_SHA, checkout_dir=checkout_dir)
    assert "does not match expected checkout identity" in str(exc_info.value)
