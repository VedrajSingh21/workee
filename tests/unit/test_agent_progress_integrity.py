"""
Focused unit tests for RepoMind Phase 6D.1 Progress Integrity & Verification.

Verifies:
1. Empty workspace progress (all stages pending, correct next step).
2. Intake complete but analysis pending.
3. Analysis complete but discovery pending.
4. Missing or corrupted stage artifacts (explicit INVALID status).
5. Artifacts belonging to a different commit (explicit INVALID status, never DONE).
6. Failed quality validation is reported as FAILED (never DONE).
7. Unsupported repository analysis backends (explicit UNSUPPORTED status).
8. Correct next-stage recommendations based on real disk state.
9. Directory existence alone never confers DONE.
10. Multi-stage execution stops after a failed or declined prerequisite.
11. Context retention without commit leakage on repository switch.
"""

from __future__ import annotations

import json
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
    extract_context_from_messages,
)
from task_factory.config import TaskFactoryConfig
from task_factory.models import ProvenanceRecord


@pytest.fixture
def integrity_config(tmp_path: Path) -> TaskFactoryConfig:
    workspace = tmp_path / "workspace"
    tasks = tmp_path / "tasks"
    intake = tmp_path / "intake"
    workspace.mkdir(parents=True)
    tasks.mkdir(parents=True)
    intake.mkdir(parents=True)
    return TaskFactoryConfig(
        workspace_root=workspace,
        tasks_dir=tasks,
        intake_dir=intake,
        default_repo="click",
        pinned_commits={
            "click": "934813e4d421071a1b3db3973c02fe2721359a6e",
            "zod": "1000000000000000000000000000000000000001",
            "jsoncpp": "2000000000000000000000000000000000000002",
        },
    )


def test_1_empty_workspace_progress(integrity_config):
    """Empty workspace reports PENDING for unexecuted stages with correct next step."""
    report = evaluate_pipeline_progress(integrity_config, repo_id="click")

    assert report.repo_id == "click"
    assert report.overall_status == "IN_PROGRESS"
    assert "intake click" in report.recommended_next_action

    for stage in report.stages:
        assert stage.status == "PENDING"
        assert stage.status != "DONE"


def test_2_intake_complete_analysis_pending(integrity_config):
    """When intake is complete, Stage 1 is DONE and Stage 2 is PENDING."""
    # Write valid intake checkout and provenance
    checkout_dir = integrity_config.intake_dir / "click"
    checkout_dir.mkdir(parents=True)
    provenance = ProvenanceRecord(
        schema_version="1.0",
        repository_id="click",
        canonical_repo_url="https://github.com/pallets/click.git",
        repository_owner_name="pallets/click",
        requested_commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        resolved_commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        checkout_path=str(checkout_dir),
        detached_head=True,
        intake_timestamp_utc="2026-11-29T10:00:00Z",
        git_version="git version 2.45.0",
        intake_status="cloned",
    )
    prov_file = integrity_config.intake_dir / "click.provenance.json"
    prov_file.write_text(provenance.to_json(), encoding="utf-8")

    report = evaluate_pipeline_progress(integrity_config, repo_id="click")
    assert report.stages[0].status == "DONE"
    assert report.stages[1].status == "PENDING"
    assert "analyze click" in report.recommended_next_action


def test_3_analysis_complete_discovery_pending(integrity_config):
    """When analysis artifact exists, Stage 2 is DONE and Stage 3 is PENDING."""
    # Setup valid Stage 1
    checkout_dir = integrity_config.intake_dir / "click"
    checkout_dir.mkdir(parents=True)
    prov_file = integrity_config.intake_dir / "click.provenance.json"
    prov_file.write_text(
        json.dumps({
            "schema_version": "1.0",
            "repository_id": "click",
            "canonical_repo_url": "https://github.com/pallets/click.git",
            "repository_owner_name": "pallets/click",
            "requested_commit_sha": "934813e4d421071a1b3db3973c02fe2721359a6e",
            "resolved_commit_sha": "934813e4d421071a1b3db3973c02fe2721359a6e",
            "checkout_path": str(checkout_dir),
            "detached_head": True,
            "intake_timestamp_utc": "2026-11-29T10:00:00Z",
            "git_version": "git version 2.45.0",
            "intake_status": "cloned",
        }),
        encoding="utf-8",
    )

    # Setup valid Stage 2 analysis
    analysis_dir = integrity_config.workspace_root / "analysis" / "click" / "934813e4d421071a1b3db3973c02fe2721359a6e"
    analysis_dir.mkdir(parents=True)
    analysis_file = analysis_dir / "analysis.json"
    analysis_file.write_text(
        json.dumps({
            "repository": {
                "repository_id": "click",
                "commit_sha": "934813e4d421071a1b3db3973c02fe2721359a6e",
            },
            "summary": {
                "total_modules": 16,
                "public_symbols_count": 60,
                "extension_points_count": 7,
            },
        }),
        encoding="utf-8",
    )

    report = evaluate_pipeline_progress(integrity_config, repo_id="click")
    assert report.stages[0].status == "DONE"
    assert report.stages[1].status == "DONE"
    assert report.stages[2].status == "PENDING"
    assert "discover opportunities for click" in report.recommended_next_action


def test_4_missing_or_corrupted_stage_artifacts(integrity_config):
    """Corrupted or missing metadata files produce explicit INVALID status."""
    # Case A: Checkout directory exists but provenance is missing
    checkout_dir = integrity_config.intake_dir / "click"
    checkout_dir.mkdir(parents=True)
    report_a = evaluate_pipeline_progress(integrity_config, repo_id="click")
    assert report_a.stages[0].status == "INVALID"
    assert "provenance metadata file is missing" in report_a.stages[0].details

    # Case B: Provenance file exists but is corrupted JSON
    prov_file = integrity_config.intake_dir / "click.provenance.json"
    prov_file.write_text("{ corrupt json data !!!", encoding="utf-8")
    report_b = evaluate_pipeline_progress(integrity_config, repo_id="click")
    assert report_b.stages[0].status == "INVALID"
    assert "corrupted" in report_b.stages[0].details

    # Case C: Analysis file is corrupted
    prov_file.write_text(
        json.dumps({
            "schema_version": "1.0",
            "repository_id": "click",
            "canonical_repo_url": "url",
            "repository_owner_name": "pallets/click",
            "requested_commit_sha": "934813e4d421071a1b3db3973c02fe2721359a6e",
            "resolved_commit_sha": "934813e4d421071a1b3db3973c02fe2721359a6e",
            "checkout_path": str(checkout_dir),
            "detached_head": True,
            "intake_timestamp_utc": "time",
            "git_version": "git",
            "intake_status": "cloned",
        }),
        encoding="utf-8",
    )
    analysis_dir = integrity_config.workspace_root / "analysis" / "click" / "934813e4d421071a1b3db3973c02fe2721359a6e"
    analysis_dir.mkdir(parents=True)
    analysis_file = analysis_dir / "analysis.json"
    analysis_file.write_text("NOT A VALID JSON", encoding="utf-8")

    report_c = evaluate_pipeline_progress(integrity_config, repo_id="click")
    assert report_c.stages[0].status == "DONE"
    assert report_c.stages[1].status == "INVALID"
    assert "corrupted" in report_c.stages[1].details


def test_5_artifacts_from_different_commit(integrity_config):
    """Artifacts from a mismatched commit are flagged INVALID and never DONE."""
    checkout_dir = integrity_config.intake_dir / "click"
    checkout_dir.mkdir(parents=True)
    prov_file = integrity_config.intake_dir / "click.provenance.json"
    # Provenance contains a different commit
    prov_file.write_text(
        json.dumps({
            "schema_version": "1.0",
            "repository_id": "click",
            "canonical_repo_url": "url",
            "repository_owner_name": "pallets/click",
            "requested_commit_sha": "0000000000000000000000000000000000000000",
            "resolved_commit_sha": "0000000000000000000000000000000000000000",
            "checkout_path": str(checkout_dir),
            "detached_head": True,
            "intake_timestamp_utc": "time",
            "git_version": "git",
            "intake_status": "cloned",
        }),
        encoding="utf-8",
    )

    report = evaluate_pipeline_progress(
        integrity_config,
        repo_id="click",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
    )
    assert report.stages[0].status == "INVALID"
    assert report.stages[0].status != "DONE"
    assert "commit mismatch" in report.stages[0].details


def test_6_failed_quality_validation_never_done(integrity_config):
    """Failed quality validation is reported as FAILED, never DONE."""
    val_dir = integrity_config.workspace_root / "validation"
    val_dir.mkdir(parents=True)
    val_file = val_dir / "validation_report.json"
    val_file.write_text(
        json.dumps({
            "summary": {
                "overall_status": "FAILED",
                "passed_tasks_count": 4,
                "total_tasks_evaluated": 5,
                "failed_tasks_count": 1,
            }
        }),
        encoding="utf-8",
    )

    report = evaluate_pipeline_progress(integrity_config, repo_id="click")
    stage7 = next(s for s in report.stages if s.stage_id == 7)
    assert stage7.status == "FAILED"
    assert stage7.status != "DONE"
    assert "why did validation fail?" in report.recommended_next_action


def test_7_unsupported_repository_analysis_backend(integrity_config):
    """Unsupported language backends report UNSUPPORTED, never DONE or PENDING."""
    report_zod = evaluate_pipeline_progress(integrity_config, repo_id="zod")
    assert report_zod.stages[1].status == "UNSUPPORTED"
    assert report_zod.stages[2].status == "UNSUPPORTED"
    assert "unsupported" in report_zod.stages[1].details.lower()

    report_jsoncpp = evaluate_pipeline_progress(integrity_config, repo_id="jsoncpp")
    assert report_jsoncpp.stages[1].status == "UNSUPPORTED"
    assert report_jsoncpp.stages[2].status == "UNSUPPORTED"


def test_8_directory_existence_alone_does_not_confer_done(integrity_config):
    """Creating directories without valid artifacts never confers DONE."""
    (integrity_config.workspace_root / "analysis" / "click").mkdir(parents=True)
    (integrity_config.workspace_root / "discovery" / "click").mkdir(parents=True)
    (integrity_config.workspace_root / "task_specs" / "click").mkdir(parents=True)
    (integrity_config.workspace_root / "solutions" / "click").mkdir(parents=True)
    (integrity_config.workspace_root / "feature_tests" / "click").mkdir(parents=True)
    (integrity_config.workspace_root / "validation").mkdir(parents=True)

    report = evaluate_pipeline_progress(integrity_config, repo_id="click")
    for s in report.stages:
        assert s.status != "DONE"


def test_9_multi_stage_execution_stops_after_failed_prerequisite(integrity_config):
    """Multi-stage orchestration stops execution when a prerequisite stage is declined or fails."""
    provider = MockProvider(config=integrity_config, default_repo="click")
    registry = ActionRegistry(config=integrity_config)
    session = AgentSession(provider=provider, registry=registry)

    # Empty workspace -> multi-stage attempts Stage 1 (intake_repo)
    # User declines confirmation
    reply = session.send_user_message(
        "analysis the repo and generate tasks",
        confirm_callback=lambda _: False,
    )
    assert "rejected" in reply.lower() or "not completed" in reply.lower()
    assert "stopped" in reply.lower()

    # Verify Stage 2 was NOT executed and no false claims made
    tool_calls_executed = [
        m.action_name for m in session.messages if m.role == "tool" and m.action_name
    ]
    assert "inspect_repo" not in tool_calls_executed
    assert "generate_specs" not in tool_calls_executed


def test_10_context_no_commit_leakage_on_repo_switch():
    """Repository switch clears stale commit from older messages."""
    messages = [
        ChatMessage(role="user", content="intake zod at commit 1000000000000000000000000000000000000001"),
        ChatMessage(role="assistant", content="Zod intake complete."),
        ChatMessage(role="user", content="now analyze click"),
    ]
    repo, commit = extract_context_from_messages(messages, default_repo="click")
    assert repo == "click"
    # Commit from zod message must NOT bleed into click!
    assert commit is None
