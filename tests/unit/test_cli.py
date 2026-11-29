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


def test_cli_missing_arguments(capsys):
    """Missing commit for unpinned repo exits with nonzero code."""
    exit_code = main(["intake", "--repo", "zod"])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "No commit specified and no pinned commit found" in captured.err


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


def test_cli_generate_specs_missing_arguments(capsys):
    """Missing commit for unpinned repo in generate-specs exits with code 1."""
    exit_code = main(["generate-specs", "--repo", "zod"])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "No commit specified and no pinned commit found" in captured.err


def test_cli_generate_specs_unsupported_repo_error(capsys):
    """Generate-specs on unsupported repository exits with code 1."""
    exit_code = main(["generate-specs", "--repo", "zod", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e"])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Specification generator for repository 'zod' (TypeScript) is not yet implemented" in captured.err


def test_cli_generate_specs_invalid_commit_error(capsys):
    """Generate-specs with invalid commit exits with code 1."""
    exit_code = main(["generate-specs", "--repo", "click", "--commit", "not_a_valid_sha"])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "ERROR: Commit SHA must be exactly 40 hexadecimal characters" in captured.err


@patch("task_factory.cli.write_task_specification_report_atomic")
@patch("task_factory.cli.TaskSpecificationEngine.generate_from_report")
def test_cli_generate_specs_success(mock_generate, mock_write, capsys):
    """Successful generate-specs prints summary and exits with code 0."""
    from task_factory.specification.models import TaskSpecificationReport
    mock_report = TaskSpecificationReport(
        report_schema_version="1.0",
        specification_engine_version="0.1.0",
        repository_id="click",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        total_opportunities_evaluated=7,
        specifications_generated_count=1,
        specifications=[],
        distinctness_summary={"DISTINCT": 1},
        rejected_or_blocked_opportunities=[],
        review_summary={"total_specifications": 1},
    )
    mock_generate.return_value = mock_report

    exit_code = main(["generate-specs", "--repo", "click", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e"])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "TASK SPECIFICATION GENERATION: SUCCESS" in captured.out
    assert "Specs Generated:     1" in captured.out


@patch("task_factory.cli.write_task_specification_report_atomic")
@patch("task_factory.cli.TaskSpecificationEngine.generate_from_report")
def test_cli_generate_specs_json_flag(mock_generate, mock_write, capsys):
    """--json flag prints serialized JSON report to stdout."""
    from task_factory.specification.models import TaskSpecificationReport
    mock_report = TaskSpecificationReport(
        report_schema_version="1.0",
        specification_engine_version="0.1.0",
        repository_id="click",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        total_opportunities_evaluated=7,
        specifications_generated_count=1,
        specifications=[],
        distinctness_summary={"DISTINCT": 1},
        rejected_or_blocked_opportunities=[],
        review_summary={"total_specifications": 1},
    )
    mock_generate.return_value = mock_report

    exit_code = main(["generate-specs", "--repo", "click", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e", "--json"])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert '"report_schema_version": "1.0"' in captured.out
    assert '"repository_id": "click"' in captured.out


def test_cli_generate_solutions_missing_arguments(capsys):
    """Missing commit for unpinned repo in generate-solutions exits with code 1."""
    exit_code = main(["generate-solutions", "--repo", "zod"])
    assert exit_code == 1


def test_cli_generate_solutions_unsupported_repo_error(capsys):
    """Generate-solutions on unsupported repository exits with code 1."""
    exit_code = main(["generate-solutions", "--repo", "zod", "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e"])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Solution generator for repository 'zod' (TypeScript) is not yet implemented" in captured.err


def test_cli_generate_solutions_invalid_commit_error(capsys):
    """Generate-solutions with invalid commit exits with code 1."""
    exit_code = main(["generate-solutions", "--repo", "click", "--commit", "invalid_sha"])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "ERROR: Commit SHA must be exactly 40 hexadecimal characters" in captured.err


def test_cli_generate_solutions_missing_spec_report_error(capsys, tmp_path):
    """Generate-solutions with nonexistent spec path exits with code 1."""
    fake_path = tmp_path / "nonexistent_specs.json"
    exit_code = main([
        "generate-solutions",
        "--repo", "click",
        "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
        "--spec-path", str(fake_path),
    ])
    assert exit_code == 1
    captured = capsys.readouterr()
    assert "Task specification report not found at" in captured.err


@patch("task_factory.cli.write_solution_report_atomic")
@patch("task_factory.cli.write_solution_bundle_atomic")
@patch("task_factory.cli.ReferenceSolutionEngine.generate_solutions")
def test_cli_generate_solutions_success(mock_generate, mock_bundle, mock_report_write, capsys, tmp_path):
    """Successful generate-solutions prints summary and exits with code 0."""
    from task_factory.solutions.models import (
        PatchApplicationResult,
        PatchApplicationStatus,
        SolutionMetadata,
        SolutionReport,
        SolutionStatus,
        SolutionValidationResult,
    )

    spec_file = tmp_path / "task_specs.json"
    spec_file.write_text('{"repository_id": "click", "commit_sha": "934813e4d421071a1b3db3973c02fe2721359a6e", "specifications": []}', encoding="utf-8")

    mock_report = SolutionReport(
        report_schema_version="1.0",
        engine_version="0.1.0",
        repository_id="click",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        total_specifications_evaluated=1,
        solutions_generated_count=1,
        solutions_validated_count=1,
        solutions=[
            SolutionMetadata(
                task_id="task-01",
                source_opportunity_id="HYP_TEST",
                repository="click",
                base_commit="934813e4d421071a1b3db3973c02fe2721359a6e",
                specification_fingerprint="01",
                adapter_name="test_adapter",
                adapter_version="0.1.0",
                generator_version="0.1.0",
                status=SolutionStatus.VALIDATED.value,
                title="Title 1",
                summary="Summary 1",
                modified_files_expected=["src/click/core.py"],
                modified_files_actual=["src/click/core.py"],
                patch_checksum_sha256="b" * 64,
                patch_size_bytes=200,
                patch_line_count=20,
            )
        ],
        validation_results=[
            SolutionValidationResult(
                task_id="task-01",
                valid=True,
                validation_status="VALIDATED",
                patch_application=PatchApplicationResult(
                    status=PatchApplicationStatus.APPLIED_CLEANLY.value,
                    target_commit="934813e4d421071a1b3db3973c02fe2721359a6e",
                    applied_cleanly=True,
                    exit_code=0,
                    modified_files_actual=["src/click/core.py"],
                ),
                checksum_verified=True,
                allowed_files_verified=True,
                whitespace_verified=True,
            )
        ],
        summary={"total": 1, "validated": 1, "failed": 0},
    )
    mock_generate.return_value = (mock_report, {"task-01": "diff --git..."})

    exit_code = main([
        "generate-solutions",
        "--repo", "click",
        "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
        "--spec-path", str(spec_file),
    ])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "REFERENCE SOLUTION GENERATION: SUCCESS" in captured.out
    assert "Solutions Generated: 1" in captured.out
    assert "Validated Cleanly:   1" in captured.out


@patch("task_factory.cli.write_solution_report_atomic")
@patch("task_factory.cli.write_solution_bundle_atomic")
@patch("task_factory.cli.ReferenceSolutionEngine.generate_solutions")
def test_cli_generate_solutions_json_flag(mock_generate, mock_bundle, mock_report_write, capsys, tmp_path):
    """--json flag prints serialized JSON report to stdout."""
    from task_factory.solutions.models import SolutionReport

    spec_file = tmp_path / "task_specs.json"
    spec_file.write_text('{"repository_id": "click", "commit_sha": "934813e4d421071a1b3db3973c02fe2721359a6e", "specifications": []}', encoding="utf-8")

    mock_report = SolutionReport(
        report_schema_version="1.0",
        engine_version="0.1.0",
        repository_id="click",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        total_specifications_evaluated=0,
        solutions_generated_count=0,
        solutions_validated_count=0,
        solutions=[],
        validation_results=[],
        summary={},
    )
    mock_generate.return_value = (mock_report, {})

    exit_code = main([
        "generate-solutions",
        "--repo", "click",
        "--commit", "934813e4d421071a1b3db3973c02fe2721359a6e",
        "--spec-path", str(spec_file),
        "--json",
    ])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert '"report_schema_version": "1.0"' in captured.out
    assert '"repository_id": "click"' in captured.out
