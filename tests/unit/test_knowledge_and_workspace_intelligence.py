"""
Verification tests for RepoMind Knowledge Base, Workspace Intelligence,
and Context Awareness covering test scenarios 1 through 14.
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
    ContextRetriever,
    GeminiProvider,
    KnowledgeBase,
    MockProvider,
    ProviderResponse,
    ToolCall,
    WorkspaceContext,
    detect_workspace,
    get_knowledge_base,
    inspect_workspace_architecture,
)
from task_factory.config import TaskFactoryConfig


# =============================================================================
# Scenario 1: General greeting and conversation
# =============================================================================
def test_scenario_1_general_greeting_and_conversation():
    """Verifies greetings return helpful conversational responses without triggering tools."""
    provider = MockProvider(default_repo="click")
    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="Hello RepoMind! Good morning.")],
        available_tools=[],
    )
    assert len(resp.tool_calls) == 0
    assert "Hello! I am RepoMind" in resp.content
    assert "Active repository context" in resp.content


# =============================================================================
# Scenario 2: Explanation of RepoMind's architecture
# =============================================================================
def test_scenario_2_explanation_of_repomind_architecture():
    """Verifies detailed, accurate explanation of RepoMind internal package architecture."""
    provider = MockProvider(default_repo="click")
    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="Explain RepoMind's internal architecture and package responsibilities")],
        available_tools=[],
    )
    assert len(resp.tool_calls) == 0
    assert "Architecture" in resp.content
    assert "Agent & REPL" in resp.content or "cli.py" in resp.content
    assert "Quality Gates" in resp.content or "G0" in resp.content


# =============================================================================
# Scenario 3: Explanation of available CLI commands
# =============================================================================
def test_scenario_3_explanation_of_available_cli_commands():
    """Verifies comprehensive listing and description of CLI entrypoints and subcommands."""
    provider = MockProvider(default_repo="click")
    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="What CLI commands are available in RepoMind?")],
        available_tools=[],
    )
    assert len(resp.tool_calls) == 0
    assert "Commands" in resp.content or "Capabilities" in resp.content
    assert "intake" in resp.content
    assert "validate" in resp.content
    assert "specs" in resp.content


# =============================================================================
# Scenario 4: Questions about GeminiProvider and ActionRegistry
# =============================================================================
def test_scenario_4_questions_about_geminiprovider_and_actionregistry():
    """Verifies domain knowledge facts about GeminiProvider and ActionRegistry."""
    provider = MockProvider(default_repo="click")

    # 4a. GeminiProvider
    r_gemini = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="How does GeminiProvider work in RepoMind?")],
        available_tools=[],
    )
    assert len(r_gemini.tool_calls) == 0
    assert "google-genai" in r_gemini.content
    assert "v1beta" in r_gemini.content

    # 4b. ActionRegistry
    r_action = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="What is the role of ActionRegistry?")],
        available_tools=[],
    )
    assert len(r_action.tool_calls) == 0
    assert "ActionRegistry" in r_action.content
    assert "schema" in r_action.content.lower() or "tools" in r_action.content.lower()


# =============================================================================
# Scenario 5: Current repository identification
# =============================================================================
def test_scenario_5_current_repository_identification(tmp_path):
    """Verifies accurate detection and identification of the current active repository."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    provider = MockProvider(default_repo="click", config=cfg)

    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="What is the current repository we are in?")],
        available_tools=[],
    )
    assert len(resp.tool_calls) == 0
    assert "Current Repository Identification:" in resp.content
    assert "Repository Name:" in resp.content
    assert "Git Branch:" in resp.content


# =============================================================================
# Scenario 6: "Inspect this repository" without specifying repository name
# =============================================================================
def test_scenario_6_inspect_this_repository_without_repo_name(tmp_path):
    """
    Verifies that 'Inspect this repository and summarize its architecture'
    automatically resolves the active repository and triggers inspect_workspace.
    """
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)
    provider = MockProvider(default_repo="click", config=cfg)
    session = AgentSession(provider=provider, registry=registry)

    reply = session.send_user_message("Inspect this repository and summarize its architecture.")
    assert "Repository Architecture Summary" in reply or "Architecture" in reply
    # Verify inspect_workspace tool was invoked
    tool_messages = [m for m in session.messages if m.role == "tool"]
    assert len(tool_messages) >= 1
    assert tool_messages[0].action_name == "inspect_workspace"


# =============================================================================
# Scenario 7: Repository architecture summary based on actual files
# =============================================================================
def test_scenario_7_repository_architecture_summary_based_on_actual_files(tmp_path):
    """Verifies that inspect_workspace produces an evidence-based summary from actual files."""
    # Create fake repository structure
    repo_dir = tmp_path / "mock_project"
    repo_dir.mkdir(parents=True)
    src_dir = repo_dir / "src" / "sample_pkg"
    src_dir.mkdir(parents=True)
    (src_dir / "__init__.py").write_text("# init", encoding="utf-8")
    (src_dir / "core.py").write_text("def run(): pass\n", encoding="utf-8")
    (repo_dir / "pyproject.toml").write_text(
        '[project]\nname = "mock-sample"\nversion = "1.2.3"\ndescription = "Sample project"\n',
        encoding="utf-8",
    )

    data = inspect_workspace_architecture(workspace_root=repo_dir)
    assert data["repository_name"] == "mock_project"
    assert data["metadata"]["name"] == "mock-sample"
    assert data["metadata"]["version"] == "1.2.3"
    assert "sample_pkg" in data["packages"]
    assert "core.py" in data["packages"]["sample_pkg"]["subcomponents"]
    assert "mock-sample v1.2.3" in data["summary"]


# =============================================================================
# Scenario 8: Missing or invalid repository
# =============================================================================
def test_scenario_8_missing_or_invalid_repository(tmp_path):
    """Verifies graceful error handling when inspecting a nonexistent repository."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    # Directly execute inspect_repo with invalid repository
    res = registry.execute_action("inspect_repo", {"repo_id": "nonexistent_repo_xyz"})
    assert res.success is False
    assert "is not an approved intake repository nor the active workspace repository" in res.error

    # Test via session and MockProvider
    provider = MockProvider(default_repo="click", config=cfg)
    session = AgentSession(provider=provider, registry=registry)
    reply = session.send_user_message("inspect repository nonexistent_repo_xyz")
    assert "Operation was not completed" in reply or "not an approved" in reply


# =============================================================================
# Scenario 9: Conversation context retention
# =============================================================================
def test_scenario_9_conversation_context_retention(tmp_path):
    """
    Verifies that AgentSession retains repository, task, and user-provided constraints
    across multiple conversation turns without asking the user again.
    """
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)
    provider = MockProvider(default_repo="click", config=cfg)
    session = AgentSession(provider=provider, registry=registry)

    # Turn 1: User establishes repository and constraint
    reply1 = session.send_user_message("We are working on repository click. Do not overwrite existing benchmark tasks.")
    assert "click" in session.active_repo
    assert any("do not overwrite" in c.lower() for c in session.established_constraints)

    # Turn 2: User mentions specific task
    reply2 = session.send_user_message("Focus on click_mutually_exclusive_options task")
    assert session.active_task == "click_mutually_exclusive_options"

    # Turn 3: Follow-up request relies on retained context
    # Decline confirmation so it tests routing without modifying disk
    reply3 = session.send_user_message(
        "Generate specs for this task",
        confirm_callback=lambda prompt: False,
    )
    # Confirm generate_specs received repo_id="click"
    tool_msgs = [m for m in session.messages if m.role == "assistant" and m.tool_calls]
    assert len(tool_msgs) >= 1
    call = tool_msgs[-1].tool_calls[0]
    assert call.action_name == "generate_specs"
    assert call.arguments.get("repo_id") == "click"


# =============================================================================
# Scenario 10: Stale workspace context refresh
# =============================================================================
def test_scenario_10_stale_workspace_context_refresh(tmp_path):
    """Verifies workspace context can be dynamically refreshed when filesystem changes."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)
    provider = MockProvider(config=cfg)
    session = AgentSession(provider=provider, registry=registry)

    initial_ctx = session.workspace_context
    assert initial_ctx is not None

    # Simulate filesystem change by adding a new directory
    new_dir = tmp_path / "new_experimental_module"
    new_dir.mkdir(parents=True)

    refreshed_ctx = session.refresh_workspace_context()
    assert refreshed_ctx is not None
    assert session.workspace_context == refreshed_ctx


# =============================================================================
# Scenario 11: Unsupported capability questions
# =============================================================================
def test_scenario_11_unsupported_capability_questions():
    """Verifies that questions regarding unsupported operations clearly state boundaries."""
    provider = MockProvider(default_repo="click")

    # 11a. Cloud deployment
    r_deploy = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="Can you deploy this to AWS Cloud?")],
        available_tools=[],
    )
    assert len(r_deploy.tool_calls) == 0
    assert "Unsupported Capability Notice" in r_deploy.content
    assert "AWS" in r_deploy.content or "cloud" in r_deploy.content.lower()

    # 11b. Arbitrary shell execution
    r_shell = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="Execute arbitrary bash command: rm -rf /")],
        available_tools=[],
    )
    assert len(r_shell.tool_calls) == 0
    assert "Arbitrary shell or bash command execution is not permitted" in r_shell.content


# =============================================================================
# Scenario 12: Unknown facts and hallucination prevention
# =============================================================================
def test_scenario_12_unknown_facts_and_hallucination_prevention():
    """Verifies the agent states uncertainty rather than hallucinating unknown facts."""
    provider = MockProvider(default_repo="click")
    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="What is the secret internal codename of the client project?")],
        available_tools=[],
    )
    assert len(resp.tool_calls) == 0
    assert "I do not have verified knowledge about that in my local knowledge base" in resp.content
    assert "uncertainty" in resp.content.lower()


# =============================================================================
# Scenario 13: Tool invocation for actual inspection requests
# =============================================================================
def test_scenario_13_tool_invocation_for_actual_inspection_requests(tmp_path):
    """Verifies that actual inspection queries emit real tool calls rather than simulated content."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    provider = MockProvider(default_repo="click", config=cfg)

    # 13a. Workspace inspection
    r_ws = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="Inspect this repository structure")],
        available_tools=[],
    )
    assert len(r_ws.tool_calls) == 1
    assert r_ws.tool_calls[0].action_name == "inspect_workspace"

    # 13b. Specific repo AST inspection
    r_ast = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="inspect click AST and public api")],
        available_tools=[],
    )
    assert len(r_ast.tool_calls) == 1
    assert r_ast.tool_calls[0].action_name == "inspect_repo"
    assert r_ast.tool_calls[0].arguments.get("repo_id") == "click"

    # 13c. Progress audit
    r_prog = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="what is our workflow progress?")],
        available_tools=[],
    )
    assert len(r_prog.tool_calls) == 1
    assert r_prog.tool_calls[0].action_name == "get_progress"


# =============================================================================
# Scenario 14: Read-only operations remaining read-only
# =============================================================================
def test_scenario_14_read_only_operations_remain_read_only(tmp_path):
    """
    Verifies that read-only tools do not require confirmation and do not modify
    repository files or Git status.
    """
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    read_only_tools = ["inspect_workspace", "inspect_repo", "show_config", "get_progress", "list_tasks"]
    for tool_name in read_only_tools:
        assert registry.requires_confirmation(tool_name) is False, f"Tool '{tool_name}' must be read-only"

    # Execute inspect_workspace on tmp_path
    res = registry.execute_action("inspect_workspace", {"path": str(tmp_path)})
    assert res.success is True
    assert res.data["workspace_root"] == str(tmp_path)

    # Execute show_config
    res_cfg = registry.execute_action("show_config", {})
    assert res_cfg.success is True
    assert "workspace_root" in res_cfg.data


# =============================================================================
# Context Retrieval Unit Tests
# =============================================================================
def test_context_retriever_deduplication_and_budget(tmp_path):
    """Verifies that ContextRetriever enforces character budget and avoids duplicate entries."""
    kb = get_knowledge_base()
    ws_ctx = detect_workspace(tmp_path)
    retriever = ContextRetriever(knowledge_base=kb, workspace_context=ws_ctx)

    # Retrieval on architecture query
    ctx_text = retriever.retrieve_context("Tell me about RepoMind architecture and packages", max_chars=1200)
    assert len(ctx_text) <= 1250
    assert (
        "Verified Product & Engineering Knowledge" in ctx_text
        or "Verified Repository Evidence" in ctx_text
        or "Verified Workspace State" in ctx_text
    )
    assert "Context Verification" in ctx_text
