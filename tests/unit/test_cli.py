"""
Unit tests for Coding Task Factory CLI.
"""

import json
from unittest.mock import MagicMock, patch

import pytest

from task_factory.cli import main
from task_factory.errors import InvalidCommitShaError, RepositoryNotApprovedError, TaskFactoryError
from task_factory.models import IntakeResult, ProvenanceRecord, RepositoryDefinition
from task_factory.analyzers.models import AnalysisResult, RepositoryInventory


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


@pytest.fixture
def mock_analysis_result():
    repo = RepositoryInventory(
        repository_id="click",
        canonical_repo_url="https://github.com/pallets/click.git",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        language="python",
        python_version_support=">=3.7",
        source_directories=["src/click"],
        test_directories=["tests"],
        test_configuration={"framework": "pytest"},
    )
    return AnalysisResult(
        schema_version="1.0",
        analyzer_name="click_ast_analyzer",
        analyzer_version="1.0.0",
        analysis_timestamp_utc="2026-11-28T16:00:00Z",
        repository=repo,
        modules=[],
        public_api_symbols=["click.Option"] * 72,
        extension_points=[],
        warnings=[],
        errors=[],
        summary={
            "total_modules": 16,
            "total_classes": 66,
            "total_functions_and_methods": 470,
            "public_symbols_count": 72,
            "extension_points_count": 7,
            "total_test_files": 12,
        },
    )


@patch("task_factory.cli.write_analysis_result_atomic")
@patch("task_factory.cli.ClickAnalyzer.analyze")
@patch("task_factory.cli.RepositoryIntakeService.validate_checkout_provenance")
def test_cli_analyze_success(mock_validate_prov, mock_analyze, mock_write, mock_analysis_result, capsys):
    """Successful analyze prints summary and exits with code 0."""
    mock_analyze.return_value = mock_analysis_result
    mock_prov = MagicMock()
    mock_prov.resolved_commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
    mock_validate_prov.return_value = mock_prov

    exit_code = main(["analyze", "--repo", "click", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e"])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "REPOSITORY ANALYSIS: SUCCESS" in captured.out
    assert "Total Modules:       16" in captured.out
    assert "Public API Symbols:  72" in captured.out


@patch("task_factory.cli.write_analysis_result_atomic")
@patch("task_factory.cli.ClickAnalyzer.analyze")
@patch("task_factory.cli.RepositoryIntakeService.validate_checkout_provenance")
def test_cli_analyze_json_flag(mock_validate_prov, mock_analyze, mock_write, mock_analysis_result, capsys):
    """Analyze with --json outputs valid JSON string."""
    mock_analyze.return_value = mock_analysis_result
    mock_prov = MagicMock()
    mock_prov.resolved_commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
    mock_validate_prov.return_value = mock_prov

    exit_code = main(["analyze", "--repo", "click", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e", "--json"])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert '"analyzer_version": "1.0.0"' in captured.out
    assert '"public_symbols_count": 72' in captured.out


def test_cli_analyze_unsupported_repo_error(capsys):
    """Analyze on unsupported repo prints error and exits with code 1."""
    exit_code = main(["analyze", "--repo", "zod", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e"])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Analyzer for repository 'zod' (TypeScript) is not yet implemented" in captured.err


def test_cli_analyze_missing_checkout_error(capsys, tmp_path):
    """Analyze with missing checkout directory prints error and exits with code 1."""
    exit_code = main([
        "analyze",
        "--repo", "click",
        "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
        "--workspace", str(tmp_path / "nonexistent"),
    ])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Checkout directory does not exist" in captured.err


@patch("task_factory.cli.write_discovery_report_atomic")
@patch("task_factory.cli.DiscoveryEngine.discover")
@patch("task_factory.cli.ClickAnalyzer.analyze")
@patch("task_factory.cli.RepositoryIntakeService.validate_checkout_provenance")
def test_cli_discover_success(mock_validate_prov, mock_analyze, mock_discover, mock_write, capsys):
    """Successful discover prints summary and exits with code 0."""
    from task_factory.discovery.models import DiscoveryReport, FeatureOpportunity, OpportunityStatus, NoveltyVerdict, ScoreBreakdown
    mock_prov = MagicMock()
    mock_prov.resolved_commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
    mock_validate_prov.return_value = mock_prov

    opp = FeatureOpportunity(
        opportunity_id="HYP_OPTION_DEPENDENT",
        title="Declarative Dependent Options",
        capability_category="OPTION_VALIDATION",
        target_api="click.Option",
        status=OpportunityStatus.ACCEPTED,
        novelty_verdict=NoveltyVerdict.CLEARLY_ABSENT,
        score=ScoreBreakdown(25, 20, 20, 15, 10, 10, "exp"),
        expected_user_behavior="requires=['opt']",
        why_valuable="valuable",
        source_evidence=[],
        test_evidence=[],
    )
    mock_report = DiscoveryReport(
        schema_version="1.0",
        discovery_engine_version="0.1.0",
        discovery_timestamp_utc="2026-11-28T16:00:00Z",
        repository_id="click",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        total_signals_extracted=10,
        total_hypotheses_evaluated=1,
        counts_by_status={"ACCEPTED": 1, "REJECTED": 0},
        opportunities=[opp],
    )
    mock_discover.return_value = mock_report

    exit_code = main(["discover", "--repo", "click", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e"])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "FEATURE OPPORTUNITY DISCOVERY: SUCCESS" in captured.out
    assert "Accepted:            1" in captured.out
    assert "[HYP_OPTION_DEPENDENT]" in captured.out


def test_cli_discover_unsupported_repo_error(capsys):
    """Discover on unsupported repo prints error and exits with code 1."""
    exit_code = main(["discover", "--repo", "zod", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e"])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Discovery engine for repository 'zod' (TypeScript) is not yet implemented" in captured.err


def test_cli_discover_invalid_commit_error(capsys):
    """Discover with invalid commit SHA prints error and exits with code 1."""
    exit_code = main(["discover", "--repo", "click", "--commit", "short_sha"])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "ERROR: Commit SHA must be exactly 40 hexadecimal characters" in captured.err
