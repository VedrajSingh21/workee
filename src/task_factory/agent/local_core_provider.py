"""A learned local dispatcher connected to Workee's actual specialist tools.

Model outputs are not arbitrary tool arguments. Only predefined read-only routes
are constructed here, and the existing ActionRegistry/AgentSession remains the
authority boundary. Explicit exact plan application is a deterministic command.
"""
from __future__ import annotations

import json
import re
from typing import Any, List, Optional, Protocol

from task_factory.model.router import CoreRouter, RoutePrediction, ROLE_ACTION
from task_factory.intelligence.github_ingest import is_github_url, validate_github_url
from .providers import BaseLanguageModelProvider, ChatMessage, ProviderResponse, ToolCall, ToolDefinition

_URL_RE = re.compile(r"https://github\.com/[^\s<>\"')]+", re.IGNORECASE)
_APPLY_RE = re.compile(r"apply improvement ([a-f0-9]{64})(?: (with tests))?",re.IGNORECASE)


class Router(Protocol):
    def predict(self,text:str) -> RoutePrediction: ...


class WorkeeCoreProvider(BaseLanguageModelProvider):
    """No external model calls. Route via learned weights and return real tool facts."""
    def __init__(self, router: Router | None = None, name: str = "Workee Core"):
        self.router=router or CoreRouter.load()
        self.name=name
        self.session_state: dict[str,Any]={}
        self.default_repo="click"
        self.config: Any=None
        self.retriever: Any=None

    def generate_chat_response(self,messages: List[ChatMessage],
                               available_tools: Optional[List[ToolDefinition]]=None,
                               temperature: float=0.0,system_prompt: str|None=None)->ProviderResponse:
        allowed={t.name for t in available_tools or []}
        if messages and messages[-1].role=="tool":
            # No model-generated success claims. Only actual structured result.
            try:
                result=json.loads(messages[-1].content)
                return ProviderResponse(content=f"{self.name} · {'completed' if result.get('success') else 'not completed'}\n{result.get('summary','No verified summary returned.')}")
            except (json.JSONDecodeError,TypeError):
                return ProviderResponse(content="Tool returned no readable verified result.")
        text=next((m.content.strip() for m in reversed(messages) if m.role=="user"),"")
        if not text or len(text)>2000:
            return ProviderResponse(content="Provide one concise repository task (up to 2,000 characters).")
        # Exact user command, not a classifier-issued mutating action. Session
        # still prompts for interactive confirmation of the cached plan.
        exact=_APPLY_RE.fullmatch(text)
        if exact:
            # The user explicitly names the reviewed plan and whether to test.
            if "apply_improvement" not in allowed:
                return ProviderResponse(content="Exact plan application isn't available in this session.")
            return ProviderResponse(tool_calls=[ToolCall(call_id="core-explicit-plan",action_name="apply_improvement",
                                                        arguments={"plan_id":exact.group(1).lower(),"run_tests":bool(exact.group(2))})])
        choice=self.router.predict(text)
        if not choice.accepted or choice.action not in ROLE_ACTION.values():
            return ProviderResponse(content=f"{self.name} abstained ({choice.reason}; score {choice.confidence:.2f}). Ask for architecture, code quality, tests, gaps, simulated users, a team audit or an improvement preview. No tool was run.")
        target=self.session_state.get("active_target_label") or "."
        match=_URL_RE.search(text)
        try:
            if match:
                url=match.group(0).rstrip(".,;:!?")
                canonical,_,_=validate_github_url(url)
                target=canonical.removesuffix(".git")
            elif "://" in text or "git@" in text:
                return ProviderResponse(content="Specify a standard public GitHub repository URL or select a local checkout with workee cto.")
            if is_github_url(str(target)):
                validate_github_url(str(target))
        except ValueError:
            return ProviderResponse(content="Invalid GitHub repository URL. No action was run.")
        action=choice.action
        assert action is not None
        # Architecture and test generation tools are local-only. For a URL the
        # shared team audit provides both reports without executing cloned code.
        if is_github_url(str(target)) and action in ("explain_project","generate_local_tests"):
            action="team_audit"
        if action not in allowed:
            return ProviderResponse(content=f"{self.name} selected {choice.owner}, but its tool isn't available. No action was run.")
        arguments:dict[str,Any]={"target":str(target)}
        if action=="generate_local_tests":
            arguments.update(write=False,run_tests=False)
        return ProviderResponse(content=f"{self.name} routed to {choice.owner} ({choice.confidence:.2f}); read-only proposal.",
                                tool_calls=[ToolCall(call_id="core-role",action_name=action,arguments=arguments)])
