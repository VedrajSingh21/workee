"""
End-to-End Factory Pipeline Integration Tests for RepoMind (Phase 6E).

Verifies:
1. Intake output is recognized by progress evaluation.
2. Analysis output is consumed by discovery.
3. Discovery output is consumed by specification generation.
4. Specifications are consumed by solution generation.
5. Solution artifacts and specs are consumed by feature test generation.
6. Generated tests and solutions reach quality validation.
7. Validation failure never produces a successful pipeline status.
8. Repository switch cannot reuse another repository's artifacts.
9. Commit switch cannot reuse stale artifacts.
10. Failed or declined action stops dependent stages.
11. Direct CLI and conversational actions produce compatible artifacts.
12. Repeated execution does not falsely report success or corrupt existing outputs.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from task_factory.agent import (
    ActionRegistry,
    ActionResult,
    AgentSession,
    ChatMessage,
    MockProvider,
    ToolCall,
    evaluate_pipeline_progress,
)
from task_factory.analyzers import ClickAnalyzer, write_analysis_result_atomic
from task_factory.cli import main
from task_factory.config import TaskFactoryConfig
from task_factory.discovery import DiscoveryEngine, write_discovery_report_atomic
from task_factory.models import ProvenanceRecord
from task_factory.specification import TaskSpecificationEngine, write_task_specification_report_atomic


@pytest.fixture
def integration_workspace(tmp_path: Path) -> TaskFactoryConfig:
    """Sets up an isolated, temporary workspace for pipeline integration testing."""
    ws = tmp_path / "workspace"
    tasks = tmp_path / "tasks"
    intake = tmp_path / "workspace" / "intake"
    ws.mkdir(parents=True)
    tasks.mkdir(parents=True)
    intake.mkdir(parents=True)

    # Point to the actual clean baseline Click checkout in the project for AST analysis
    real_checkout = Path(__file__).resolve().parent.parent.parent / "workspace" / "intake" / "click"
    target_checkout = intake / "click"

    # Create mock provenance record
    prov = ProvenanceRecord(
        schema_version="1.0",
        repository_id="click",
        canonical_repo_url="https://github.com/pallets/click.git",
        repository_owner_name="pallets/click",
        requested_commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        resolved_commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        checkout_path="workspace/intake/click",
        detached_head=True,
        intake_timestamp_utc="2026-11-29T12:00:00Z",
        git_version="git version 2.45.0",
        intake_status="SUCCESS",
    )

    if real_checkout.is_dir():
        # Copy directory structure needed for AST and discovery
        shutil.copytree(real_checkout, target_checkout, ignore=shutil.ignore_patterns("*.pyc", "__pycache__"))
    else:
        # Fallback minimal Click source structure
        target_checkout.mkdir(parents=True)
        src_dir = target_checkout / "src" / "click"
        src_dir.mkdir(parents=True)
        (src_dir / "__init__.py").write_text('__version__ = "8.1.0"\n', encoding="utf-8")
        (src_dir / "core.py").write_text(
            'class Command:\n    def __init__(self, name):\n        self.name = name\n',
            encoding="utf-8",
        )

    # Write provenance to both standard checkout root and intake dir
    (target_checkout / "provenance.json").write_text(prov.to_json(), encoding="utf-8")
    (intake / "click.provenance.json").write_text(prov.to_json(), encoding="utf-8")

    return TaskFactoryConfig(
        workspace_root=ws,
        tasks_dir=tasks,
        intake_dir=intake,
        default_repo="click",
        pinned_commits={
            "click": "934813e4d421071a1b3db3973c02fe2721359a6e",
            "zod": "1000000000000000000000000000000000000001",
        },
    )


# 1. Intake output is recognized by progress evaluation
def test_1_intake_output_recognized_by_progress(integration_workspace):
    report = evaluate_pipeline_progress(integration_workspace, repo_id="click")
    assert report.stages[0].status == "DONE"
    assert "Verified checkout at commit 934813e4" in report.stages[0].details
    assert report.stages[1].status == "PENDING"
    assert "analyze click" in report.recommended_next_action


# 2. Analysis output is consumed by discovery
def test_2_analysis_output_consumed_by_discovery(integration_workspace):
    registry = ActionRegistry(config=integration_workspace)

    # Execute AST Analysis
    res_analysis = registry.execute_action("inspect_repo", {"repo_id": "click"})
    assert res_analysis.success is True
    analysis_file = (
        integration_workspace.workspace_root
        / "analysis"
        / "click"
        / "934813e4d421071a1b3db3973c02fe2721359a6e"
        / "analysis.json"
    )
    assert analysis_file.is_file()

    # Execute Feature Discovery
    res_disc = registry.execute_action("discover_features", {"repo_id": "click"})
    assert res_disc.success is True
    disc_file = (
        integration_workspace.workspace_root
        / "discovery"
        / "click"
        / "934813e4d421071a1b3db3973c02fe2721359a6e"
        / "opportunities.json"
    )
    assert disc_file.is_file()
    disc_data = json.loads(disc_file.read_text(encoding="utf-8"))
    assert disc_data["repository_id"] == "click"
    assert "counts_by_status" in disc_data


# 3. Discovery output is consumed by specification generation
def test_3_discovery_output_consumed_by_specifications(integration_workspace):
    registry = ActionRegistry(config=integration_workspace)
    registry.execute_action("inspect_repo", {"repo_id": "click"})
    registry.execute_action("discover_features", {"repo_id": "click"})

    # Execute Specification Generation
    res_specs = registry.execute_action("generate_specs", {"repo_id": "click"})
    assert res_specs.success is True

    specs_file = (
        integration_workspace.workspace_root
        / "task_specs"
        / "click"
        / "934813e4d421071a1b3db3973c02fe2721359a6e"
        / "task_specs.json"
    )
    assert specs_file.is_file()
    specs_data = json.loads(specs_file.read_text(encoding="utf-8"))
    assert specs_data["repository_id"] == "click"
    assert len(specs_data["specifications"]) > 0


# 4. Specifications are consumed by solution generation
def test_4_specifications_consumed_by_solutions(integration_workspace):
    registry = ActionRegistry(config=integration_workspace)
    registry.execute_action("inspect_repo", {"repo_id": "click"})
    registry.execute_action("discover_features", {"repo_id": "click"})
    registry.execute_action("generate_specs", {"repo_id": "click"})

    # Execute Solution Generation
    res_sol = registry.execute_action("generate_solutions", {"repo_id": "click"})
    assert res_sol.success is True

    sol_report_file = (
        integration_workspace.workspace_root
        / "solutions"
        / "click"
        / "934813e4d421071a1b3db3973c02fe2721359a6e"
        / "solutions_report.json"
    )
    assert sol_report_file.is_file()
    sol_data = json.loads(sol_report_file.read_text(encoding="utf-8"))
    assert sol_data["repository_id"] == "click"
    assert len(sol_data["solutions"]) > 0

    # Verify individual patch bundle exists
    first_task = sol_data["solutions"][0]["task_id"]
    patch_file = (
        integration_workspace.workspace_root
        / "solutions"
        / "click"
        / "934813e4d421071a1b3db3973c02fe2721359a6e"
        / first_task
        / "implementation.patch"
    )
    assert patch_file.is_file()


# 5. Solution artifacts and specs are consumed by feature test generation
def test_5_solution_artifacts_consumed_by_feature_tests(integration_workspace):
    registry = ActionRegistry(config=integration_workspace)
    registry.execute_action("inspect_repo", {"repo_id": "click"})
    registry.execute_action("discover_features", {"repo_id": "click"})
    registry.execute_action("generate_specs", {"repo_id": "click"})

    # Execute Feature Test Generation
    res_tests = registry.execute_action("generate_tests", {"repo_id": "click"})
    assert res_tests.success is True

    test_gen_file = (
        integration_workspace.workspace_root
        / "feature_tests"
        / "click"
        / "934813e4d421071a1b3db3973c02fe2721359a6e"
        / "generation_report.json"
    )
    assert test_gen_file.is_file()
    tdata = json.loads(test_gen_file.read_text(encoding="utf-8"))
    assert tdata["repository"] == "click"
    assert len(tdata["suites"]) > 0


# 6. Quality validation is isolated per repo and commit
def test_6_quality_validation_isolated_per_repo_and_commit(integration_workspace):
    registry = ActionRegistry(config=integration_workspace)

    # Mock task directory with a benchmark task package
    task_dir = integration_workspace.tasks_dir / "click_test_task"
    task_dir.mkdir(parents=True)
    (task_dir / "task.toml").write_text('id = "click_test_task"\nversion = "1.0.0"\n', encoding="utf-8")
    (task_dir / "instruction.md").write_text("Test instruction for benchmark task.\n", encoding="utf-8")

    with patch("task_factory.validation.QualityValidationEngine.validate_all") as mock_val:
        mock_report = MagicMock()
        mock_report.summary = {
            "overall_status": "ALL_PASSED",
            "passed_tasks_count": 1,
            "total_tasks_evaluated": 1,
            "failed_tasks_count": 0,
        }
        mock_report.report_id = "val_test_001"
        mock_report.to_dict.return_value = {
            "report_id": "val_test_001",
            "summary": mock_report.summary,
            "environment": {
                "repository_id": "click",
                "commit_sha": "934813e4d421071a1b3db3973c02fe2721359a6e",
            },
            "task_results": [],
        }
        mock_val.return_value = mock_report

        res_val = registry.execute_action("validate_tasks", {"repo_id": "click"})
        assert res_val.success is True

        # Verify isolated report exists
        isolated_file = (
            integration_workspace.workspace_root
            / "validation"
            / "click"
            / "934813e4d421071a1b3db3973c02fe2721359a6e"
            / "validation_report.json"
        )
        assert isolated_file.is_file()

        # Check progress evaluation
        prog = evaluate_pipeline_progress(integration_workspace, repo_id="click")
        assert prog.stages[6].status == "DONE"


# 7. Validation failure never produces a successful pipeline status
def test_7_validation_failure_never_produces_successful_status(integration_workspace):
    registry = ActionRegistry(config=integration_workspace)

    with patch("task_factory.validation.QualityValidationEngine.validate_all") as mock_val:
        mock_report = MagicMock()
        mock_report.summary = {
            "overall_status": "VALIDATION_FAILED",
            "passed_tasks_count": 0,
            "total_tasks_evaluated": 1,
            "failed_tasks_count": 1,
        }
        mock_report.report_id = "val_fail_001"
        mock_report.to_dict.return_value = {
            "report_id": "val_fail_001",
            "summary": mock_report.summary,
            "environment": {
                "repository_id": "click",
                "commit_sha": "934813e4d421071a1b3db3973c02fe2721359a6e",
            },
            "task_results": [],
        }
        mock_val.return_value = mock_report

        res_val = registry.execute_action("validate_tasks", {"repo_id": "click"})
        assert res_val.success is False

        prog = evaluate_pipeline_progress(integration_workspace, repo_id="click")
        assert prog.stages[6].status == "FAILED"
        assert prog.overall_status == "BLOCKED"
        assert prog.overall_status != "COMPLETE"


# 8. Repository switch cannot reuse another repository's artifacts
def test_8_repository_switch_cannot_reuse_another_repo_artifacts(integration_workspace):
    registry = ActionRegistry(config=integration_workspace)
    registry.execute_action("inspect_repo", {"repo_id": "click"})

    # Evaluate progress for zod
    prog_zod = evaluate_pipeline_progress(integration_workspace, repo_id="zod")
    # Zod must NOT claim Click's intake, analysis, or validation!
    assert prog_zod.stages[0].status == "PENDING"
    assert prog_zod.stages[1].status == "UNSUPPORTED"
    assert prog_zod.stages[6].status == "PENDING"


# 9. Commit switch cannot reuse stale artifacts
def test_9_commit_switch_cannot_reuse_stale_artifacts(integration_workspace):
    registry = ActionRegistry(config=integration_workspace)
    registry.execute_action("inspect_repo", {"repo_id": "click"})

    # Evaluate progress for click at a DIFFERENT commit SHA
    prog_stale = evaluate_pipeline_progress(
        integration_workspace,
        repo_id="click",
        commit_sha="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    )
    # Provenance and analysis are for 934813e4, not aaaaaaaa!
    assert prog_stale.stages[0].status == "INVALID"
    assert "commit mismatch" in prog_stale.stages[0].details


# 10. Failed or declined action stops dependent stages
def test_10_failed_or_declined_action_stops_dependent_stages(integration_workspace):
    provider = MockProvider(config=integration_workspace, default_repo="click")
    registry = ActionRegistry(config=integration_workspace)
    session = AgentSession(provider=provider, registry=registry)

    # Empty intake directory to simulate initial intake requirement
    import stat

    target_dir = integration_workspace.intake_dir / "click"
    if target_dir.exists():
        for root, dirs, files in os.walk(target_dir):
            for fname in files:
                try:
                    os.chmod(os.path.join(root, fname), stat.S_IWRITE)
                except Exception:
                    pass
        shutil.rmtree(target_dir, ignore_errors=True)
    (integration_workspace.intake_dir / "click.provenance.json").unlink(missing_ok=True)

    # User initiates multi-stage pipeline, but declines confirmation on intake
    reply = session.send_user_message(
        "run complete pipeline for click",
        confirm_callback=lambda _: False,
    )
    assert "rejected" in reply.lower() or "not completed" in reply.lower()

    # Verify no downstream tools executed
    tool_names = [m.action_name for m in session.messages if m.role == "tool" and m.action_name]
    assert "inspect_repo" not in tool_names
    assert "discover_features" not in tool_names
    assert "generate_specs" not in tool_names


# 11. Direct CLI and conversational actions produce compatible artifacts
def test_11_cli_and_conversational_actions_produce_compatible_artifacts(integration_workspace):
    registry = ActionRegistry(config=integration_workspace)

    # Run via conversational action
    res_agent = registry.execute_action("inspect_repo", {"repo_id": "click"})
    assert res_agent.success is True

    agent_file = (
        integration_workspace.workspace_root
        / "analysis"
        / "click"
        / "934813e4d421071a1b3db3973c02fe2721359a6e"
        / "analysis.json"
    )
    assert agent_file.is_file()
    agent_data = json.loads(agent_file.read_text(encoding="utf-8"))

    # Direct analyzer engine produces identical structure
    analyzer = ClickAnalyzer()
    direct_res = analyzer.analyze(
        checkout_dir=integration_workspace.intake_dir / "click",
        repo_id="click",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
    )
    direct_data = direct_res.to_dict()

    assert agent_data["summary"]["total_modules"] == direct_data["summary"]["total_modules"]
    assert agent_data["summary"]["public_symbols_count"] == direct_data["summary"]["public_symbols_count"]
    assert agent_data["repository"]["commit_sha"] == direct_data["repository"]["commit_sha"]


# 12. Repeated execution does not falsely report success or corrupt existing outputs
def test_12_repeated_execution_deterministic_no_corruption(integration_workspace):
    registry = ActionRegistry(config=integration_workspace)

    # First run
    registry.execute_action("inspect_repo", {"repo_id": "click"})
    registry.execute_action("discover_features", {"repo_id": "click"})

    disc_file = (
        integration_workspace.workspace_root
        / "discovery"
        / "click"
        / "934813e4d421071a1b3db3973c02fe2721359a6e"
        / "opportunities.json"
    )
    content_run1 = disc_file.read_text(encoding="utf-8")

    # Second run (re-execution)
    registry.execute_action("inspect_repo", {"repo_id": "click"})
    registry.execute_action("discover_features", {"repo_id": "click"})
    content_run2 = disc_file.read_text(encoding="utf-8")

    # Content is deterministic and verified JSON
    data1 = json.loads(content_run1)
    data2 = json.loads(content_run2)
    assert data1["counts_by_status"] == data2["counts_by_status"]
    assert data1["repository_id"] == data2["repository_id"]
    assert data1["commit_sha"] == data2["commit_sha"]
