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


class GeminiProvider(BaseLanguageModelProvider):
    """Google Gemini model provider using google-genai or google.generativeai SDK."""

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
        try:
            from google import genai
            client = genai.Client(api_key=self.api_key)
            # Format prompts and call API if needed
            resp = client.models.generate_content(
                model=self.model_name,
                contents=[m.content for m in messages if m.role in ("user", "assistant")],
            )
            return ProviderResponse(content=resp.text or "", tool_calls=[])
        except ImportError:
            try:
                import google.generativeai as gai
                gai.configure(api_key=self.api_key)
                model = gai.GenerativeModel(self.model_name)
                resp = model.generate_content([m.content for m in messages if m.role in ("user", "assistant")])
                return ProviderResponse(content=resp.text or "", tool_calls=[])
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
