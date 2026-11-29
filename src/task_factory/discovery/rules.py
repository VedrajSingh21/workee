"""
Rule-based capability hypothesis generator.
"""

from __future__ import annotations

from dataclasses import dataclass
from task_factory.discovery.models import DiscoverySignal


@dataclass(frozen=True)
class CapabilityHypothesis:
    """A deterministic hypothesis proposing a feature capability based on source signals."""

    hypothesis_id: str
    title: str
    capability_category: str
    target_api: str
    expected_user_behavior: str
    why_valuable: str
    triggering_signals: list[str]
    verification_preconditions: list[str]
    scope_boundary: str


class HypothesisRuleEngine:
    """
    Evaluates signals against discovery rules to produce candidate hypotheses.
    """

    def generate_hypotheses(self, signals: list[DiscoverySignal]) -> list[CapabilityHypothesis]:
        hypotheses: list[CapabilityHypothesis] = []
        signal_map = {s.signal_id: s for s in signals}

        # Rule 1: Option Dependency / Requirement Coupling
        if "SIG_EP_click_Option_declaration_and_attributes" in signal_map:
            hypotheses.append(
                CapabilityHypothesis(
                    hypothesis_id="HYP_OPTION_DEPENDENT",
                    title="Declarative Dependent Options (requires)",
                    capability_category="OPTION_VALIDATION",
                    target_api="click.Option",
                    expected_user_behavior=(
                        "Allow options to declare prerequisite partner options via requires=['other_opt']. "
                        "When an option is explicitly supplied by user (COMMANDLINE, ENVIRONMENT, or PROMPT) "
                        "but its required partner has not been supplied (source is None or DEFAULT), "
                        "raise a BadOptionUsage error. Dependencies are directional and cycles are validated."
                    ),
                    why_valuable=(
                        "Modern CLIs frequently have flags that only make sense in conjunction with other flags "
                        "(e.g., --output-format requires --output-file). Currently developers must manually check "
                        "this in individual command callbacks with custom boilerplate."
                    ),
                    triggering_signals=[
                        "SIG_EP_click_Option_declaration_and_attributes",
                        "SIG_INIT_Option",
                    ],
                    verification_preconditions=[
                        "Option.__init__ must not already possess a 'requires' or 'depends_on' parameter.",
                        "Command.parse_args and handle_parse_result must not already execute inter-option dependency validation.",
                        "Check that ParameterSource distinction (COMMANDLINE/ENVVAR vs DEFAULT) is respected.",
                    ],
                    scope_boundary="Bounded to click.core.Option.__init__ and click.core.Command.parse_args cross-option validation loop.",
                )
            )

        # Rule 2: Negatable Boolean Flag with Explicit Choice Syntax
        if "SIG_EP_click_Option_declaration_and_attributes" in signal_map:
            hypotheses.append(
                CapabilityHypothesis(
                    hypothesis_id="HYP_OPTION_NEGATABLE",
                    title="Dual-State Negatable Flags with Suffix Support",
                    capability_category="OPTION_DECLARATION",
                    target_api="click.Option",
                    expected_user_behavior=(
                        "Support declarative --with-x / --without-x or --enable-x / --disable-x pairing "
                        "via a unified negatable_prefix=['with', 'without'] or pair syntax without "
                        "requiring custom slash notation ('--with-feature/--without-feature') everywhere."
                    ),
                    why_valuable=(
                        "Alternative syntax for flag declaration in complex tools."
                    ),
                    triggering_signals=["SIG_EP_click_Option_declaration_and_attributes"],
                    verification_preconditions=[
                        "Check existing slash-separated flag support in Option._parse_decls.",
                    ],
                    scope_boundary="Bounded to Option._parse_decls and help formatting.",
                )
            )

        # Rule 3: First-Class Parameter Deprecation Lifecycle (Narrowed from command+parameter)
        if "SIG_EP_click_Option_declaration_and_attributes" in signal_map and "SIG_EP_click_Parameter_processing_and_callbacks" in signal_map:
            hypotheses.append(
                CapabilityHypothesis(
                    hypothesis_id="HYP_DEPRECATION_METADATA",
                    title="First-Class Parameter Deprecation Lifecycle",
                    capability_category="LIFECYCLE_METADATA",
                    target_api="click.Parameter",
                    expected_user_behavior=(
                        "Allow parameters (options and arguments) to declare deprecated=True or deprecated='Use --replacement'. "
                        "When an explicitly supplied deprecated parameter is consumed at runtime, Click issues a formatted deprecation "
                        "warning to stderr (or raises a warning category) and appends [deprecated] to its help record. "
                        "(Note: Command.deprecated is already implemented in baseline Click 8.1.8; parameter deprecation is absent)."
                    ),
                    why_valuable=(
                        "Parameter interfaces evolve over time. While Command already supports deprecation in 8.1.8, "
                        "parameters currently lack built-in lifecycle deprecation, forcing authors to write manual warnings in callbacks."
                    ),
                    triggering_signals=[
                        "SIG_EP_click_Option_declaration_and_attributes",
                        "SIG_EP_click_Parameter_processing_and_callbacks",
                    ],
                    verification_preconditions=[
                        "Confirm Command.deprecated already exists in Click 8.1.8 (L1219, L1436).",
                        "Confirm Option and Parameter.__init__ do NOT accept a 'deprecated' parameter in 8.1.8.",
                        "Confirm Parameter.handle_parse_result does not issue deprecation warnings.",
                    ],
                    scope_boundary="Bounded to click.core.Parameter.__init__, click.core.Parameter.handle_parse_result, and get_help_record.",
                )
            )

        # Rule 4: Mutually Exclusive Options (Candidate 1 Overlap Hypothesis)
        if "SIG_EP_click_Option_declaration_and_attributes" in signal_map:
            hypotheses.append(
                CapabilityHypothesis(
                    hypothesis_id="HYP_MUTUALLY_EXCLUSIVE",
                    title="Declarative Mutually Exclusive Options",
                    capability_category="OPTION_VALIDATION",
                    target_api="click.Option",
                    expected_user_behavior=(
                        "Allow options to specify mutually_exclusive=['other_opt']. Raise BadOptionUsage if both supplied."
                    ),
                    why_valuable="Prevents contradictory flag combinations.",
                    triggering_signals=["SIG_EP_click_Option_declaration_and_attributes"],
                    verification_preconditions=["Check against existing Candidate 1 package."],
                    scope_boundary="Overlaps with Candidate 1.",
                )
            )

        # Rule 5: Bounded Subcommand Fuzzy Suggestion on Unknown Command
        if "SIG_EP_click_Group_command_resolution" in signal_map:
            hypotheses.append(
                CapabilityHypothesis(
                    hypothesis_id="HYP_GROUP_FUZZY_SUGGESTION",
                    title="Fuzzy Subcommand Suggestion on Unknown Command",
                    capability_category="SUBCOMMAND_DISPATCH",
                    target_api="click.Group",
                    expected_user_behavior=(
                        "When an unknown subcommand is entered into a Group (e.g. 'click statsu'), compute difflib "
                        "similarity against registered subcommands (cutoff=0.6, max 3 candidates, deterministic alphabetical tie-breaking) "
                        "and append 'Did you mean: status?' to the NoSuchOption / UsageError message. "
                        "If no commands meet cutoff, produce standard error without suggestions."
                    ),
                    why_valuable=(
                        "Click 8.1.8 already uses difflib for unknown long options in OptionParser._match_long_opt, "
                        "but MultiCommand.resolve_command only provides exact matching with token_normalize_func, "
                        "lacking fuzzy subcommand correction."
                    ),
                    triggering_signals=["SIG_EP_click_Group_command_resolution"],
                    verification_preconditions=[
                        "Confirm MultiCommand.resolve_command (L1731-L1756) does not currently use difflib/get_close_matches.",
                        "Distinguish from OptionParser._match_long_opt (parser.py L397) which handles options, not commands.",
                    ],
                    scope_boundary="Bounded to click.core.MultiCommand.resolve_command and error message formatting.",
                )
            )

        # Rule 6: Complete Subcommand Auto-Aliasing (Trivial / Non-Substantive or cosmetic)
        if "SIG_EP_click_Group_command_resolution" in signal_map:
            hypotheses.append(
                CapabilityHypothesis(
                    hypothesis_id="HYP_COSMETIC_COMMAND_ALIASES",
                    title="Single-Letter Shorthand Alias Kwarg in @click.command",
                    capability_category="COSMETIC_DECORATOR",
                    target_api="click.command",
                    expected_user_behavior="Add alias='c' shortcut to @click.command decorator.",
                    why_valuable="Slight typing convenience.",
                    triggering_signals=["SIG_EP_click_Group_command_resolution"],
                    verification_preconditions=["Check non-substantive threshold."],
                    scope_boundary="Trivial parameter alias.",
                )
            )

        # Rule 7: Unbounded Generic Async Execution Engine (Unbounded scope)
        if "SIG_EP_click_Command_parse_args" in signal_map:
            hypotheses.append(
                CapabilityHypothesis(
                    hypothesis_id="HYP_UNBOUNDED_ASYNC_RUNTIME",
                    title="Full Coroutine Event Loop Integration for All Callbacks",
                    capability_category="RUNTIME_ARCHITECTURE",
                    target_api="click.Command",
                    expected_user_behavior="Rewriting internal command and parameter execution to native async/await event loops.",
                    why_valuable="Support asyncio natively.",
                    triggering_signals=["SIG_EP_click_Command_parse_args"],
                    verification_preconditions=["Check bounded scope."],
                    scope_boundary="Unbounded architectural rewrite of all dispatch pipelines.",
                )
            )

        hypotheses.sort(key=lambda h: h.hypothesis_id)
        return hypotheses
