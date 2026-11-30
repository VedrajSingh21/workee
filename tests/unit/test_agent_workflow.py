"""
Unit tests for RepoMind Phase 6D Conversational Agent Workflow & Repair.
Verifies:
1. Greetings, general help, and capabilities recognition without canned fallback.
2. Natural language vocabulary variations ('analysis', 'analyze', 'inspect', 'code structure').
3. Repository intake action registration, schema, confirmation requirement, and execution.
4. Context extraction for approved repositories (click, zod, jsoncpp) and 40-char commit SHAs.
5. Configured default repository behavior when omitted in user requests.
6. Multi-turn session context retention across consecutive user turns.
7. Multi-stage pipeline intent recognition ('analysis the repo and generate the tasks').
8. Progress tracking checking workspace artifacts on disk.
9. Confirmation policy enforcement for state-modifying actions.
10. Fail-closed safe rejection during non-interactive execution (confirm_callback=None).
11. Truthful execution: no false success claims from intent recognition alone.
12. Failure diagnostics and troubleshooting assistance.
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
    ToolDefinition,
    extract_context_from_messages,
)
from task_factory.config import TaskFactoryConfig


@pytest.fixture
def workflow_config(tmp_path: Path) -> TaskFactoryConfig:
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


# 1. Greetings and help recognition
def test_greeting_recognition():
    provider = MockProvider()
    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="Hii")],
        available_tools=[],
    )
    assert not resp.tool_calls
    assert "Hello" in resp.content or "RepoMind" in resp.content
    assert "canned" not in resp.content
    assert "How can I assist you with Coding Task Factory?" not in resp.content


def test_help_and_capabilities_recognition():
    provider = MockProvider()
    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="what can you do?")],
        available_tools=[],
    )
    assert not resp.tool_calls
    assert "Intake" in resp.content or "Repository Intake" in resp.content
    assert "AST" in resp.content
    assert "Validation" in resp.content


# 2. Vocabulary variations for analysis and inspection
@pytest.mark.parametrize(
    "phrase",
    [
        "analysis the repo",
        "analyze code structure",
        "please inspect repository",
        "ast inventory check",
    ],
)
def test_analysis_vocabulary_variations(phrase):
    provider = MockProvider(default_repo="click")
    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content=phrase)],
        available_tools=[],
    )
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].action_name == "inspect_repo"
    assert resp.tool_calls[0].arguments["repo_id"] == "click"


# 3. Repository intake action registration, confirmation, and execution
def test_intake_repo_registration_and_confirmation(workflow_config):
    registry = ActionRegistry(config=workflow_config)
    defs = registry.get_tool_definitions()
    intake_def = next((d for d in defs if d.name == "intake_repo"), None)
    assert intake_def is not None
    assert "repo_id" in intake_def.parameters_schema.get("properties", {})
    assert "commit_sha" in intake_def.parameters_schema.get("properties", {})
    assert registry.requires_confirmation("intake_repo") is True


def test_intake_repo_execution(workflow_config):
    registry = ActionRegistry(config=workflow_config)
    with patch("task_factory.intake.RepositoryIntakeService.intake") as mock_intake:
        mock_prov = MagicMock()
        mock_prov.detached_head = True
        mock_prov.git_version = "git 2.45"
        mock_prov.intake_status = "cached"

        mock_result = MagicMock()
        mock_result.commit_sha = "934813e4d421071a1b3db3973c02fe2721359a6e"
        mock_result.checkout_dir = workflow_config.intake_dir / "click"
        mock_result.provenance_file = workflow_config.intake_dir / "click.provenance.json"
        mock_result.provenance = mock_prov
        mock_intake.return_value = mock_result

        res = registry.execute_action("intake_repo", {"repo_id": "click"})
        assert res.success is True
        assert res.data["repo_id"] == "click"
        assert res.data["commit_sha"] == "934813e4d421071a1b3db3973c02fe2721359a6e"
        assert res.data["status"] == "cached"
        assert "provenance" in res.summary.lower() or "checkout" in res.summary.lower()


# 4. Context extraction for approved repositories and commit SHAs
def test_explicit_repo_extraction_zod_and_commit():
    messages = [
        ChatMessage(
            role="user",
            content="intake repo zod at commit aabbccddee00112233445566778899aabbccddee",
        )
    ]
    repo, commit = extract_context_from_messages(messages, default_repo="click")
    assert repo == "zod"
    assert commit == "aabbccddee00112233445566778899aabbccddee"


def test_explicit_repo_extraction_jsoncpp():
    messages = [
        ChatMessage(role="user", content="discover features in jsoncpp")
    ]
    repo, commit = extract_context_from_messages(messages, default_repo="click")
    assert repo == "jsoncpp"
    assert commit is None


def test_default_repo_when_omitted():
    messages = [
        ChatMessage(role="user", content="please inspect code")
    ]
    repo, commit = extract_context_from_messages(messages, default_repo="click")
    assert repo == "click"
    assert commit is None


# 5. Multi-turn session context retention
def test_multi_turn_context_retention(workflow_config):
    provider = MockProvider(default_repo="click")
    registry = ActionRegistry(config=workflow_config)
    session = AgentSession(provider=provider, registry=registry, active_repo="click")

    # Turn 1: User mentions zod
    with patch.object(registry, "execute_action") as mock_exec:
        mock_exec.return_value = ActionResult(
            action_name="inspect_repo",
            success=True,
            summary="AST inventory generated for zod",
            data={"repo_id": "zod", "modules_count": 5},
        )
        session.send_user_message("analyze zod repository")
        assert session.active_repo == "zod"

    # Turn 2: User says "discover features" without mentioning zod again
    with patch.object(registry, "execute_action") as mock_exec:
        mock_exec.return_value = ActionResult(
            action_name="discover_features",
            success=True,
            summary="Discovered 3 feature candidates in zod",
            data={"repo_id": "zod", "candidates_count": 3},
        )
        session.send_user_message("discover features now")
        assert session.active_repo == "zod"
        # Verify the tool call generated used zod as repo_id
        last_tool_call = None
        for m in session.messages:
            if m.tool_calls:
                last_tool_call = m.tool_calls[0]
        assert last_tool_call is not None
        assert last_tool_call.arguments.get("repo_id") == "zod"


# 6. Multi-stage pipeline intent recognition
def test_multi_stage_pipeline_intent(workflow_config):
    provider = MockProvider(default_repo="click")
    registry = ActionRegistry(config=workflow_config)
    session = AgentSession(provider=provider, registry=registry)

    # User says: "analysis the repo and generate the tasks"
    # Click intake exists? Let's say intake dir does not have click yet
    with patch.object(registry, "execute_action") as mock_exec:
        mock_exec.return_value = ActionResult(
            action_name="intake_repo",
            success=True,
            summary="Intake complete for click",
            data={"repo_id": "click", "status": "cloned"},
        )
        reply = session.send_user_message(
            "analysis the repo and generate the tasks",
            confirm_callback=lambda _: True,
        )
        # First step in pipeline is intake
        assert "intake" in reply.lower() or "click" in reply.lower()


# 7. Progress tracking
def test_progress_tracking(workflow_config):
    provider = MockProvider(default_repo="click")
    registry = ActionRegistry(config=workflow_config)
    session = AgentSession(provider=provider, registry=registry)

    reply = session.send_user_message("what is our current progress?")
    assert "Pipeline Progress" in reply or "Progress" in reply
    assert "Stage 1" in reply
    assert "Stage 2" in reply


# 8. Confirmation enforcement for state-changing actions
def test_confirmation_enforcement_intake(workflow_config):
    provider = MockProvider(default_repo="click")
    registry = ActionRegistry(config=workflow_config)
    session = AgentSession(provider=provider, registry=registry)

    # If user declines confirmation
    reply = session.send_user_message(
        "intake click repo",
        confirm_callback=lambda _: False,
    )
    assert "rejected" in reply.lower() or "declined" in reply.lower()


# 9. Non-interactive fail-closed rejection
def test_non_interactive_fail_closed_intake(workflow_config):
    provider = MockProvider(default_repo="click")
    registry = ActionRegistry(config=workflow_config)
    session = AgentSession(provider=provider, registry=registry)

    # When confirm_callback is None (non-interactive single prompt)
    reply = session.send_user_message("intake click repo", confirm_callback=None)
    assert "rejected" in reply.lower()
    assert "confirmation" in reply.lower()


# 10. No false success claims from intent recognition alone
def test_no_false_success_claims(workflow_config):
    provider = MockProvider(default_repo="click")
    registry = ActionRegistry(config=workflow_config)
    session = AgentSession(provider=provider, registry=registry)

    # Simulate tool execution failure
    with patch.object(registry, "execute_action") as mock_exec:
        mock_exec.return_value = ActionResult(
            action_name="inspect_repo",
            success=False,
            summary="Failed to parse AST in repository",
            data={},
            error="SyntaxError in source file",
        )
        reply = session.send_user_message("analyze repository click")
        assert "failed" in reply.lower() or "error" in reply.lower() or "not completed" in reply.lower()
        assert "successfully" not in reply.lower()


# 11. Failure diagnostics
def test_failure_diagnostics(workflow_config):
    provider = MockProvider(default_repo="click")
    registry = ActionRegistry(config=workflow_config)
    session = AgentSession(provider=provider, registry=registry)

    # When validation report exists
    val_dir = workflow_config.workspace_root / "validation"
    val_dir.mkdir(parents=True, exist_ok=True)
    report_file = val_dir / "validation_report.json"
    report_file.write_text(
        json.dumps({
            "task_results": [
                {
                    "task_manifest": {"task_id": "T01", "task_name": "task-one"},
                    "gate_results": {
                        "G2": {
                            "gate_name": "Unit Tests",
                            "state": "FAIL",
                            "failure_message": "Test assertion failed",
                            "failure_classification": "EXECUTION_FAILURE",
                        }
                    },
                }
            ]
        }),
        encoding="utf-8",
    )

    reply = session.send_user_message("why did validation fail?")
    assert "failure" in reply.lower() or "gate" in reply.lower() or "diagnose" in reply.lower()
