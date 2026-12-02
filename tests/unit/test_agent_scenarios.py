"""
Comprehensive verification tests for conversational AI agent scenarios A through G.
Tests multi-turn context retention, explanatory routing, task inspection,
and offline mock reliability.
"""

from __future__ import annotations

import json
import pytest

from task_factory.agent.actions import ActionRegistry, ActionResult
from task_factory.agent.agent import AgentSession
from task_factory.agent.providers import (
    ChatMessage,
    GeminiProvider,
    MockProvider,
    ProviderError,
    ToolCall,
    extract_context_from_messages,
    extract_task_context_from_messages,
    get_provider,
    resolve_task_identifier,
)
from task_factory.config import TaskFactoryConfig


def test_scenario_a_basic_conversation():
    """Scenario A: Greetings, capabilities, command list, and how-to queries."""
    provider = MockProvider(default_repo="click")

    # 1. Greeting
    r1 = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="Hello")],
        available_tools=[],
    )
    assert len(r1.tool_calls) == 0
    assert "Hello! I am RepoMind" in r1.content

    # 2. What does RepoMind do?
    r2 = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="What does RepoMind do?")],
        available_tools=[],
    )
    assert len(r2.tool_calls) == 0
    assert "automated, local-first coding-task factory" in r2.content
    assert "Core Capabilities" in r2.content

    # 3. Available commands
    r3 = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="What commands are available?")],
        available_tools=[],
    )
    assert len(r3.tool_calls) == 0
    assert "RepoMind Assistant Commands & Capabilities:" in r3.content

    # 4. How do I analyze a repository? (Explanatory, must NOT trigger premature tool execution)
    r4 = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="How do I analyze a repository?")],
        available_tools=[],
    )
    assert len(r4.tool_calls) == 0
    assert "Repository Analysis in RepoMind:" in r4.content
    assert "AST" in r4.content


def test_scenario_b_multi_turn_flow(tmp_path):
    """Scenario B: Multi-turn explanation to opportunity discovery to task generation."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)
    provider = MockProvider(default_repo="click", config=cfg)
    session = AgentSession(provider=provider, registry=registry, active_repo="click")

    # Turn 1: Explanatory query
    reply1 = session.send_user_message("Explain how repository analysis works")
    assert "Repository Analysis in RepoMind:" in reply1

    # Turn 2: Follow-up explanatory query on opportunities
    reply2 = session.send_user_message("How does it identify opportunities?")
    assert "Feature Opportunity Discovery in RepoMind:" in reply2

    # Turn 3: Generate task from opportunity -> Must route to generate_specs, not discover_features
    # We pass confirm_callback that declines confirmation so it doesn't mutate, but checks action routing
    captured_actions = []

    def mock_confirm(prompt: str) -> bool:
        return False

    reply3 = session.send_user_message("Can you generate a task from one of those opportunities?", confirm_callback=mock_confirm)
    # The last assistant tool call or message should have targeted generate_specs
    tool_msgs = [m for m in session.messages if m.role == "assistant" and m.tool_calls]
    assert len(tool_msgs) >= 1
    assert tool_msgs[-1].tool_calls[0].action_name == "generate_specs"
    assert "generate_specs" in reply3


def test_scenario_c_intent_routing_and_task_inspection(tmp_path):
    """Scenario C: Inspect repo, list tasks, explain task, and validate targeted task."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)
    provider = MockProvider(default_repo="click", config=cfg)
    session = AgentSession(provider=provider, registry=registry, active_repo="click")

    # 1. Show available tasks
    reply1 = session.send_user_message("Show me the available tasks")
    assert "Discovered 5 benchmark task packages" in reply1
    assert "click_deprecation_metadata" in reply1

    # 2. Explain specific task
    reply2 = session.send_user_message("Explain the deprecation metadata task")
    assert "Benchmark Task: click_deprecation_metadata" in reply2
    assert session.active_task == "click_deprecation_metadata"

    # 3. Validate this task (should use active_task context)
    val_called = []
    original_exec = registry.execute_action

    def mock_exec(name: str, args: dict):
        val_called.append((name, args))
        return ActionResult(action_name=name, success=True, summary=f"Validated {args.get('task_filter')}", data={})

    registry.execute_action = mock_exec
    reply3 = session.send_user_message("Validate this task")
    assert len(val_called) == 1
    assert val_called[0][0] == "validate_tasks"
    assert val_called[0][1].get("task_filter") == "click_deprecation_metadata"

    # 4. Failure diagnosis for active task
    diag_called = []

    def mock_diag(name: str, args: dict):
        diag_called.append((name, args))
        return ActionResult(action_name=name, success=True, summary=f"Diagnosed {args.get('task_name')}", data={})

    registry.execute_action = mock_diag
    reply4 = session.send_user_message("Explain the failure")
    assert len(diag_called) == 1
    assert diag_called[0][0] == "explain_failure"
    assert diag_called[0][1].get("task_name") == "click_deprecation_metadata"


def test_scenario_d_invalid_and_ambiguous_input(tmp_path):
    """Scenario D: Unknown commands, empty input, unapproved repo, invalid task."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)
    provider = MockProvider(default_repo="click", config=cfg)
    session = AgentSession(provider=provider, registry=registry, active_repo="click")

    # 1. Empty/whitespace input
    r1 = session.send_user_message("   ")
    assert "Please provide an instruction or question." in r1

    # 2. Unknown gibberish command
    r2 = session.send_user_message("xyzzy flimflam foobar")
    assert "I didn't recognize a specific factory command in your request." in r2
    assert "intake" in r2

    # 3. Nonexistent task inspection
    res = registry.execute_action("list_tasks", {"task_name": "nonexistent_task_xyz"})
    assert res.success is False
    assert "not found" in res.summary


def test_scenario_e_mock_offline_reliability():
    """Scenario E: MOCK provider functions 100% locally and deterministically."""
    provider = get_provider(provider_name="mock")
    assert isinstance(provider, MockProvider)

    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="help")],
        available_tools=[],
    )
    assert len(resp.tool_calls) == 0
    assert "RepoMind Assistant Commands & Capabilities:" in resp.content


def test_scenario_f_gemini_missing_api_key(monkeypatch):
    """Scenario F: Gemini provider gracefully errors when GEMINI_API_KEY is unset."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    with pytest.raises(ProviderError) as exc_info:
        get_provider(provider_name="gemini")
    assert "Gemini API key is required" in str(exc_info.value)


def test_scenario_g_session_lifecycle_and_isolation(tmp_path):
    """Scenario G: Session context retention and fresh session isolation."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    # Session 1: Mentions click_duration_type
    s1 = AgentSession(provider=MockProvider(config=cfg), registry=registry)
    s1.send_user_message("Explain the duration type task")
    assert s1.active_task == "click_duration_type"

    # Session 2: Fresh session should have NO active_task
    s2 = AgentSession(provider=MockProvider(config=cfg), registry=registry)
    assert s2.active_task is None
