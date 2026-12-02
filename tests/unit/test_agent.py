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
    GeminiProvider,
    MockProvider,
    ProviderError,
    ProviderResponse,
    ToolCall,
    ToolDefinition,
    convert_chat_messages_to_gemini_contents,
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
        assert "rejected" in data["summary"] or "cancelled" in data["summary"]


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
    """task-factory agent --prompt executes single turn cleanly (with --mock-agent for deterministic testing)."""
    exit_code = main(["agent", "--mock-agent", "--prompt", "Show config"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Config source:" in captured.out or "Default repo:" in captured.out


def test_10_backward_compatibility_intake_unchanged(capsys):
    """Existing commands operate identically and do not require LLM credentials."""
    exit_code = main(["config", "show"])
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "TASK FACTORY CONFIGURATION" in captured.out


def test_11_gemini_tool_declaration_conversion():
    """ToolDefinition converts accurately into Gemini-compatible function declaration."""
    from task_factory.agent import convert_tool_definition_to_gemini_declaration

    tool = ToolDefinition(
        name="test_tool",
        description="A test tool description",
        parameters_schema={
            "type": "object",
            "properties": {"repo_id": {"type": "string"}},
            "required": ["repo_id"],
        },
    )
    decl = convert_tool_definition_to_gemini_declaration(tool)
    assert decl["name"] == "test_tool"
    assert decl["description"] == "A test tool description"
    assert decl["parameters"]["type"] == "object"
    assert "repo_id" in decl["parameters"]["properties"]


def test_12_parse_gemini_function_calls_direct_attribute():
    """parse_gemini_function_calls parses response.function_calls attribute cleanly."""
    from task_factory.agent import parse_gemini_function_calls

    mock_resp = MagicMock()
    call1 = MagicMock()
    call1.name = "inspect_repo"
    call1.args = {"repo_id": "click"}
    call1.id = "call_123"

    call2 = MagicMock()
    call2.name = "list_tasks"
    call2.args = {}
    call2.id = "call_456"

    mock_resp.function_calls = [call1, call2]

    tool_calls = parse_gemini_function_calls(mock_resp)
    assert len(tool_calls) == 2
    assert tool_calls[0].call_id == "call_123"
    assert tool_calls[0].action_name == "inspect_repo"
    assert tool_calls[0].arguments == {"repo_id": "click"}
    assert tool_calls[1].call_id == "call_456"
    assert tool_calls[1].action_name == "list_tasks"


def test_13_parse_gemini_function_calls_candidate_parts():
    """parse_gemini_function_calls parses candidate parts when function_calls is absent."""
    from task_factory.agent import parse_gemini_function_calls

    mock_resp = MagicMock()
    mock_resp.function_calls = None

    part = MagicMock()
    part.function_call.name = "discover_features"
    part.function_call.args = {"repo_id": "click"}
    part.function_call.id = "cand_call_1"

    cand = MagicMock()
    cand.content.parts = [part]
    mock_resp.candidates = [cand]

    tool_calls = parse_gemini_function_calls(mock_resp)
    assert len(tool_calls) == 1
    assert tool_calls[0].call_id == "cand_call_1"
    assert tool_calls[0].action_name == "discover_features"
    assert tool_calls[0].arguments == {"repo_id": "click"}


def test_14_non_interactive_mutation_rejection(test_config):
    """Non-interactive mode safely rejects confirmation-required actions without executing."""
    provider = MockProvider(
        scripted_responses=[
            ProviderResponse(
                content="Generating specs",
                tool_calls=[ToolCall(call_id="call_spec", action_name="generate_specs", arguments={"repo_id": "click"})],
            ),
            ProviderResponse(content="Operation was rejected because confirmation was missing."),
        ]
    )
    registry = ActionRegistry(config=test_config)

    with patch.object(registry, "execute_action") as mock_exec:
        session = AgentSession(provider=provider, registry=registry)
        # Pass confirm_callback=None (as in non-interactive single-prompt execution)
        reply = session.send_user_message("Generate specs", confirm_callback=None)

        assert reply == "Operation was rejected because confirmation was missing."
        mock_exec.assert_not_called()

        tool_msgs = [m for m in session.messages if m.role == "tool"]
        assert len(tool_msgs) == 1
        data = json.loads(tool_msgs[0].content)
        assert data["success"] is False
        assert "no interactive confirmation mechanism is available" in data["summary"]


def test_15_schema_validation_unknown_action(test_config):
    """ActionRegistry rejects unknown action names with structured error."""
    registry = ActionRegistry(config=test_config)
    res = registry.execute_action("arbitrary_unknown_shell_cmd", {})
    assert res.success is False
    assert "Unknown action" in res.summary
    assert "not registered" in res.error


def test_16_schema_validation_missing_required_arg(test_config):
    """ActionRegistry rejects missing required schema arguments."""
    registry = ActionRegistry(config=test_config)
    # inspect_repo requires 'repo_id'
    res = registry.execute_action("inspect_repo", {})
    assert res.success is False
    assert "Missing required argument: 'repo_id'" in res.error


def test_17_schema_validation_unexpected_arg(test_config):
    """ActionRegistry rejects unexpected arguments not defined in schema."""
    registry = ActionRegistry(config=test_config)
    res = registry.execute_action("inspect_repo", {"repo_id": "click", "malicious_override": "rm -rf /"})
    assert res.success is False
    assert "Unexpected argument(s)" in res.error
    assert "malicious_override" in res.error


def test_18_schema_validation_invalid_type(test_config):
    """ActionRegistry rejects invalid argument types."""
    registry = ActionRegistry(config=test_config)
    # validate_tasks fast_baseline expects boolean
    res = registry.execute_action("validate_tasks", {"fast_baseline": "not_a_boolean"})
    assert res.success is False
    assert "must be a boolean" in res.error


def test_19_gemini_history_conversion_with_tools_and_responses():
    """convert_chat_messages_to_gemini_contents accurately preserves function_call and function_response."""
    from task_factory.agent import convert_chat_messages_to_gemini_contents

    messages = [
        ChatMessage(role="system", content="System instruction"),
        ChatMessage(role="user", content="Inspect repo"),
        ChatMessage(
            role="assistant",
            content="I will inspect it",
            tool_calls=[ToolCall(call_id="call_inspect_1", action_name="inspect_repo", arguments={"repo_id": "click"})],
        ),
        ChatMessage(
            role="tool",
            content=json.dumps({"action_name": "inspect_repo", "success": True, "data": {"modules": 5}}),
            tool_call_id="call_inspect_1",
        ),
        ChatMessage(role="assistant", content="The repo has 5 modules."),
    ]

    contents = convert_chat_messages_to_gemini_contents(messages)
    assert len(contents) == 4  # System prompt skipped in contents

    # 1. User text
    assert contents[0]["role"] == "user"
    assert contents[0]["parts"][0]["text"] == "Inspect repo"

    # 2. Model call
    assert contents[1]["role"] == "model"
    assert contents[1]["parts"][0]["text"] == "I will inspect it"
    assert contents[1]["parts"][1]["function_call"]["name"] == "inspect_repo"
    assert contents[1]["parts"][1]["function_call"]["args"] == {"repo_id": "click"}
    assert contents[1]["parts"][1]["function_call"]["id"] == "call_inspect_1"

    # 3. User function response
    assert contents[2]["role"] == "user"
    fn_resp = contents[2]["parts"][0]["function_response"]
    assert fn_resp["name"] == "inspect_repo"
    assert fn_resp["id"] == "call_inspect_1"
    assert fn_resp["response"]["data"]["modules"] == 5

    # 4. Final model text
    assert contents[3]["role"] == "model"
    assert contents[3]["parts"][0]["text"] == "The repo has 5 modules."


def test_20_multi_round_tool_cycles(test_config):
    """AgentSession executes multiple consecutive tool-call rounds before returning final answer."""
    provider = MockProvider(
        scripted_responses=[
            # Round 1: call show_config
            ProviderResponse(
                content="Checking config first",
                tool_calls=[ToolCall(call_id="call_1", action_name="show_config", arguments={})],
            ),
            # Round 2: call list_tasks
            ProviderResponse(
                content="Now listing tasks",
                tool_calls=[ToolCall(call_id="call_2", action_name="list_tasks", arguments={})],
            ),
            # Final text turn
            ProviderResponse(content="Completed both checks successfully!"),
        ]
    )
    registry = ActionRegistry(config=test_config)
    session = AgentSession(provider=provider, registry=registry, max_tool_rounds=5)

    reply = session.send_user_message("Check config and tasks")
    assert reply == "Completed both checks successfully!"

    # Verify message sequence
    roles = [m.role for m in session.messages]
    assert roles == [
        "system",
        "user",
        "assistant",  # Round 1 call
        "tool",       # Round 1 result
        "assistant",  # Round 2 call
        "tool",       # Round 2 result
        "assistant",  # Final text
    ]


def test_21_max_tool_rounds_limit_prevention(test_config):
    """AgentSession safely stops and warns when max_tool_rounds limit is reached."""
    # An infinite loop where model always requests another tool call
    provider = MockProvider(
        scripted_responses=[
            ProviderResponse(
                content="Calling tool again",
                tool_calls=[ToolCall(call_id=f"call_{i}", action_name="show_config", arguments={})],
            )
            for i in range(10)
        ]
    )
    registry = ActionRegistry(config=test_config)
    session = AgentSession(provider=provider, registry=registry, max_tool_rounds=3)

    reply = session.send_user_message("Run endless loop")
    assert "Reached maximum tool execution rounds limit (3)" in reply


def test_22_malformed_function_call_handling(test_config):
    """Malformed function call arguments are rejected fail-closed without crashing."""
    from task_factory.agent import parse_gemini_function_calls

    mock_resp = MagicMock()
    # Direct function_call with invalid JSON string args
    bad_call = MagicMock()
    bad_call.name = "inspect_repo"
    bad_call.args = "{invalid_json: 123"
    bad_call.id = "bad_call_1"

    mock_resp.function_calls = [bad_call]
    tool_calls = parse_gemini_function_calls(mock_resp)

    assert len(tool_calls) == 1
    assert "__parse_error__" in tool_calls[0].arguments

    # Now verify AgentSession records the parse error cleanly
    provider = MockProvider(
        scripted_responses=[
            ProviderResponse(content="Calling tool", tool_calls=tool_calls),
            ProviderResponse(content="Handled parse error safely."),
        ]
    )
    registry = ActionRegistry(config=test_config)
    session = AgentSession(provider=provider, registry=registry)

    reply = session.send_user_message("Run tool")
    assert reply == "Handled parse error safely."

    tool_msg = [m for m in session.messages if m.role == "tool"][0]
    data = json.loads(tool_msg.content)
    assert data["success"] is False
    assert "Invalid JSON in function arguments" in data["error"]


def test_23_extract_gemini_system_instruction():
    """extract_gemini_system_instruction extracts and joins system messages cleanly."""
    from task_factory.agent import extract_gemini_system_instruction

    messages = [
        ChatMessage(role="system", content="You are a helpful assistant."),
        ChatMessage(role="user", content="Hello"),
        ChatMessage(role="system", content="Follow strict security guidelines."),
    ]
    extracted = extract_gemini_system_instruction(messages)
    assert extracted == "You are a helpful assistant.\n\nFollow strict security guidelines."

    # When no system message exists
    no_sys = [ChatMessage(role="user", content="Hello")]
    assert extract_gemini_system_instruction(no_sys) is None


def test_24_gemini_provider_passes_system_instruction_to_config():
    """GeminiProvider passes system_instruction via types.GenerateContentConfig."""
    import sys

    # Create mock google.genai modules
    mock_google = MagicMock()
    mock_genai = MagicMock()
    mock_types = MagicMock()
    mock_client = MagicMock()
    mock_google.genai = mock_genai
    mock_genai.types = mock_types
    mock_genai.Client.return_value = mock_client

    mock_resp = MagicMock()
    mock_resp.text = "System instruction received"
    mock_resp.function_calls = None
    mock_client.models.generate_content.return_value = mock_resp

    with patch.dict(sys.modules, {"google": mock_google, "google.genai": mock_genai, "google.genai.types": mock_types}):
        provider = GeminiProvider(api_key="test_secret_key_123")
        messages = [
            ChatMessage(role="system", content="System invariant instructions"),
            ChatMessage(role="user", content="Test prompt"),
        ]
        resp = provider.generate_chat_response(messages, available_tools=[])
        assert resp.content == "System instruction received"

        # Verify GenerateContentConfig was invoked with system_instruction
        mock_types.GenerateContentConfig.assert_called_once()
        config_call_kwargs = mock_types.GenerateContentConfig.call_args.kwargs
        assert config_call_kwargs.get("system_instruction") == "System invariant instructions"

        # Verify contents passed to generate_content do NOT contain system message
        client_call_kwargs = mock_client.models.generate_content.call_args.kwargs
        passed_contents = client_call_kwargs.get("contents")
        for c in passed_contents:
            assert c["role"] in ("user", "model")
            assert c["role"] != "system"


def test_25_missing_genai_sdk_raises_provider_error():
    """Missing canonical google-genai SDK raises clean ProviderError without legacy fallback."""
    import sys

    # Simulate google.genai not being importable
    with patch.dict(sys.modules, {"google.genai": None}):
        provider = GeminiProvider(api_key="test_key")
        with pytest.raises(ProviderError) as exc_info:
            provider.generate_chat_response([ChatMessage(role="user", content="hi")], [])

        assert "The canonical Google GenAI SDK ('google-genai') is not installed" in str(exc_info.value)
        assert "pip install google-genai" in str(exc_info.value)


def test_26_api_key_masking_in_repr_and_exceptions():
    """GeminiProvider never leaks API keys in __repr__, __str__, or error messages."""
    secret_key = "AIzaSySecret123456789"
    provider = GeminiProvider(api_key=secret_key)

    # __repr__ and __str__ mask key
    assert secret_key not in repr(provider)
    assert secret_key not in str(provider)
    assert "***REDACTED***" in repr(provider)

    # Exception masking when client raises error containing the key
    import sys
    mock_google = MagicMock()
    mock_genai = MagicMock()
    mock_types = MagicMock()
    mock_client = MagicMock()
    mock_google.genai = mock_genai
    mock_genai.types = mock_types
    mock_genai.Client.return_value = mock_client
    mock_client.models.generate_content.side_effect = RuntimeError(f"Server rejected key {secret_key}")

    with patch.dict(sys.modules, {"google": mock_google, "google.genai": mock_genai, "google.genai.types": mock_types}):
        with pytest.raises(ProviderError) as exc_info:
            provider.generate_chat_response([ChatMessage(role="user", content="hi")], [])

        err_str = str(exc_info.value)
        assert secret_key not in err_str
        assert "***REDACTED***" in err_str


def test_27_multiple_function_calls_in_single_turn_merged(test_config):
    """Multiple tool calls in a turn execute and are merged into one user Content turn."""
    # Assistant emits 2 tool calls in 1 turn
    tc1 = ToolCall(call_id="call_1", action_name="show_config", arguments={})
    tc2 = ToolCall(call_id="call_2", action_name="list_tasks", arguments={})

    provider = MockProvider(
        scripted_responses=[
            ProviderResponse(content="Checking config and tasks", tool_calls=[tc1, tc2]),
            ProviderResponse(content="Done checking both!"),
        ]
    )
    registry = ActionRegistry(config=test_config)
    session = AgentSession(provider=provider, registry=registry)

    reply = session.send_user_message("Check all")
    assert reply == "Done checking both!"

    # Verify Gemini contents conversion merged both tool results into one alternating user Content
    gemini_contents = convert_chat_messages_to_gemini_contents(session.messages)

    # Role sequence should strictly alternate: user -> model -> user (merged responses) -> model
    roles = [c["role"] for c in gemini_contents]
    assert roles == ["user", "model", "user", "model"]

    # The 3rd Content (index 2) must contain exactly 2 function_response parts
    tool_content = gemini_contents[2]
    assert tool_content["role"] == "user"
    assert len(tool_content["parts"]) == 2
    assert "function_response" in tool_content["parts"][0]
    assert "function_response" in tool_content["parts"][1]
    assert tool_content["parts"][0]["function_response"]["id"] == "call_1"
    assert tool_content["parts"][1]["function_response"]["id"] == "call_2"


def test_28_unique_call_ids_generation_and_deduplication():
    """parse_gemini_function_calls handles missing, empty, and duplicate call IDs."""
    from task_factory.agent import parse_gemini_function_calls

    mock_resp = MagicMock()
    # Call 1: None id
    c1 = MagicMock()
    c1.name = "show_config"
    c1.id = None
    c1.args = {}

    # Call 2: empty id
    c2 = MagicMock()
    c2.name = "show_config"
    c2.id = "   "
    c2.args = {}

    # Call 3: duplicate id
    c3 = MagicMock()
    c3.name = "list_tasks"
    c3.id = "dup_id"
    c3.args = {}

    # Call 4: duplicate id
    c4 = MagicMock()
    c4.name = "list_tasks"
    c4.id = "dup_id"
    c4.args = {}

    mock_resp.function_calls = [c1, c2, c3, c4]
    parsed_calls = parse_gemini_function_calls(mock_resp)

    assert len(parsed_calls) == 4
    ids = [c.call_id for c in parsed_calls]
    # Verify every ID is non-empty and all IDs are strictly unique
    assert all(len(i) > 0 for i in ids)
    assert len(ids) == len(set(ids))


def test_29_agent_session_provider_error_and_empty_input(test_config):
    """AgentSession handles provider errors and empty user inputs gracefully."""
    # Test empty input
    registry = ActionRegistry(config=test_config)
    session = AgentSession(provider=MockProvider(), registry=registry)

    r_empty = session.send_user_message("   ")
    assert r_empty == "Please provide an instruction or question."

    # Test provider exception recovery
    failing_provider = MagicMock()
    failing_provider.generate_chat_response.side_effect = ProviderError("Quota exceeded")
    error_session = AgentSession(provider=failing_provider, registry=registry)

    r_err = error_session.send_user_message("Hello")
    assert "Model provider error: Quota exceeded" in r_err
    assert error_session.messages[-1].content == "Model provider error: Quota exceeded"


def test_30_list_tasks_nonexistent_dir_rejected(test_config):
    """list_tasks action rejects non-existent custom tasks directory."""
    registry = ActionRegistry(config=test_config)
    res = registry.execute_action("list_tasks", {"tasks_dir": "non_existent_dir_xyz_12345"})
    assert res.success is False
    assert "Tasks directory does not exist" in res.error


def test_31_provider_defaults_and_fail_closed_gemini(monkeypatch, capsys):
    """Bare CLI, chat, agent, and run_agent_repl default to mock offline, while explicit gemini fails closed."""
    from task_factory.agent.agent import run_agent_repl

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("REPOMIND_PROVIDER", raising=False)

    assert run_agent_repl(single_prompt="Show config") == 0
    out_repl = capsys.readouterr().out
    assert "Config source:" in out_repl or "Default repo:" in out_repl

    assert main(["chat", "--prompt", "Show config"]) == 0
    out_chat = capsys.readouterr().out
    assert "Config source:" in out_chat or "Default repo:" in out_chat

    assert main(["agent", "--prompt", "Show config"]) == 0
    out_agent = capsys.readouterr().out
    assert "Config source:" in out_agent or "Default repo:" in out_agent

    # Explicit --provider gemini without key must fail closed with no silent fallback
    assert main(["agent", "--provider", "gemini", "--prompt", "Show config"]) == 1
    err_gemini = capsys.readouterr().err
    assert "Agent Provider Error: Gemini API key is required" in err_gemini


def test_32_workspace_path_boundary_enforcement(tmp_path):
    """inspect_workspace and review_workspace confine paths to active workspace and reject traversals/symlink escapes."""
    ws_root = tmp_path / "workspace"
    valid_sub = ws_root / "subproj"
    outside_dir = tmp_path / "outside_secret"
    valid_sub.mkdir(parents=True)
    outside_dir.mkdir(parents=True)
    (valid_sub / "mod.py").write_text("def hello():\n    return 'ok'\n", encoding="utf-8")
    (outside_dir / "secret.py").write_text("SECRET = 'top_secret'\n", encoding="utf-8")

    cfg = TaskFactoryConfig(workspace_root=ws_root)
    registry = ActionRegistry(config=cfg)

    for action in ("inspect_workspace", "review_workspace"):
        # Valid relative path inside workspace
        ok_rel = registry.execute_action(action, {"path": "subproj"})
        assert ok_rel.success is True, f"{action} failed on valid relative path: {ok_rel.error}"

        # Valid absolute path inside workspace
        ok_abs = registry.execute_action(action, {"path": str(valid_sub)})
        assert ok_abs.success is True, f"{action} failed on valid in-workspace path: {ok_abs.error}"

        # Traversal with '..' escaping workspace root
        bad_trav = registry.execute_action(action, {"path": "../outside_secret"})
        assert bad_trav.success is False
        assert "Access denied" in bad_trav.error
        assert "outside" in bad_trav.error.lower()

        # Traversal with '..' to non-existent external location must also fail boundary check
        bad_trav_ne = registry.execute_action(action, {"path": "../nonexistent_escape"})
        assert bad_trav_ne.success is False
        assert "Access denied" in bad_trav_ne.error

        # External absolute path outside workspace root
        bad_ext = registry.execute_action(action, {"path": str(outside_dir)})
        assert bad_ext.success is False
        assert "Access denied" in bad_ext.error

        # Non-existent path strictly inside workspace
        bad_missing = registry.execute_action(action, {"path": "does_not_exist_inside"})
        assert bad_missing.success is False
        assert "does not exist" in bad_missing.error

        # Symlink inside workspace pointing outside workspace must be rejected
        escape_link = ws_root / f"link_{action}"
        symlink_created = False
        try:
            escape_link.symlink_to(outside_dir, target_is_directory=True)
            symlink_created = True
        except OSError:
            symlink_created = False

        if symlink_created:
            bad_link = registry.execute_action(action, {"path": escape_link.name})
            assert bad_link.success is False
            assert "Access denied" in bad_link.error
        else:
            # Verify symlink-resolution escape rejection even on unprivileged Windows hosts
            sim_link = ws_root / f"escape_sim_{action}"
            sim_link.mkdir(exist_ok=True)
            real_resolve = Path.resolve

            def _mock_resolve(path_obj: Path, strict: bool = False) -> Path:
                if path_obj.name == sim_link.name:
                    return outside_dir
                return real_resolve(path_obj, strict=strict)

            with patch.object(Path, "resolve", autospec=True, side_effect=_mock_resolve):
                bad_link_sim = registry.execute_action(action, {"path": sim_link.name})
                assert bad_link_sim.success is False
                assert "Access denied" in bad_link_sim.error


def test_33_validate_tasks_overwrite_protection_and_confirmation(test_config):
    """validate_tasks protects existing validation_report.json unless explicitly confirmed/authorized."""
    registry = ActionRegistry(config=test_config)
    mock_report = MagicMock()
    mock_report.summary = {
        "overall_status": "ALL_PASSED",
        "passed_tasks_count": 1,
        "total_tasks_evaluated": 1,
        "failed_tasks_count": 0,
    }
    mock_report.to_dict.return_value = {
        "report_id": "val_test_001",
        "summary": mock_report.summary,
        "task_results": [],
    }

    global_report = (test_config.workspace_root / "validation" / "validation_report.json").resolve()

    with patch("task_factory.validation.QualityValidationEngine.validate_all", return_value=mock_report) as mock_val:
        # 1. No existing report -> creates validation_report.json cleanly without blocking
        assert registry.requires_confirmation("validate_tasks", {}) is False
        res_create = registry.execute_action("validate_tasks", {"repo_id": "click"})
        assert res_create.success is True
        assert global_report.is_file()
        assert mock_val.call_count == 1

        # Plant sentinel content in existing validation_report.json
        sentinel = '{"sentinel": "do_not_clobber"}\n'
        global_report.write_text(sentinel, encoding="utf-8")

        # 2. Existing report without confirmation/overwrite=True -> blocked before running engine
        assert registry.requires_confirmation("validate_tasks", {}) is True
        res_no_overwrite = registry.execute_action("validate_tasks", {"repo_id": "click"})
        assert res_no_overwrite.success is False
        assert "Refusing to overwrite" in res_no_overwrite.error
        assert global_report.read_text(encoding="utf-8") == sentinel
        assert mock_val.call_count == 1

        # 3. Non-interactive AgentSession (confirm_callback=None) must reject even if tool passes overwrite=True
        non_interactive_provider = MockProvider(
            scripted_responses=[
                ProviderResponse(
                    content="Running validation",
                    tool_calls=[
                        ToolCall(
                            call_id="call_val_ni",
                            action_name="validate_tasks",
                            arguments={"repo_id": "click", "overwrite": True},
                        )
                    ],
                ),
                ProviderResponse(content="Rejected non-interactive overwrite."),
            ]
        )
        ni_session = AgentSession(provider=non_interactive_provider, registry=registry)
        ni_reply = ni_session.send_user_message("Validate tasks", confirm_callback=None)
        assert ni_reply == "Rejected non-interactive overwrite."
        assert global_report.read_text(encoding="utf-8") == sentinel
        assert mock_val.call_count == 1

        # 4. Cancelled interactive confirmation -> rejected cleanly, report preserved
        cancel_provider = MockProvider(
            scripted_responses=[
                ProviderResponse(
                    content="Running validation",
                    tool_calls=[
                        ToolCall(call_id="call_val_cancel", action_name="validate_tasks", arguments={"repo_id": "click"})
                    ],
                ),
                ProviderResponse(content="Validation overwrite cancelled."),
            ]
        )
        cancel_session = AgentSession(provider=cancel_provider, registry=registry)
        cancel_reply = cancel_session.send_user_message("Validate tasks", confirm_callback=lambda _: False)
        assert cancel_reply == "Validation overwrite cancelled."
        assert global_report.read_text(encoding="utf-8") == sentinel
        assert mock_val.call_count == 1

        # 5. Explicitly confirmed interactive execution -> succeeds and overwrites cleanly
        confirm_provider = MockProvider(
            scripted_responses=[
                ProviderResponse(
                    content="Running validation",
                    tool_calls=[
                        ToolCall(call_id="call_val_ok", action_name="validate_tasks", arguments={"repo_id": "click"})
                    ],
                ),
                ProviderResponse(content="Validation report updated."),
            ]
        )
        confirm_session = AgentSession(provider=confirm_provider, registry=registry)
        confirm_reply = confirm_session.send_user_message("Validate tasks", confirm_callback=lambda _: True)
        assert confirm_reply == "Validation report updated."
        assert mock_val.call_count == 2
        updated = json.loads(global_report.read_text(encoding="utf-8"))
        assert updated["report_id"] == "val_test_001"


def test_34_mock_provider_g3_explanation_accurate(test_config):
    """MockProvider G3 explanation accurately describes NOT_RUN when disabled and DiffScopedMutationEngine when enabled."""
    provider = MockProvider(config=test_config)
    resp = provider.generate_chat_response(
        messages=[ChatMessage(role="user", content="What are the quality gates?")],
        available_tools=[],
    )
    assert len(resp.tool_calls) == 0
    assert "G3 (Mutation Testing)" in resp.content
    assert "NOT_RUN" in resp.content
    assert "DiffScopedMutationEngine" in resp.content
    assert "--enable-mutation-testing" in resp.content
    assert "marks NOT_RUN or BLOCKED if no engine configured" not in resp.content


