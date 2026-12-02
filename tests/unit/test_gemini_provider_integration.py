"""
Comprehensive unit and mock integration test suite for GeminiProvider.
Verifies multi-turn context retention, structured tool calling, safety policies,
error handling (429, 401, timeout, network), and no silent fallback to MOCK.
"""

from __future__ import annotations

import json
import os
import sys
from unittest.mock import MagicMock, patch

import pytest

from task_factory.agent.actions import ActionRegistry, ActionResult, ToolDefinition
from task_factory.agent.agent import AgentSession, run_agent_repl
from task_factory.agent.providers import (
    ChatMessage,
    GeminiProvider,
    MockProvider,
    ProviderError,
    ProviderResponse,
    ToolCall,
    convert_chat_messages_to_gemini_contents,
    convert_tool_definition_to_gemini_declaration,
    extract_gemini_system_instruction,
    get_provider,
    parse_gemini_function_calls,
)
from task_factory.config import TaskFactoryConfig


# ==============================================================================
# 1. Credentials & Configuration Tests
# ==============================================================================

def test_gemini_missing_api_key_raises_clean_error(monkeypatch):
    """GeminiProvider raises clear, actionable error when GEMINI_API_KEY is not set."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ProviderError) as exc_info:
        GeminiProvider(api_key=None)
    err = str(exc_info.value)
    assert "Gemini API key is required" in err
    assert "GEMINI_API_KEY" in err
    assert "$env:GEMINI_API_KEY" in err


def test_gemini_api_key_masking():
    """GeminiProvider strictly masks API key in repr and str to avoid credential leakage."""
    key = "AIzaSyTestSecretKey_987654321"
    provider = GeminiProvider(api_key=key)
    assert key not in repr(provider)
    assert key not in str(provider)
    assert "***REDACTED***" in repr(provider)


def test_gemini_configurable_model(monkeypatch):
    """GeminiProvider model is configurable via constructor or GEMINI_MODEL env var."""
    monkeypatch.setenv("GEMINI_MODEL", "gemini-1.5-pro")
    p1 = GeminiProvider(api_key="dummy_key")
    assert p1.model_name == "gemini-1.5-pro"

    p2 = GeminiProvider(api_key="dummy_key", model_name="gemini-2.5-flash")
    assert p2.model_name == "gemini-2.5-flash"


def test_gemini_client_configured_for_v1beta():
    """GeminiProvider configures genai.Client with http_options(api_version='v1beta') for function calling."""
    from google.genai import types

    mock_client = MagicMock()
    mock_resp = MagicMock()
    mock_resp.text = "Hello!"
    mock_resp.function_calls = None
    mock_resp.candidates = [MagicMock(finish_reason="STOP")]
    mock_client.models.generate_content.return_value = mock_resp

    with patch("google.genai.Client", return_value=mock_client) as mock_client_cls:
        provider = GeminiProvider(api_key="dummy_key", model_name="gemini-2.5-flash")
        assert provider.api_version == "v1beta"
        resp = provider.generate_chat_response([ChatMessage(role="user", content="hi")], [])
        assert resp.content == "Hello!"

        mock_client_cls.assert_called_once()
        _, kwargs = mock_client_cls.call_args
        assert "http_options" in kwargs
        assert kwargs["http_options"].api_version == "v1beta"


def test_get_provider_defaults_to_gemini(monkeypatch):
    """get_provider defaults to Gemini in production and does not silently fall back to MOCK."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    # Default without args should attempt Gemini and fail on missing key, not return Mock
    with pytest.raises(ProviderError) as exc_info:
        get_provider()
    assert "Gemini API key is required" in str(exc_info.value)


# ==============================================================================
# 2. General Conversation & Technical Q&A (Mocked API)
# ==============================================================================

def test_gemini_general_conversation_mocked():
    """GeminiProvider generates conversational replies for general programming questions without tools."""
    mock_client = MagicMock()
    mock_resp = MagicMock()
    mock_resp.text = "In Python, an AST (Abstract Syntax Tree) represents the grammatical structure of source code without concrete syntax details like commas and parentheses."
    mock_resp.function_calls = None
    mock_resp.candidates = [MagicMock(finish_reason="STOP")]
    mock_client.models.generate_content.return_value = mock_resp

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key", model_name="gemini-2.5-flash")
        messages = [
            ChatMessage(role="system", content="You are RepoMind."),
            ChatMessage(role="user", content="Explain the difference between AST and CST in Python."),
        ]
        resp = provider.generate_chat_response(messages, available_tools=[])

        assert "AST" in resp.content
        assert len(resp.tool_calls) == 0
        mock_client.models.generate_content.assert_called_once()


def test_gemini_conversational_turn_reproduction_hiii_and_how_are_you(tmp_path):
    """
    Regression test reproducing user interaction:
      Turn 1: 'Hiii' -> Genuine Gemini greeting
      Turn 2: 'how are you??' -> Genuine Gemini conversational response
    Confirms GeminiProvider is called, receives messages, and does NOT emit
    the generic canned fallback 'I understand your request. How can I assist you with Coding Task Factory?'.
    """
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    resp1 = MagicMock(
        text="Hello! How can I help you today?",
        function_calls=None,
        candidates=[MagicMock(finish_reason="STOP")],
    )
    resp2 = MagicMock(
        text="I'm doing well, thank you! Ready to help you with code or repository workflows. What's on your mind?",
        function_calls=None,
        candidates=[MagicMock(finish_reason="STOP")],
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [resp1, resp2]

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key", model_name="gemini-2.5-flash")
        session = AgentSession(provider=provider, registry=registry)

        # Turn 1
        r1 = session.send_user_message("Hiii")
        assert r1 == "Hello! How can I help you today?"
        assert "I understand your request" not in r1

        # Turn 2
        r2 = session.send_user_message("how are you??")
        assert "I'm doing well, thank you!" in r2
        assert "I understand your request" not in r2

        assert mock_client.models.generate_content.call_count == 2
        # Verify call 2 contents contain both user queries
        call2_contents = mock_client.models.generate_content.call_args_list[1].kwargs["contents"]
        text_blobs = [p.get("text") for c in call2_contents for p in c.get("parts", []) if p.get("text")]
        assert "Hiii" in text_blobs
        assert "how are you??" in text_blobs


# ==============================================================================
# 3. Dynamic Tool Calling & Multi-Turn Context (Mocked API)
# ==============================================================================

def test_gemini_dynamic_tool_calling_and_orchestration(tmp_path):
    """GeminiProvider proposes tool call; RepoMind executes it deterministically and passes observation back."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    # Turn 1: Model decides to call inspect_repo
    mock_fn_call = MagicMock()
    mock_fn_call.name = "inspect_repo"
    mock_fn_call.args = {"repo_id": "click"}
    mock_fn_call.id = "call_inspect_123"

    resp1 = MagicMock()
    resp1.text = "I will inspect repository click."
    resp1.function_calls = [mock_fn_call]
    resp1.candidates = [MagicMock(finish_reason="STOP")]

    # Turn 2: After observing tool output, model explains the findings
    resp2 = MagicMock()
    resp2.text = "I have inspected Click at its pinned commit. It exposes core classes including BaseCommand, Command, and Group."
    resp2.function_calls = None
    resp2.candidates = [MagicMock(finish_reason="STOP")]

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [resp1, resp2]

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        session = AgentSession(provider=provider, registry=registry, active_repo="click")

        # Mock action execution so we don't need real Git checkout in this unit test
        with patch.object(registry, "execute_action") as mock_exec:
            mock_exec.return_value = ActionResult(
                action_name="inspect_repo",
                success=True,
                summary="Static analysis complete: indexed 15 classes and 48 functions.",
                data={"classes": ["BaseCommand", "Command", "Group"]},
            )

            final_reply = session.send_user_message("Inspect the Click repository and summarize its classes.")

            assert "inspected Click" in final_reply
            assert mock_exec.call_count == 1
            assert mock_client.models.generate_content.call_count == 2

            # Verify conversation history has proper turn structure:
            # system -> user -> assistant (tool call) -> tool (observation) -> assistant (final answer)
            roles = [m.role for m in session.messages]
            assert roles == ["system", "user", "assistant", "tool", "assistant"]
            assert session.messages[2].tool_calls[0].action_name == "inspect_repo"
            assert session.messages[3].action_name == "inspect_repo"


def test_gemini_multi_turn_followup_context(tmp_path):
    """GeminiProvider maintains multi-turn context across sequential user turns."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    resp1 = MagicMock(text="We are currently analyzing the Click CLI framework.", function_calls=None, candidates=[MagicMock(finish_reason="STOP")])
    resp2 = MagicMock(text="Earlier we discussed Click, specifically its public command classes.", function_calls=None, candidates=[MagicMock(finish_reason="STOP")])

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [resp1, resp2]

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        session = AgentSession(provider=provider, registry=registry, active_repo="click")

        r1 = session.send_user_message("What repository are we looking at?")
        assert "Click" in r1

        r2 = session.send_user_message("What were we discussing earlier?")
        assert "Earlier we discussed Click" in r2

        # Second generate_content call must contain the full history of turn 1 and turn 2
        call2_kwargs = mock_client.models.generate_content.call_args_list[1].kwargs
        contents = call2_kwargs["contents"]
        # History: user -> model -> user
        assert len(contents) == 3
        assert contents[0]["parts"][0]["text"] == "What repository are we looking at?"
        assert contents[1]["parts"][0]["text"] == "We are currently analyzing the Click CLI framework."
        assert contents[2]["parts"][0]["text"] == "What were we discussing earlier?"


# ==============================================================================
# 4. Safety & Policy Controller Enforcement
# ==============================================================================

def test_gemini_mutating_action_requires_user_confirmation(tmp_path):
    """Mutating actions proposed by Gemini require interactive confirmation and can be declined safely."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    # Gemini proposes generate_specs (which modifies disk and requires confirmation)
    mock_fn_call = MagicMock()
    mock_fn_call.name = "generate_specs"
    mock_fn_call.args = {"repo_id": "click"}
    mock_fn_call.id = "call_specs_1"

    resp1 = MagicMock(text="Generating task specifications.", function_calls=[mock_fn_call], candidates=[MagicMock(finish_reason="STOP")])
    resp2 = MagicMock(text="Specification generation was cancelled by the user.", function_calls=None, candidates=[MagicMock(finish_reason="STOP")])

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [resp1, resp2]

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        session = AgentSession(provider=provider, registry=registry)

        # Confirm callback that returns False (user declines)
        def decline_confirm(prompt: str) -> bool:
            return False

        reply = session.send_user_message("Generate task specifications for Click", confirm_callback=decline_confirm)
        assert "cancelled by the user" in reply

        # Tool message recorded in history shows rejection
        tool_msgs = [m for m in session.messages if m.role == "tool"]
        assert len(tool_msgs) == 1
        data = json.loads(tool_msgs[0].content)
        assert data["success"] is False
        assert "declined confirmation" in data["summary"]


def test_gemini_non_interactive_mutation_fails_closed(tmp_path):
    """In non-interactive mode (confirm_callback=None), mutating actions proposed by Gemini fail closed."""
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    mock_fn_call = MagicMock()
    mock_fn_call.name = "generate_specs"
    mock_fn_call.args = {"repo_id": "click"}
    mock_fn_call.id = "call_specs_2"

    resp1 = MagicMock(text="Generating specs.", function_calls=[mock_fn_call], candidates=[MagicMock(finish_reason="STOP")])
    resp2 = MagicMock(text="Operation cannot proceed without interactive confirmation.", function_calls=None, candidates=[MagicMock(finish_reason="STOP")])

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [resp1, resp2]

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        session = AgentSession(provider=provider, registry=registry)

        reply = session.send_user_message("Generate specs", confirm_callback=None)
        assert "cannot proceed without interactive confirmation" in reply

        tool_msgs = [m for m in session.messages if m.role == "tool"]
        assert len(tool_msgs) == 1
        data = json.loads(tool_msgs[0].content)
        assert data["success"] is False
        assert "requires explicit user confirmation" in data["summary"]


# ==============================================================================
# 5. Error Classification & Handling Tests
# ==============================================================================

def test_gemini_quota_exhaustion_429():
    """GeminiProvider translates HTTP 429 / RESOURCE_EXHAUSTED into clear ProviderError."""
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = Exception("429 Resource has been exhausted (e.g. check quota).")

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        with pytest.raises(ProviderError) as exc_info:
            provider.generate_chat_response([ChatMessage(role="user", content="hi")], [])
        err = str(exc_info.value)
        assert "quota exhausted (HTTP 429)" in err


def test_gemini_auth_failure_401():
    """GeminiProvider translates HTTP 401 / 403 into clear authentication error."""
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = Exception("400 API_KEY_INVALID: API key not valid.")

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="invalid_dummy_key")
        with pytest.raises(ProviderError) as exc_info:
            provider.generate_chat_response([ChatMessage(role="user", content="hi")], [])
        err = str(exc_info.value)
        assert "authentication failed" in err
        assert "invalid_dummy_key" not in err  # Secret must be redacted


def test_gemini_timeout():
    """GeminiProvider translates network timeout into clear timeout error."""
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = Exception("Deadline exceeded; request timed out.")

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        with pytest.raises(ProviderError) as exc_info:
            provider.generate_chat_response([ChatMessage(role="user", content="hi")], [])
        err = str(exc_info.value)
        assert "timed out" in err


def test_gemini_network_connection_failure():
    """GeminiProvider translates connection errors into clean network error."""
    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = Exception("Failed to connect to host: DNS resolution failed.")

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        with pytest.raises(ProviderError) as exc_info:
            provider.generate_chat_response([ChatMessage(role="user", content="hi")], [])
        err = str(exc_info.value)
        assert "network connection failure" in err


def test_gemini_safety_block_handled_gracefully():
    """When Gemini response is blocked by safety filters, provider returns informative reply without crashing."""
    mock_client = MagicMock()
    mock_resp = MagicMock()
    mock_resp.text = ""
    mock_resp.function_calls = None
    mock_resp.candidates = [MagicMock(finish_reason="SAFETY")]
    mock_client.models.generate_content.return_value = mock_resp

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        resp = provider.generate_chat_response([ChatMessage(role="user", content="unsafe prompt")], [])
        assert "blocked by safety filters" in resp.content
        assert resp.finish_reason == "safety"


def test_gemini_edge_cases_unknown_tool_malformed_and_oversized(tmp_path):
    """
    Verifies that unknown tools, malformed arguments, oversized arguments (>100k chars),
    and repeated identical tool calls are trapped deterministically without unhandled exceptions.
    """
    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    # 1. Unknown tool
    tc_unknown = ToolCall(call_id="call_unk", action_name="nonexistent_factory_action", arguments={})
    p_unknown = MockProvider(
        scripted_responses=[
            ProviderResponse(content="", tool_calls=[tc_unknown]),
            ProviderResponse(content="Handled unknown tool."),
        ]
    )
    s1 = AgentSession(provider=p_unknown, registry=registry)
    reply1 = s1.send_user_message("invoke nonexistent")
    assert reply1 == "Handled unknown tool."
    tool_msgs = [m for m in s1.messages if m.role == "tool"]
    assert len(tool_msgs) == 1
    assert "Unknown action: nonexistent_factory_action" in tool_msgs[0].content

    # 2. Malformed arguments (__parse_error__)
    tc_malformed = ToolCall(
        call_id="call_bad",
        action_name="show_config",
        arguments={"__parse_error__": "Invalid JSON in function arguments: Unterminated string"},
    )
    p_malformed = MockProvider(
        scripted_responses=[
            ProviderResponse(content="", tool_calls=[tc_malformed]),
            ProviderResponse(content="Handled malformed args."),
        ]
    )
    s2 = AgentSession(provider=p_malformed, registry=registry)
    reply2 = s2.send_user_message("trigger bad json")
    assert reply2 == "Handled malformed args."
    tool_msgs = [m for m in s2.messages if m.role == "tool"]
    assert len(tool_msgs) == 1
    assert "Invalid JSON in function arguments" in tool_msgs[0].content

    # 3. Oversized argument string and payload (>16k payload / >4k string)
    oversized_payload = "x" * 20_000
    tc_oversized_payload = ToolCall(
        call_id="call_over_pay",
        action_name="inspect_repo",
        arguments={"repo_id": oversized_payload},
    )
    p_oversized = MockProvider(
        scripted_responses=[
            ProviderResponse(content="", tool_calls=[tc_oversized_payload]),
            ProviderResponse(content="Handled oversized payload."),
        ]
    )
    s3 = AgentSession(provider=p_oversized, registry=registry)
    reply3 = s3.send_user_message("inspect oversized payload")
    assert reply3 == "Handled oversized payload."
    tool_msgs = [m for m in s3.messages if m.role == "tool"]
    assert len(tool_msgs) == 1
    assert "exceeds maximum allowed limit" in tool_msgs[0].content or "exceeds maximum allowed length" in tool_msgs[0].content

    # String length limit specifically (5,000 chars exceeds 4,096 chars limit within 16k payload)
    long_str = "x" * 5000
    tc_long_str = ToolCall(
        call_id="call_long",
        action_name="inspect_repo",
        arguments={"repo_id": long_str},
    )
    p_long = MockProvider(
        scripted_responses=[
            ProviderResponse(content="", tool_calls=[tc_long_str]),
            ProviderResponse(content="Handled long string."),
        ]
    )
    s3b = AgentSession(provider=p_long, registry=registry)
    s3b.send_user_message("inspect long string")
    tool_msgs_b = [m for m in s3b.messages if m.role == "tool"]
    assert len(tool_msgs_b) == 1
    assert "exceeds maximum allowed length" in tool_msgs_b[0].content

    # 4. Repeated identical tool calls in the same turn
    tc_rep1 = ToolCall(call_id="call_dup_1", action_name="show_config", arguments={})
    tc_rep2 = ToolCall(call_id="call_dup_2", action_name="show_config", arguments={})
    p_repeat = MockProvider(
        scripted_responses=[
            ProviderResponse(content="", tool_calls=[tc_rep1, tc_rep2]),
            ProviderResponse(content="Handled duplicate tools."),
        ]
    )
    s4 = AgentSession(provider=p_repeat, registry=registry)
    reply4 = s4.send_user_message("show config twice")
    assert reply4 == "Handled duplicate tools."
    tool_msgs = [m for m in s4.messages if m.role == "tool"]
    assert len(tool_msgs) == 2
    assert tool_msgs[0].tool_call_id == "call_dup_1"
    assert tool_msgs[1].tool_call_id == "call_dup_2"

    # 5. Tool call count limit per turn (MAX_TOOL_CALLS_PER_TURN = 8)
    ten_calls = [
        ToolCall(call_id=f"call_{i}", action_name="show_config", arguments={})
        for i in range(10)
    ]
    p_capped = MockProvider(
        scripted_responses=[
            ProviderResponse(content="", tool_calls=ten_calls),
            ProviderResponse(content="Handled capped tool calls."),
        ]
    )
    s5 = AgentSession(provider=p_capped, registry=registry)
    reply5 = s5.send_user_message("execute ten calls")
    assert reply5 == "Handled capped tool calls."
    tool_msgs5 = [m for m in s5.messages if m.role == "tool"]
    assert len(tool_msgs5) == 10
    # First 8 calls execute normally
    assert "TASK FACTORY CONFIGURATION" in tool_msgs5[0].content or "Config source:" in tool_msgs5[0].content or "default_repo" in tool_msgs5[0].content
    # Calls 8 and 9 (indices 8, 9) are rejected due to per-turn cap
    assert "exceeded maximum allowed tool calls per turn (8)" in tool_msgs5[8].content
    assert "exceeded maximum allowed tool calls per turn (8)" in tool_msgs5[9].content

    # 6. Tool response size truncation (MAX_TOOL_RESPONSE_BYTES = 32768)
    from task_factory.agent.agent import serialize_tool_result_bounded
    huge_data = {"key": "v" * 50_000}
    huge_res = ActionResult(
        action_name="inspect_repo",
        success=True,
        summary="Inspection complete.",
        data=huge_data,
    )
    serialized = serialize_tool_result_bounded(huge_res)
    assert len(serialized.encode("utf-8")) < 32768
    assert "Data truncated" in serialized
    assert "truncated" in json.loads(serialized)["data"]
    assert tool_msgs[1].tool_call_id == "call_dup_2"


# ==============================================================================
# 6. Function-Calling Reliability, Client Lifecycle & Transport Retry Tests
# ==============================================================================

def test_gemini_function_call_only_response_emits_no_sdk_text_warning(caplog):
    """
    Real SDK GenerateContentResponse containing only a function_call part must
    not invoke .text or emit 'non-text parts' warnings, and must ignore thought-only text parts.
    """
    import logging
    from google.genai import types

    sdk_resp = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(text="Internal thinking trace", thought=True),
                        types.Part(
                            function_call=types.FunctionCall(
                                id="fc_only_1",
                                name="inspect_workspace",
                                args={},
                            )
                        ),
                    ],
                ),
            )
        ]
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = sdk_resp

    with caplog.at_level(logging.WARNING, logger="google_genai"):
        with patch("google.genai.Client", return_value=mock_client):
            provider = GeminiProvider(api_key="dummy_key")
            resp = provider.generate_chat_response([ChatMessage(role="user", content="check branch")], [])

    assert resp.content == ""
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].call_id == "fc_only_1"
    assert resp.tool_calls[0].action_name == "inspect_workspace"
    assert not any("non-text parts" in rec.message for rec in caplog.records)


def test_gemini_thought_only_parts_ignored_in_final_text():
    """Extracts user-visible text directly from candidate parts while ignoring thought=True parts."""
    from google.genai import types

    sdk_resp = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(text="Secret chain-of-thought", thought=True),
                        types.Part(text="Branch is main."),
                    ],
                ),
            )
        ]
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = sdk_resp

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        resp = provider.generate_chat_response([ChatMessage(role="user", content="branch?")], [])

    assert resp.content == "Branch is main."
    assert "Secret chain-of-thought" not in resp.content


def test_gemini_function_call_followed_by_response_and_final_text(tmp_path):
    """
    End-to-end round trip using real google.genai.types.GenerateContentResponse objects:
    Turn 1 (function_call only) -> RepoMind execution -> Turn 2 (function_response -> final text).
    Verifies Round 2 contents pass google.genai._transformers.t_contents validation.
    """
    from google.genai import _transformers as t
    from google.genai import types

    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    resp_round1 = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            function_call=types.FunctionCall(
                                id="fc_cfg_1",
                                name="show_config",
                                args={},
                            )
                        )
                    ],
                ),
            )
        ]
    )
    resp_round2 = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Default repository is click.")],
                ),
            )
        ]
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [resp_round1, resp_round2]

    with patch("google.genai.Client", return_value=mock_client) as mock_client_cls:
        provider = GeminiProvider(api_key="dummy_key")
        session = AgentSession(provider=provider, registry=registry)
        reply = session.send_user_message("Show active configuration")

        assert reply == "Default repository is click."
        # Client instantiated once and reused across both rounds
        mock_client_cls.assert_called_once()
        assert mock_client.models.generate_content.call_count == 2

        round2_contents = mock_client.models.generate_content.call_args_list[1].kwargs["contents"]
        transformed = t.t_contents(round2_contents)
        assert [c.role for c in transformed] == ["user", "model", "user"]
        assert transformed[1].parts[0].function_call.id == "fc_cfg_1"
        assert transformed[2].parts[0].function_response.id == "fc_cfg_1"
        assert transformed[2].parts[0].function_response.name == "show_config"

        session.close()
        mock_client.close.assert_called_once()


def test_gemini_multiple_function_calls_and_thought_signature_preserved(tmp_path):
    """
    Multiple function calls and thought_signature bytes returned in one real SDK response
    are preserved, executed, merged into one user turn, and validated cleanly.
    """
    from google.genai import _transformers as t
    from google.genai import types

    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    resp_round1 = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            function_call=types.FunctionCall(
                                id="fc_multi_1",
                                name="show_config",
                                args={},
                            ),
                            thought_signature=b"sig_alpha",
                        ),
                        types.Part(
                            function_call=types.FunctionCall(
                                id="fc_multi_2",
                                name="list_tasks",
                                args={},
                            ),
                            thought_signature=b"sig_beta",
                        ),
                    ],
                ),
            )
        ]
    )
    resp_round2 = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Checked config and listed tasks.")],
                ),
            )
        ]
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [resp_round1, resp_round2]

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        session = AgentSession(provider=provider, registry=registry)
        reply = session.send_user_message("Show config and list tasks")

        assert reply == "Checked config and listed tasks."
        round2_contents = mock_client.models.generate_content.call_args_list[1].kwargs["contents"]
        transformed = t.t_contents(round2_contents)
        assert [c.role for c in transformed] == ["user", "model", "user"]
        assert len(transformed[1].parts) == 2
        assert transformed[1].parts[0].thought_signature == b"sig_alpha"
        assert transformed[1].parts[1].thought_signature == b"sig_beta"
        assert len(transformed[2].parts) == 2
        assert transformed[2].parts[0].function_response.id == "fc_multi_1"
        assert transformed[2].parts[1].function_response.id == "fc_multi_2"


def test_gemini_transient_disconnect_retried_and_succeeds():
    """
    Transient transport disconnect (httpx.RemoteProtocolError) triggers bounded retry,
    resets the disconnected client pool, and succeeds within max 2 retries.
    """
    try:
        import httpx
    except ImportError:
        import httpx2 as httpx
    from google.genai import types

    ok_resp = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Recovered after disconnect.")],
                ),
            )
        ]
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        httpx.RemoteProtocolError("Server disconnected without sending a response."),
        httpx.ConnectError("Temporary connect error"),
        ok_resp,
    ]

    with patch("google.genai.Client", return_value=mock_client), patch("time.sleep") as mock_sleep:
        provider = GeminiProvider(api_key="dummy_key", max_retries=2, retry_backoff_seconds=0.1)
        resp = provider.generate_chat_response([ChatMessage(role="user", content="hello")], [])

    assert resp.content == "Recovered after disconnect."
    assert mock_client.models.generate_content.call_count == 3
    assert mock_client.close.call_count == 2
    assert mock_sleep.call_count == 2


def test_gemini_exhausted_retries_and_non_retryable_errors_separated():
    """
    Exhausted transport retries fail cleanly with redacted key; auth/invalid-request/parsing
    errors are never retried and parsing errors are distinct from transport errors.
    """
    try:
        import httpx
    except ImportError:
        import httpx2 as httpx

    secret_key = "AIzaSySecretKey_DisconnectTest_999"

    # 1. Exhausted retries (1 initial + 2 retries = 3 calls)
    mock_client_disc = MagicMock()
    mock_client_disc.models.generate_content.side_effect = httpx.RemoteProtocolError(
        f"Server disconnected without sending a response. key={secret_key}"
    )

    with patch("google.genai.Client", return_value=mock_client_disc), patch("time.sleep"):
        provider = GeminiProvider(api_key=secret_key, max_retries=2, retry_backoff_seconds=0.05)
        with pytest.raises(ProviderError) as exc_info:
            provider.generate_chat_response([ChatMessage(role="user", content="hi")], [])

    assert mock_client_disc.models.generate_content.call_count == 3
    err_msg = str(exc_info.value)
    assert "transport disconnect" in err_msg
    assert secret_key not in err_msg
    assert "***REDACTED***" in err_msg

    # 2. HTTP 400 invalid argument must NOT be retried
    mock_client_400 = MagicMock()
    mock_client_400.models.generate_content.side_effect = Exception("400 INVALID_ARGUMENT: bad schema")
    with patch("google.genai.Client", return_value=mock_client_400):
        provider2 = GeminiProvider(api_key="dummy_key", max_retries=2, retry_backoff_seconds=0.05)
        with pytest.raises(ProviderError) as exc_400:
            provider2.generate_chat_response([ChatMessage(role="user", content="hi")], [])
    assert mock_client_400.models.generate_content.call_count == 1
    assert "rejected the request" in str(exc_400.value)

    # 3. Response parsing error must NOT be retried and must not be classified as transport error
    mock_client_parse = MagicMock()
    mock_client_parse.models.generate_content.return_value = MagicMock()
    with (
        patch("google.genai.Client", return_value=mock_client_parse),
        patch("task_factory.agent.providers.parse_gemini_function_calls", side_effect=RuntimeError("corrupt part payload")),
    ):
        provider3 = GeminiProvider(api_key="dummy_key", max_retries=2, retry_backoff_seconds=0.05)
        with pytest.raises(ProviderError) as exc_parse:
            provider3.generate_chat_response([ChatMessage(role="user", content="hi")], [])
    assert mock_client_parse.models.generate_content.call_count == 1
    assert "Gemini response parsing error" in str(exc_parse.value)


def test_gemini_retry_never_executes_mutating_action_twice(tmp_path):
    """
    When Round 1 proposes a confirmed mutating action and Round 2 hits a transient disconnect
    before recovering on retry, the RepoMind action executes strictly ONCE.
    """
    try:
        import httpx
    except ImportError:
        import httpx2 as httpx
    from google.genai import types

    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    resp_call = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            function_call=types.FunctionCall(
                                id="fc_mut_1",
                                name="generate_specs",
                                args={"repo_id": "click"},
                            )
                        )
                    ],
                ),
            )
        ]
    )
    resp_final = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Generated specs once safely.")],
                ),
            )
        ]
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [
        resp_call,
        httpx.RemoteProtocolError("Server disconnected without sending a response."),
        resp_final,
    ]

    with (
        patch("google.genai.Client", return_value=mock_client),
        patch("time.sleep"),
        patch.object(registry, "execute_action") as mock_exec,
    ):
        mock_exec.return_value = ActionResult(
            action_name="generate_specs",
            success=True,
            summary="Generated specs.",
            data={"specs_count": 1},
        )
        provider = GeminiProvider(api_key="dummy_key", max_retries=2, retry_backoff_seconds=0.01)
        session = AgentSession(provider=provider, registry=registry)
        reply = session.send_user_message("Generate specs for click", confirm_callback=lambda _: True)

    assert reply == "Generated specs once safely."
    assert mock_exec.call_count == 1
    assert mock_client.models.generate_content.call_count == 3


def test_gemini_malformed_args_not_replayed_as_valid_args(tmp_path):
    """
    Malformed function arguments returned by Gemini are flagged cleanly and NEVER replayed
    back to Gemini as synthetic {'__parse_error__': ...} tool arguments.
    """
    from google.genai import types

    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    bad_call = MagicMock()
    bad_call.name = "show_config"
    bad_call.args = "{unterminated_json"
    bad_call.id = "bad_fc_1"

    resp_bad = MagicMock()
    resp_bad.candidates = []
    resp_bad.function_calls = [bad_call]
    resp_bad.text = ""

    resp_ok = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Recovered from malformed arguments.")],
                ),
            )
        ]
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [resp_bad, resp_ok]

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        session = AgentSession(provider=provider, registry=registry)
        reply = session.send_user_message("Show configuration")

    assert reply == "Recovered from malformed arguments."
    round2_contents = mock_client.models.generate_content.call_args_list[1].kwargs["contents"]
    model_fn_call = round2_contents[1]["parts"][0]["function_call"]
    assert "__parse_error__" not in model_fn_call["args"]
    assert model_fn_call["args"] == {}
    tool_resp = round2_contents[2]["parts"][0]["function_response"]
    assert tool_resp["response"]["success"] is False
    assert "Invalid JSON in function arguments" in tool_resp["response"]["error"]


def test_gemini_read_only_workspace_git_status_inspection(tmp_path):
    """
    Read-only Git branch and working-tree status inspection runs inspect_workspace
    without confirmation and returns accurate git_state to Gemini.
    """
    from google.genai import types
    from task_factory.git import run_git

    # Initialize isolated temporary git repo with one untracked file
    run_git(["init", "-b", "feature/audit-test"], cwd=tmp_path)
    run_git(["config", "user.email", "test@example.com"], cwd=tmp_path)
    run_git(["config", "user.name", "Test User"], cwd=tmp_path)
    (tmp_path / "README.md").write_text("# Audit Repo\n", encoding="utf-8")
    run_git(["add", "README.md"], cwd=tmp_path)
    run_git(["commit", "-m", "initial"], cwd=tmp_path)
    (tmp_path / "dirty.txt").write_text("modified", encoding="utf-8")

    cfg = TaskFactoryConfig(workspace_root=tmp_path)
    registry = ActionRegistry(config=cfg)

    resp_round1 = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            function_call=types.FunctionCall(
                                id="fc_ws_1",
                                name="inspect_workspace",
                                args={},
                            )
                        )
                    ],
                ),
            )
        ]
    )
    resp_round2 = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                finish_reason=types.FinishReason.STOP,
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Branch is feature/audit-test with 1 modified/untracked file.")],
                ),
            )
        ]
    )

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = [resp_round1, resp_round2]

    with patch("google.genai.Client", return_value=mock_client):
        provider = GeminiProvider(api_key="dummy_key")
        session = AgentSession(provider=provider, registry=registry)
        # confirm_callback=None proves read-only action executes without confirmation
        reply = session.send_user_message("What is the current Git branch and working-tree status?", confirm_callback=None)

    assert "feature/audit-test" in reply
    tool_msgs = [m for m in session.messages if m.role == "tool"]
    assert len(tool_msgs) == 1
    tool_payload = json.loads(tool_msgs[0].content)
    assert tool_payload["success"] is True
    assert tool_payload["data"]["git_state"]["branch"] == "feature/audit-test"
    assert tool_payload["data"]["git_state"]["is_clean"] is False
    assert tool_payload["data"]["git_state"]["modified_files"] == 1


# ==============================================================================
# 7. Optional Live API Test (Only when GEMINI_API_KEY is present)
# ==============================================================================

def test_gemini_live_api_if_configured():
    """Executes live Gemini API call ONLY if real GEMINI_API_KEY is set in environment."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key or key.strip() in ("", "dummy", "test"):
        pytest.skip("GEMINI_API_KEY not configured in environment. Skipping live API turn.")

    provider = GeminiProvider(api_key=key, model_name=os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"))
    try:
        messages = [
            ChatMessage(role="system", content="You are RepoMind. Reply in one short sentence."),
            ChatMessage(role="user", content="Hello! What are you?"),
        ]
        resp = provider.generate_chat_response(messages, available_tools=[])
        assert len(resp.content) > 0
        assert key not in resp.content
    finally:
        provider.close()
