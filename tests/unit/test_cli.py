"""
Unit tests for Coding Task Factory CLI.
"""

from unittest.mock import MagicMock, patch

import pytest

from task_factory.cli import main
from task_factory.errors import InvalidCommitShaError, RepositoryNotApprovedError
from task_factory.models import IntakeResult, ProvenanceRecord, RepositoryDefinition


@pytest.fixture
def mock_intake_result():
    repo = RepositoryDefinition(
        id="click",
        owner="pallets",
        name="click",
        repo_url="https://github.com/pallets/click.git",
        language="Python",
        test_ecosystem="pytest",
    )
    prov = ProvenanceRecord(
        schema_version="1.0",
        repository_id="click",
        canonical_repo_url=repo.repo_url,
        repository_owner_name="pallets/click",
        requested_commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        resolved_commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        checkout_path="workspace/intake/click",
        detached_head=True,
        intake_timestamp_utc="2026-11-28T16:00:00Z",
        git_version="git version 2.43.0",
        intake_status="SUCCESS",
    )
    return IntakeResult(
        success=True,
        repository=repo,
        commit_sha=prov.resolved_commit_sha,
        checkout_dir=MagicMock(),
        provenance=prov,
        provenance_file=MagicMock(),
    )


def test_cli_missing_arguments():
    """Missing required arguments exit with nonzero code."""
    with pytest.raises(SystemExit) as exc_info:
        main(["intake"])
    assert exc_info.value.code == 2


@patch("task_factory.cli.RepositoryIntakeService.intake")
def test_cli_intake_success(mock_intake, mock_intake_result, capsys):
    """Successful intake prints summary and exits with code 0."""
    mock_intake.return_value = mock_intake_result

    exit_code = main(["intake", "--repo", "click", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e"])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "REPOSITORY INTAKE: SUCCESS" in captured.out
    assert "pallets/click" in captured.out
    assert "934813e4d421071a1b3db3973c02fe2721359a6e" in captured.out


@patch("task_factory.cli.RepositoryIntakeService.intake")
def test_cli_intake_json_flag(mock_intake, mock_intake_result, capsys):
    """--json flag outputs structured JSON provenance."""
    mock_intake.return_value = mock_intake_result

    exit_code = main(["intake", "--repo", "click", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e", "--json"])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert '"schema_version": "1.0"' in captured.out
    assert '"repository_id": "click"' in captured.out


@patch("task_factory.cli.RepositoryIntakeService.intake", side_effect=RepositoryNotApprovedError("Repository 'unknown' is not approved"))
def test_cli_intake_unapproved_repo_error(mock_intake, capsys):
    """Unapproved repository exits with code 1 and prints error to stderr."""
    exit_code = main(["intake", "--repo", "unknown", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e"])

    assert exit_code == 1
    captured = capsys.readouterr()
    assert "ERROR: Repository 'unknown' is not approved" in captured.err


@patch("task_factory.cli.RepositoryIntakeService.intake", side_effect=InvalidCommitShaError("Invalid SHA"))
def test_cli_intake_invalid_commit_error(mock_intake, capsys):
    """Invalid commit SHA exits with code 1 and prints error to stderr."""
    exit_code = main(["intake", "--repo", "click", "--commit", "short_sha"])

    assert exit_code == 1
    captured = capsys.readouterr()
    assert "ERROR: Invalid SHA" in captured.err
