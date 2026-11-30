"""
Conversational terminal agent session loop and execution orchestration.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from task_factory.config import TaskFactoryConfig, load_config

from .actions import ActionRegistry, ActionResult
from .providers import (
    BaseLanguageModelProvider,
    ChatMessage,
    ProviderError,
    ProviderResponse,
    ToolCall,
    extract_context_from_messages,
    get_provider,
)


@dataclass
class AgentSession:
    """Manages active conversation session, message context, and safety rules."""

    provider: BaseLanguageModelProvider
    registry: ActionRegistry
    messages: List[ChatMessage] = field(default_factory=list)
    max_tool_rounds: int = 5
    active_repo: Optional[str] = None
    last_commit_sha: Optional[str] = None
    system_prompt: str = (
        "You are RepoMind, an intelligent repository engineering and coding task factory agent. "
        "You help users inspect repositories, analyze code, "
        "discover feature opportunities, generate benchmark tasks, "
        "and validate results. "
        "You operate exclusively by invoking registered tools for any factory operations. "
        "Always be concise, precise, and transparent."
    )

    def __post_init__(self):
        if not self.messages:
            self.messages.append(ChatMessage(role="system", content=self.system_prompt))
        if not self.active_repo:
            self.active_repo = getattr(self.registry.config, "default_repo", "click")
        if hasattr(self.provider, "default_repo") and not getattr(self.provider, "default_repo", None):
            setattr(self.provider, "default_repo", self.active_repo)
        if hasattr(self.provider, "config"):
            setattr(self.provider, "config", self.registry.config)

    def send_user_message(
        self,
        user_input: str,
        confirm_callback: Optional[Callable[[str], bool]] = None,
    ) -> str:
        """
        Processes a user message, performs model turns, executes tools,
        supports multi-round tool calling cycles up to max_tool_rounds,
        and returns final reply.
        """
        clean_input = user_input.strip() if user_input else ""
        if not clean_input:
            return "Please provide an instruction or question."

        self.messages.append(ChatMessage(role="user", content=clean_input))

        # Update active repository and commit context from conversation history
        extracted_repo, extracted_commit = extract_context_from_messages(
            self.messages, default_repo=self.active_repo or "click"
        )
        if extracted_repo:
            self.active_repo = extracted_repo
            if hasattr(self.provider, "default_repo"):
                setattr(self.provider, "default_repo", self.active_repo)
        if extracted_commit:
            self.last_commit_sha = extracted_commit

        tools = self.registry.get_tool_definitions()
        rounds_executed = 0

        while rounds_executed < self.max_tool_rounds:
            rounds_executed += 1
            try:
                response: ProviderResponse = self.provider.generate_chat_response(
                    messages=self.messages,
                    available_tools=tools,
                )
            except Exception as exc:
                err_msg = f"Model provider error: {exc}"
                self.messages.append(ChatMessage(role="assistant", content=err_msg))
                return err_msg

            # If no tool calls emitted, record assistant message and return content
            if not response.tool_calls:
                self.messages.append(ChatMessage(role="assistant", content=response.content))
                return response.content

            # Record assistant turn containing the tool calls
            assistant_msg = ChatMessage(
                role="assistant",
                content=response.content,
                tool_calls=response.tool_calls,
            )
            self.messages.append(assistant_msg)

            # Execute every tool call emitted in this turn
            for tc in response.tool_calls:
                # Check for malformed arguments flagged during parsing
                if isinstance(tc.arguments, dict) and "__parse_error__" in tc.arguments:
                    err_msg = tc.arguments["__parse_error__"]
                    malformed_res = ActionResult(
                        action_name=tc.action_name or "unknown",
                        success=False,
                        summary=f"Failed to execute action '{tc.action_name}': {err_msg}",
                        data={},
                        error=err_msg,
                    )
                    self.messages.append(
                        ChatMessage(
                            role="tool",
                            content=json.dumps(malformed_res.to_dict()),
                            tool_call_id=tc.call_id,
                            action_name=tc.action_name,
                        )
                    )
                    continue

                # Check confirmation policy
                if self.registry.requires_confirmation(tc.action_name):
                    if confirm_callback is None:
                        # Non-interactive mode without confirmation callback MUST safely reject
                        cancel_res = ActionResult(
                            action_name=tc.action_name,
                            success=False,
                            summary=(
                                f"Action '{tc.action_name}' was rejected: operation modifies state and "
                                "requires explicit user confirmation, but no interactive confirmation mechanism is available."
                            ),
                            data={},
                            error="Non-interactive execution cannot approve confirmation-required operations.",
                        )
                        self.messages.append(
                            ChatMessage(
                                role="tool",
                                content=json.dumps(cancel_res.to_dict()),
                                tool_call_id=tc.call_id,
                                action_name=tc.action_name,
                            )
                        )
                        continue

                    confirm_prompt = (
                        f"Action '{tc.action_name}' will modify factory state with arguments: {tc.arguments}. "
                        "Proceed? [y/N]: "
                    )
                    confirmed = False
                    try:
                        confirmed = confirm_callback(confirm_prompt)
                    except Exception:
                        confirmed = False

                    if not confirmed:
                        cancel_res = ActionResult(
                            action_name=tc.action_name,
                            success=False,
                            summary=f"Action '{tc.action_name}' was rejected: user declined confirmation.",
                            data={},
                            error="User rejected confirmation.",
                        )
                        self.messages.append(
                            ChatMessage(
                                role="tool",
                                content=json.dumps(cancel_res.to_dict()),
                                tool_call_id=tc.call_id,
                                action_name=tc.action_name,
                            )
                        )
                        continue

                # Execute action
                res = self.registry.execute_action(tc.action_name, tc.arguments)
                self.messages.append(
                    ChatMessage(
                        role="tool",
                        content=json.dumps(res.to_dict()),
                        tool_call_id=tc.call_id,
                        action_name=tc.action_name,
                    )
                )

        # Loop ended because max_tool_rounds reached
        limit_msg = (
            f"Reached maximum tool execution rounds limit ({self.max_tool_rounds}). "
            "Stopping execution to prevent runaway loops."
        )
        self.messages.append(ChatMessage(role="assistant", content=limit_msg))
        return limit_msg


def run_agent_repl(
    provider_name: str = "mock",
    api_key: Optional[str] = None,
    config: Optional[TaskFactoryConfig] = None,
    single_prompt: Optional[str] = None,
) -> int:
    """Runs interactive REPL or single-prompt agent query."""
    cfg = config or load_config()
    try:
        provider = get_provider(provider_name=provider_name, api_key=api_key)
    except ProviderError as exc:
        print(f"Agent Provider Error: {exc}", file=sys.stderr)
        return 1

    registry = ActionRegistry(config=cfg)
    session = AgentSession(
        provider=provider,
        registry=registry,
        active_repo=cfg.default_repo,
    )

    def interactive_confirm(prompt: str) -> bool:
        sys.stdout.write(prompt)
        sys.stdout.flush()
        try:
            line = sys.stdin.readline()
            return line.strip().lower() in ("y", "yes")
        except (KeyboardInterrupt, EOFError):
            return False

    if single_prompt:
        # Non-interactive single query: pass confirm_callback=None so mutation actions safely reject
        reply = session.send_user_message(single_prompt, confirm_callback=None)
        print(reply)
        return 0

    banner = (
        "╭──────────────────────────────────────────────╮\n"
        "│                  RepoMind                    │\n"
        "│       Repository Intelligence & Task Factory │\n"
        "╰──────────────────────────────────────────────╯\n\n"
        "Welcome to RepoMind!\n\n"
        "I can help you inspect repositories, analyze code,\n"
        "discover opportunities, generate benchmark tasks,\n"
        "and validate results.\n\n"
        "Type 'help' for commands or 'exit' to close.\n"
    )
    print(banner)

    while True:
        try:
            sys.stdout.write("repomind> ")
            sys.stdout.flush()
            user_input = sys.stdin.readline()
            if not user_input:
                break
            line = user_input.strip()
            if not line:
                continue
            lower_line = line.lower()
            if lower_line in ("exit", "quit", ":q"):
                print("Exiting RepoMind session. Goodbye!")
                break
            if lower_line == "help":
                help_text = (
                    "\nRepoMind Interactive Conversational Session Help:\n"
                    "  You can ask questions or give instructions naturally, for example:\n"
                    "    - 'inspect repository click'\n"
                    "    - 'discover feature opportunities for click'\n"
                    "    - 'list benchmark tasks'\n"
                    "    - 'show project configuration'\n"
                    "    - 'validate tasks'\n\n"
                    "  Built-in REPL Commands:\n"
                    "    help       Show this help message\n"
                    "    commands   List all available factory actions\n"
                    "    status     Display active session and configuration status\n"
                    "    clear      Clear terminal screen\n"
                    "    exit/quit  Exit the conversational agent\n\n"
                    "  Safety Rules:\n"
                    "    - Any state-modifying action requires explicit confirmation [y/N].\n"
                    "    - Arbitrary shell execution is strictly disallowed.\n"
                )
                print(help_text)
                continue
            if lower_line == "commands":
                commands_text = (
                    "\nAvailable RepoMind Factory Actions:\n"
                    "  intake              Clone or fetch approved repository at immutable commit\n"
                    "  inspect_repository  Static AST code analysis and inventory\n"
                    "  discover_features   Discover extension points and feature opportunities\n"
                    "  generate_specs      Generate structured benchmark task specifications\n"
                    "  generate_solutions  Synthesize minimal reference patch solutions\n"
                    "  generate_tests      Generate behavioral test suites & Oracle verification\n"
                    "  validate_tasks      Run comprehensive G0-G6 quality validation gates\n"
                    "  list_tasks          Inspect packaged benchmark tasks\n"
                    "  show_configuration  View active project configuration and paths\n"
                )
                print(commands_text)
                continue
            if lower_line == "status":
                cfg_src = getattr(cfg, "config_source", None) or "Default Settings"
                status_text = (
                    f"\nRepoMind Session Status:\n"
                    f"  Provider:         {provider_name.upper()}\n"
                    f"  Config Source:    {cfg_src}\n"
                    f"  Active Repo:      {session.active_repo}\n"
                    f"  Default Repo:     {cfg.default_repo}\n"
                    f"  Intake Dir:       {cfg.intake_dir}\n"
                    f"  Tasks Dir:        {cfg.tasks_dir}\n"
                    f"  Messages Count:   {len(session.messages)}\n"
                )
                print(status_text)
                continue
            if lower_line == "clear":
                import os
                os.system("cls" if os.name == "nt" else "clear")
                continue

            reply = session.send_user_message(line, confirm_callback=interactive_confirm)
            print(f"\n{reply}\n")

        except KeyboardInterrupt:
            print("\nSession interrupted. Exiting.")
            break
        except Exception as exc:
            print(f"\nError: {exc}", file=sys.stderr)

    return 0
