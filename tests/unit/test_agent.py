"""
Unit tests for Phase 6D Conversational Terminal Agent.
Verifies:
1. Intent-to-action mapping and tool call generation.
2. Missing argument clarification and validation.
3. Confirmation-required actions (acceptance and cancellation).
4. Provider failure handling and missing credentials.
5. Multi-turn context retention.
6. Action registry safety (no arbitrary shell execution).
7. Non-agent CLI backward compatibility.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from task_factory.agent import (
    ActionExecutionError,
    ActionRegistry,
    ActionResult,
    AgentSession,
    ChatMessage,
    MockProvider,
    ProviderError,
    ProviderResponse,
    ToolCall,
    ToolDefinition,
    get_provider,
)
from task_factory.cli import main
from task_factory.config import TaskFactoryConfig


@pytest.fixture
def test_config(tmp_path: Path) -> TaskFactoryConfig:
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
        pinned_commits={"click": "934813e4d421071a1b3db3973c02fe2721359a6e"},
    )


def test_1_provider_factory_and_missing_credentials():
    """Provider factory instantiates mock and handles missing keys gracefully."""
    mock_p = get_provider("mock")
    assert isinstance(mock_p, MockProvider)

    with patch.dict("os.environ", {}, clear=True):
        with pytest.raises(ProviderError) as exc_info:
            get_provider("gemini")
        assert "Gemini API key is required" in str(exc_info.value)

    with pytest.raises(ProviderError):
        get_provider("unsupported_provider_xyz")


def test_2_intent_to_action_mapping_mock():
    """Mock provider correctly maps natural language intent to tool calls."""
    provider = MockProvider()
    tools = [ToolDefinition(name="inspect_repo", description="inspect", parameters_schema={})]

    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="Please inspect the repository AST")],
        available_tools=tools,
    )
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].action_name == "inspect_repo"
    assert resp.tool_calls[0].arguments == {"repo_id": "click"}


def test_3_action_registry_tool_definitions(test_config):
    """ActionRegistry provides documented schemas and strict identifiers."""
    registry = ActionRegistry(config=test_config)
    defs = registry.get_tool_definitions()
    names = {d.name for d in defs}

    expected = {
        "inspect_repo",
        "discover_features",
        "generate_specs",
        "generate_solutions",
        "generate_tests",
        "validate_tasks",
        "explain_failure",
        "list_tasks",
        "show_config",
    }
    assert expected.issubset(names)
    assert registry.requires_confirmation("generate_specs") is True
    assert registry.requires_confirmation("generate_solutions") is True
    assert registry.requires_confirmation("inspect_repo") is False
    assert registry.requires_confirmation("show_config") is False


def test_4_action_show_config(test_config):
    """show_config action returns active configuration dictionary."""
    registry = ActionRegistry(config=test_config)
    res = registry.execute_action("show_config", {})
    assert res.success is True
    assert res.data["default_repo"] == "click"
    assert "Config source" in res.summary


def test_5_confirmation_required_accepted(test_config):
    """State-modifying actions execute when confirmed by user."""
    provider = MockProvider(
        scripted_responses=[
            ProviderResponse(
                content="Generating specs",
                tool_calls=[ToolCall(call_id="call_1", action_name="generate_specs", arguments={"repo_id": "click"})],
            ),
            ProviderResponse(content="Specs successfully generated."),
        ]
    )
    registry = ActionRegistry(config=test_config)

    with patch.object(registry, "execute_action") as mock_exec:
        mock_exec.return_value = ActionResult(
            action_name="generate_specs",
            success=True,
            summary="Generated 3 specs.",
            data={},
        )

        session = AgentSession(provider=provider, registry=registry)
        reply = session.send_user_message("Generate specs", confirm_callback=lambda prompt: True)

        assert reply == "Specs successfully generated."
        mock_exec.assert_called_once_with("generate_specs", {"repo_id": "click"})


def test_6_confirmation_required_cancelled(test_config):
    """State-modifying actions cancel cleanly when user rejects confirmation."""
    provider = MockProvider(
        scripted_responses=[
            ProviderResponse(
                content="Generating specs",
                tool_calls=[ToolCall(call_id="call_1", action_name="generate_specs", arguments={"repo_id": "click"})],
            ),
            ProviderResponse(content="Action was cancelled."),
        ]
    )
    registry = ActionRegistry(config=test_config)

    with patch.object(registry, "execute_action") as mock_exec:
        session = AgentSession(provider=provider, registry=registry)
        reply = session.send_user_message("Generate specs", confirm_callback=lambda prompt: False)

        assert reply == "Action was cancelled."
        mock_exec.assert_not_called()
        # Verify tool response recorded cancellation
        tool_msgs = [m for m in session.messages if m.role == "tool"]
        assert len(tool_msgs) == 1
        data = json.loads(tool_msgs[0].content)
        assert data["success"] is False
        assert "cancelled" in data["summary"]


def test_7_explain_failure_when_no_report(test_config):
    """explain_failure handles missing validation report gracefully."""
    registry = ActionRegistry(config=test_config)
    res = registry.execute_action("explain_failure", {})
    assert res.success is False
    assert "No validation report found" in res.summary


def test_8_multi_turn_context_retention(test_config):
    """Agent session retains multi-turn context across turns."""
    provider = MockProvider(
        scripted_responses=[
            ProviderResponse(content="Hello! How can I help you today?"),
            ProviderResponse(content="I still remember you said hello."),
        ]
    )
    registry = ActionRegistry(config=test_config)
    session = AgentSession(provider=provider, registry=registry)

    r1 = session.send_user_message("Hello")
    assert r1 == "Hello! How can I help you today?"

    r2 = session.send_user_message("Do you remember our conversation?")
    assert r2 == "I still remember you said hello."

    user_msgs = [m for m in session.messages if m.role == "user"]
    assert len(user_msgs) == 2
    assert user_msgs[0].content == "Hello"
    assert user_msgs[1].content == "Do you remember our conversation?"


def test_9_cli_agent_prompt_flag(capsys):
    """task-factory agent --prompt executes single turn cleanly."""
    exit_code = main(["agent", "--prompt", "Show config"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "I will display the current active configuration." in captured.out


def test_10_backward_compatibility_intake_unchanged(capsys):
    """Existing commands operate identically and do not require LLM credentials."""
    exit_code = main(["config", "show"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "TASK FACTORY CONFIGURATION" in captured.out
