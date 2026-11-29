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
from .providers import BaseLanguageModelProvider, ChatMessage, ProviderResponse, ToolCall, get_provider


@dataclass
class AgentSession:
    """Manages active conversation session, message context, and safety rules."""

    provider: BaseLanguageModelProvider
    registry: ActionRegistry
    messages: List[ChatMessage] = field(default_factory=list)
    system_prompt: str = (
        "You are the Coding Task Factory conversational agent. "
        "You help users inspect repositories, discover feature opportunities, "
        "generate task specifications, solutions, and tests, and validate benchmark tasks. "
        "You operate exclusively by invoking registered tools for any factory operations. "
        "Always be concise, precise, and transparent."
    )

    def __post_init__(self):
        if not self.messages:
            self.messages.append(ChatMessage(role="system", content=self.system_prompt))

    def send_user_message(
        self,
        user_input: str,
        confirm_callback: Optional[Callable[[str], bool]] = None,
    ) -> str:
        """Processes a user message, performs model turn(s), executes tools, and returns final reply."""
        self.messages.append(ChatMessage(role="user", content=user_input))

        tools = self.registry.get_tool_definitions()
        response: ProviderResponse = self.provider.generate_chat_response(
            messages=self.messages,
            available_tools=tools,
        )

        # Handle tool calls if returned
        if response.tool_calls:
            assistant_msg = ChatMessage(
                role="assistant",
                content=response.content,
                tool_calls=response.tool_calls,
            )
            self.messages.append(assistant_msg)

            for tc in response.tool_calls:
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
                    )
                )

            # Generate second turn with tool results
            second_resp = self.provider.generate_chat_response(
                messages=self.messages,
                available_tools=tools,
            )
            self.messages.append(ChatMessage(role="assistant", content=second_resp.content))
            return second_resp.content

        # Simple assistant text response
        self.messages.append(ChatMessage(role="assistant", content=response.content))
        return response.content


def run_agent_repl(
    provider_name: str = "mock",
    api_key: Optional[str] = None,
    config: Optional[TaskFactoryConfig] = None,
    single_prompt: Optional[str] = None,
) -> int:
    """Runs interactive REPL or single-prompt agent query."""
    cfg = config or load_config()
    provider = get_provider(provider_name=provider_name, api_key=api_key)
    registry = ActionRegistry(config=cfg)
    session = AgentSession(provider=provider, registry=registry)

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

    print("============================================================")
    print("CODING TASK FACTORY: CONVERSATIONAL AGENT")
    print(f"Provider: {provider_name.upper()} | Model: default | Deterministic Mode")
    print("Type 'exit', 'quit', or Ctrl+C to exit.")
    print("============================================================")

    while True:
        try:
            sys.stdout.write("\nagent> ")
            sys.stdout.flush()
            user_input = sys.stdin.readline()
            if not user_input:
                break
            line = user_input.strip()
            if not line:
                continue
            if line.lower() in ("exit", "quit", ":q"):
                print("Exiting agent session. Goodbye!")
                break

            reply = session.send_user_message(line, confirm_callback=interactive_confirm)
            print(f"\n{reply}")

        except KeyboardInterrupt:
            print("\nSession interrupted. Exiting.")
            break
        except Exception as exc:
            print(f"\nError: {exc}", file=sys.stderr)

    return 0
