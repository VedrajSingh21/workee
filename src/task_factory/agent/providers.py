"""
Model provider abstraction and implementations for Conversational Terminal Agent.
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional


class ProviderError(Exception):
    """Raised when model provider encounters an authentication, network, or schema error."""


@dataclass
class ToolCall:
    """Represents a structured action/tool call emitted by the model."""
    call_id: str
    action_name: str
    arguments: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ChatMessage:
    """Represents a message in the conversation history."""
    role: str  # "system", "user", "assistant", "tool"
    content: str
    tool_calls: Optional[List[ToolCall]] = None
    tool_call_id: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "role": self.role,
            "content": self.content,
        }
        if self.tool_calls:
            d["tool_calls"] = [tc.to_dict() for tc in self.tool_calls]
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        return d


@dataclass
class ProviderResponse:
    """Response returned from model provider."""
    content: str
    tool_calls: List[ToolCall] = field(default_factory=list)
    finish_reason: str = "stop"


@dataclass
class ToolDefinition:
    """Definition of a callable action tool."""
    name: str
    description: str
    parameters_schema: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class BaseLanguageModelProvider(ABC):
    """Abstract base class for all language model providers."""

    @abstractmethod
    def generate_chat_response(
        self,
        messages: List[ChatMessage],
        available_tools: List[ToolDefinition],
        temperature: float = 0.0,
    ) -> ProviderResponse:
        """Generates conversational response and/or tool calls."""
        pass


class MockProvider(BaseLanguageModelProvider):
    """
    Deterministic mock provider for automated tests and offline execution.
    Can be configured with scripted responses or intent-matching rules.
    """

    def __init__(
        self,
        scripted_responses: Optional[List[ProviderResponse]] = None,
        custom_rule_matcher: Optional[Callable[[List[ChatMessage]], Optional[ProviderResponse]]] = None,
    ):
        self.scripted_responses: List[ProviderResponse] = scripted_responses or []
        self.custom_rule_matcher = custom_rule_matcher
        self.call_history: List[List[ChatMessage]] = []

    def generate_chat_response(
        self,
        messages: List[ChatMessage],
        available_tools: List[ToolDefinition],
        temperature: float = 0.0,
    ) -> ProviderResponse:
        self.call_history.append(list(messages))

        if self.custom_rule_matcher:
            matched = self.custom_rule_matcher(messages)
            if matched is not None:
                return matched

        if self.scripted_responses:
            return self.scripted_responses.pop(0)

        # If the last message is from a tool, return conversational summary
        if messages and messages[-1].role == "tool":
            last_tool = messages[-1]
            try:
                res_data = json.loads(last_tool.content)
                summary_text = res_data.get("summary", "Tool executed successfully.")
            except Exception:
                summary_text = "Tool executed."
            return ProviderResponse(content=summary_text, tool_calls=[])

        # Default rule-based fallback based on last user message
        last_msg = messages[-1].content.lower() if messages else ""

        if "inspect" in last_msg or "inventory" in last_msg or "analyze" in last_msg:
            return ProviderResponse(
                content="I will inspect the repository AST and public API inventory.",
                tool_calls=[ToolCall(call_id="call_inspect", action_name="inspect_repo", arguments={"repo_id": "click"})],
            )
        elif "discover" in last_msg or "opportunit" in last_msg:
            return ProviderResponse(
                content="I will discover feature opportunities against the clean baseline.",
                tool_calls=[ToolCall(call_id="call_discover", action_name="discover_features", arguments={"repo_id": "click"})],
            )
        elif "spec" in last_msg:
            return ProviderResponse(
                content="I will generate task specifications for accepted opportunities.",
                tool_calls=[ToolCall(call_id="call_specs", action_name="generate_specs", arguments={"repo_id": "click"})],
            )
        elif "solution" in last_msg or "patch" in last_msg:
            return ProviderResponse(
                content="I will generate reference implementation patches.",
                tool_calls=[ToolCall(call_id="call_sol", action_name="generate_solutions", arguments={"repo_id": "click"})],
            )
        elif "test" in last_msg and "generate" in last_msg:
            return ProviderResponse(
                content="I will generate independent behavioral test suites.",
                tool_calls=[ToolCall(call_id="call_tests", action_name="generate_tests", arguments={"repo_id": "click"})],
            )
        elif "validate" in last_msg:
            return ProviderResponse(
                content="I will execute quality validation across benchmark tasks.",
                tool_calls=[ToolCall(call_id="call_validate", action_name="validate_tasks", arguments={})],
            )
        elif "config" in last_msg:
            return ProviderResponse(
                content="I will display the current active configuration.",
                tool_calls=[ToolCall(call_id="call_config", action_name="show_config", arguments={})],
            )
        elif "list" in last_msg and "task" in last_msg:
            return ProviderResponse(
                content="I will list the available benchmark tasks.",
                tool_calls=[ToolCall(call_id="call_list_tasks", action_name="list_tasks", arguments={})],
            )
        elif "why" in last_msg and "fail" in last_msg:
            return ProviderResponse(
                content="I will explain why the task failed validation.",
                tool_calls=[ToolCall(call_id="call_explain", action_name="explain_failure", arguments={})],
            )

        return ProviderResponse(
            content=f"I understand your request. How can I assist you with Coding Task Factory?",
            tool_calls=[],
        )


def convert_tool_definition_to_gemini_declaration(tool_def: ToolDefinition) -> Dict[str, Any]:
    """
    Converts a ToolDefinition to a canonical Gemini-compatible FunctionDeclaration mapping.
    Compatible with both google-genai and google.generativeai function call specifications.
    """
    # Gemini function declarations expect: name, description, parameters schema
    return {
        "name": tool_def.name,
        "description": tool_def.description,
        "parameters": tool_def.parameters_schema,
    }


def parse_gemini_function_calls(response_obj: Any) -> List[ToolCall]:
    """
    Extracts structured ToolCall instances from a Gemini API response.
    Handles response.function_calls, candidate parts, and dict responses cleanly.
    Rejects missing function names, invalid JSON, and non-object arguments.
    """
    tool_calls: List[ToolCall] = []

    # Helper to parse arguments safely
    def _parse_args(args: Any) -> tuple[bool, Dict[str, Any], Optional[str]]:
        if args is None:
            return True, {}, None
        if isinstance(args, str):
            try:
                parsed = json.loads(args)
            except Exception as e:
                return False, {}, f"Invalid JSON in function arguments: {e}"
            if not isinstance(parsed, dict):
                return False, {}, f"Function arguments must be a JSON object, got {type(parsed).__name__}"
            return True, parsed, None
        if isinstance(args, dict):
            return True, dict(args), None
        return False, {}, f"Function arguments must be a dictionary or JSON object, got {type(args).__name__}"

    # 1. Direct function_calls attribute (e.g. google.genai response.function_calls)
    calls = getattr(response_obj, "function_calls", None)
    if calls:
        for idx, call in enumerate(calls):
            name = getattr(call, "name", None) or (call.get("name") if isinstance(call, dict) else "")
            name = str(name).strip() if name else ""
            call_id = getattr(call, "id", None) or getattr(call, "call_id", None) or f"call_{name or 'unnamed'}_{idx}"
            raw_args = getattr(call, "args", None) if not isinstance(call, dict) else call.get("args")
            
            valid, parsed_args, err = _parse_args(raw_args)
            if not valid:
                parsed_args = {"__parse_error__": err}
            elif not name:
                parsed_args = {"__parse_error__": "Function name is missing or empty."}

            tool_calls.append(ToolCall(call_id=str(call_id), action_name=name, arguments=parsed_args))
        return tool_calls

    # 2. Inspect candidates and parts (google.generativeai or raw response)
    candidates = getattr(response_obj, "candidates", None) or []
    for cand_idx, cand in enumerate(candidates):
        content = getattr(cand, "content", None)
        parts = getattr(content, "parts", None) or []
        for part_idx, part in enumerate(parts):
            fn_call = getattr(part, "function_call", None)
            if fn_call:
                name = getattr(fn_call, "name", "")
                name = str(name).strip() if name else ""
                call_id = getattr(fn_call, "id", None) or f"call_{name or 'unnamed'}_{cand_idx}_{part_idx}"
                raw_args = getattr(fn_call, "args", {})

                valid, parsed_args, err = _parse_args(raw_args)
                if not valid:
                    parsed_args = {"__parse_error__": err}
                elif not name:
                    parsed_args = {"__parse_error__": "Function name is missing or empty."}

                tool_calls.append(ToolCall(call_id=str(call_id), action_name=name, arguments=parsed_args))

    return tool_calls


def convert_chat_messages_to_gemini_contents(messages: List[ChatMessage]) -> List[Any]:
    """
    Converts internal ChatMessage list to canonical Gemini Content objects / dicts.
    Preserves:
    - user text
    - assistant text
    - assistant function_call parts
    - tool / function_response parts
    """
    contents: List[Any] = []

    for msg in messages:
        if msg.role == "system":
            # In Gemini generate_content, system instructions are handled via system_instruction config,
            # or prepended as user context.
            continue
        elif msg.role == "user":
            contents.append({
                "role": "user",
                "parts": [{"text": msg.content}],
            })
        elif msg.role == "assistant":
            parts: List[Dict[str, Any]] = []
            if msg.content:
                parts.append({"text": msg.content})
            if msg.tool_calls:
                for tc in msg.tool_calls:
                    fn_part = {
                        "name": tc.action_name,
                        "args": tc.arguments,
                    }
                    if tc.call_id:
                        fn_part["id"] = tc.call_id
                    parts.append({"function_call": fn_part})
            if parts:
                contents.append({
                    "role": "model",
                    "parts": parts,
                })
        elif msg.role == "tool":
            # Tool results correspond to function_response parts
            response_content: Dict[str, Any] = {}
            if msg.content:
                try:
                    response_content = json.loads(msg.content)
                except Exception:
                    response_content = {"output": msg.content}
            
            # Map action_name if stored in response
            action_name = response_content.get("action_name", "tool_result")
            fn_resp_part: Dict[str, Any] = {
                "name": action_name,
                "response": response_content,
            }
            if msg.tool_call_id:
                fn_resp_part["id"] = msg.tool_call_id

            contents.append({
                "role": "user",
                "parts": [{"function_response": fn_resp_part}],
            })

    return contents


class GeminiProvider(BaseLanguageModelProvider):
    """
    Google Gemini model provider with structured tool / function calling support.
    Interacts via Google GenAI SDK (google.genai or google.generativeai).
    """

    def __init__(self, api_key: Optional[str] = None, model_name: str = "gemini-2.5-flash"):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not self.api_key:
            raise ProviderError(
                "Gemini API key is required. Set the GEMINI_API_KEY environment variable."
            )
        self.model_name = model_name

    def generate_chat_response(
        self,
        messages: List[ChatMessage],
        available_tools: List[ToolDefinition],
        temperature: float = 0.0,
    ) -> ProviderResponse:
        # Build tool declarations
        declarations = [convert_tool_definition_to_gemini_declaration(t) for t in available_tools]

        try:
            # 1. Try google.genai (Current GenAI SDK)
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=self.api_key)

            # Build config with function declarations and disabled automatic function calling
            config = types.GenerateContentConfig(
                temperature=temperature,
                tools=[types.Tool(function_declarations=declarations)] if declarations else None,
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True) if declarations else None,
            )

            # Build structured contents preserving user, model, function_call, and function_response
            contents = convert_chat_messages_to_gemini_contents(messages)
            resp = client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=config,
            )

            tool_calls = parse_gemini_function_calls(resp)
            text_content = resp.text if hasattr(resp, "text") and resp.text else ""
            return ProviderResponse(content=text_content, tool_calls=tool_calls)

        except ImportError:
            # 2. Fall back to google.generativeai if installed
            try:
                import google.generativeai as gai
                from google.generativeai.types import content_types

                gai.configure(api_key=self.api_key)
                model = gai.GenerativeModel(
                    self.model_name,
                    tools=[{"function_declarations": declarations}] if declarations else None,
                )
                contents = convert_chat_messages_to_gemini_contents(messages)
                resp = model.generate_content(
                    contents,
                    generation_config={"temperature": temperature},
                )

                tool_calls = parse_gemini_function_calls(resp)
                try:
                    text_content = resp.text or ""
                except Exception:
                    text_content = ""
                return ProviderResponse(content=text_content, tool_calls=tool_calls)
            except Exception as exc:
                raise ProviderError(f"Failed to communicate with Gemini API: {exc}")
        except Exception as exc:
            raise ProviderError(f"Failed to communicate with Gemini API: {exc}")


def get_provider(
    provider_name: str = "mock",
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    mock_responses: Optional[List[ProviderResponse]] = None,
) -> BaseLanguageModelProvider:
    """Factory helper to obtain a configured model provider instance."""
    p_name = provider_name.lower().strip()
    if p_name == "mock":
        return MockProvider(scripted_responses=mock_responses)
    elif p_name in ("gemini", "google"):
        return GeminiProvider(api_key=api_key, model_name=model_name or "gemini-2.5-flash")
    else:
        raise ProviderError(f"Unknown or unsupported model provider: {provider_name}")
