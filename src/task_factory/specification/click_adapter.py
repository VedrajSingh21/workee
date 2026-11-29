"""
Repository-specific task specification builder for Click (Python).
"""

from __future__ import annotations

from typing import Any

from task_factory.specification.fingerprint import compute_task_id
from task_factory.specification.models import (
    AcceptanceCriterion,
    DistinctnessClassification,
    EdgeCase,
    EvidenceProvenance,
    Priority,
    Requirement,
    RequirementType,
    RiskReview,
    ScopeBoundary,
    SpecificationStatus,
    TaskDistinctness,
    TaskSpecification,
)


class ClickSpecificationBuilder:
    """
    Constructs detailed, evidence-backed task specifications for accepted
    Click feature opportunities.
    """

    def build_specification(
        self,
        opportunity: dict[str, Any],
        base_commit: str,
    ) -> TaskSpecification:
        opp_id = opportunity["opportunity_id"]

        if opp_id == "HYP_OPTION_DEPENDENT":
            return self._build_dependent_options_spec(opportunity, base_commit)
        elif opp_id == "HYP_DEPRECATION_METADATA":
            return self._build_deprecation_metadata_spec(opportunity, base_commit)
        elif opp_id == "HYP_GROUP_FUZZY_SUGGESTION":
            return self._build_fuzzy_suggestion_spec(opportunity, base_commit)
        else:
            return self._build_generic_spec(opportunity, base_commit)

    def _build_dependent_options_spec(
        self,
        opp: dict[str, Any],
        base_commit: str,
    ) -> TaskSpecification:
        scope_str = (
            "click.core.Option requires parameter validating prerequisite partner options "
            "when triggering option is explicitly supplied by user (COMMANDLINE/ENVVAR/PROMPT)"
        )
        task_id = compute_task_id(
            repository_id="click",
            base_commit=base_commit,
            source_opportunity_id=opp["opportunity_id"],
            target_api=opp.get("target_api", "click.Option"),
            behavioral_scope=scope_str,
        )

        requirements = [
            Requirement(
                requirement_id="REQ-DEP-01",
                description="Extend click.Option.__init__ to accept an optional 'requires' parameter taking a sequence of option strings or names.",
                requirement_type=RequirementType.INTERFACE.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Option instances store normalized partner prerequisites as an immutable tuple or list.",
                evidence_reference="src/click/core.py:L2515-L2631",
            ),
            Requirement(
                requirement_id="REQ-DEP-02",
                description="Validate that when an option declaring 'requires' is explicitly supplied by user, all required partner options are also present.",
                requirement_type=RequirementType.FUNCTIONAL.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Missing required partner triggers click.BadOptionUsage error naming both options.",
                evidence_reference="src/click/core.py:L1408-L1430",
            ),
            Requirement(
                requirement_id="REQ-DEP-03",
                description="Respect ParameterSource so that options having default values without explicit user input do not enforce prerequisite presence.",
                requirement_type=RequirementType.BEHAVIORAL.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Default values in ctx.default_map or parameter defaults do not falsely trigger requirement errors.",
                evidence_reference="src/click/core.py:L1408-L1430",
            ),
            Requirement(
                requirement_id="REQ-DEP-04",
                description="Support partner option declaration matching via long option flags (e.g. '--format') or attribute names.",
                requirement_type=RequirementType.INTERFACE.value,
                priority=Priority.P1_IMPORTANT.value,
                observable_outcome="Developer can declare requires=['--output'] or requires=['output'] flexibly.",
                evidence_reference="src/click/core.py:L2515-L2550",
            ),
            Requirement(
                requirement_id="REQ-DEP-05",
                description="Maintain 100% backward compatibility: options without 'requires' parameter continue normal unhindered evaluation.",
                requirement_type=RequirementType.COMPATIBILITY.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="All existing Click 8.1.8 tests pass without regression.",
                evidence_reference="tests/test_options.py",
            ),
            Requirement(
                requirement_id="REQ-DEP-06",
                description="Support multi-option dependencies where an option requires two or more partner options simultaneously.",
                requirement_type=RequirementType.FUNCTIONAL.value,
                priority=Priority.P1_IMPORTANT.value,
                observable_outcome="Fails if any single prerequisite in the sequence is absent.",
                evidence_reference="src/click/core.py:L1408-L1430",
            ),
        ]

        criteria = [
            AcceptanceCriterion(
                criterion_id="CRIT-DEP-01",
                description="CLI invocation with triggering option and satisfied partner option executes successfully without error.",
                traceable_requirement_ids=["REQ-DEP-01", "REQ-DEP-02"],
                observable_behavior="Command callback executes and exit code is 0.",
            ),
            AcceptanceCriterion(
                criterion_id="CRIT-DEP-02",
                description="CLI invocation with triggering option but missing partner option aborts with BadOptionUsage and exit code 2.",
                traceable_requirement_ids=["REQ-DEP-02", "REQ-DEP-04"],
                observable_behavior="stderr contains formatted message explaining required option dependency.",
            ),
            AcceptanceCriterion(
                criterion_id="CRIT-DEP-03",
                description="Partner option supplied via environment variable satisfies the dependency requirement.",
                traceable_requirement_ids=["REQ-DEP-02", "REQ-DEP-03"],
                observable_behavior="Command succeeds when partner is populated via auto-envvar or envvar.",
            ),
            AcceptanceCriterion(
                criterion_id="CRIT-DEP-04",
                description="Neither option supplied on CLI leaves command uninhibited even if partner has no default.",
                traceable_requirement_ids=["REQ-DEP-03", "REQ-DEP-05"],
                observable_behavior="Command executes successfully with default values.",
            ),
            AcceptanceCriterion(
                criterion_id="CRIT-DEP-05",
                description="Multiple declared prerequisites requires=['--a', '--b'] enforces presence of all declared partners.",
                traceable_requirement_ids=["REQ-DEP-06"],
                observable_behavior="Providing only --a when --trigger requires both --a and --b raises BadOptionUsage.",
            ),
        ]

        edge_cases = [
            EdgeCase(
                edge_case_id="EDGE-DEP-01",
                category="INPUT_FORMATTING",
                description="Dependent option passed as short flag alias while declared as long flag.",
                expected_handling="Resolve canonical parameter regardless of whether short or long flag was specified on CLI.",
            ),
            EdgeCase(
                edge_case_id="EDGE-DEP-02",
                category="GRAPH_CYCLES",
                description="Option A requires Option B, and Option B requires Option A (mutual dependency).",
                expected_handling="Both can be supplied together without triggering infinite validation loop or false rejection.",
            ),
            EdgeCase(
                edge_case_id="EDGE-DEP-03",
                category="CONFIGURATION_ERROR",
                description="Declared partner option does not exist on the command.",
                expected_handling="Raise ValueError or TypeError at command definition time indicating unknown required option.",
            ),
            EdgeCase(
                edge_case_id="EDGE-DEP-04",
                category="EXPOSE_VALUE",
                description="Dependent option declared with expose_value=False.",
                expected_handling="Still validates prerequisite presence even though parameter value is omitted from callback kwargs.",
            ),
        ]

        scope_boundary = ScopeBoundary(
            in_scope=[
                "click.Option.__init__ parameter 'requires'",
                "Inter-option prerequisite presence validation during parse processing",
                "click.BadOptionUsage error formatting for unsatisfied dependencies",
            ],
            explicit_non_goals=[
                "Mutual exclusion conflict graphs (owned by Candidate 1 task)",
                "Argument-to-option dependencies",
                "Dynamic expression evaluation for arbitrary conditional dependencies",
            ],
            relevant_modules=["src/click/core.py", "src/click/exceptions.py"],
            extension_points=["click.Option", "click.Command"],
            compatibility_requirements=["100% backward compatibility with all baseline 8.1.8 option definitions"],
        )

        evidence = EvidenceProvenance(
            baseline_commit=base_commit,
            source_opportunity_id=opp["opportunity_id"],
            source_evidence=opp.get("source_evidence", []),
            test_evidence=opp.get("test_evidence", []),
            novelty_evidence="Option.__init__ parameters (L2515-L2631) and Command.parse_args (L1408-L1430) lack prerequisite verification.",
            evidence_limitations=["Evidence extracted from pinned Click 8.1.8 commit 934813e4."],
            confidence_notes="High qualitative confidence based on direct AST signature and method inspection.",
        )

        risk_review = RiskReview(
            technical_risk="Evaluation order in Command.parse_args must handle partner options appearing later in argv.",
            scope_risk="Low: strictly bounded to Option and post-parse validation.",
            compatibility_risk="Zero regression risk with default requires=None.",
            specification_uncertainty="Low: standard declarative CLI pattern.",
            review_flags=["VERIFY_PARSER_ORDER_INDEPENDENCE", "CONFIRM_BAD_OPTION_USAGE_SUBCLASS"],
            unresolved_questions=["Should requires accept parameter dest name in addition to CLI flag strings?"],
        )

        distinctness = TaskDistinctness(
            classification=DistinctnessClassification.DISTINCT.value,
            distinguishable_from=["click_mutually_exclusive_options (Candidate 1)"],
            rationale=(
                "Distinct from Candidate 1: enforces directional requirement presence (requires), "
                "whereas Candidate 1 enforces mutual exclusion conflict graphs."
            ),
        )

        return TaskSpecification(
            schema_version="1.0",
            task_id=task_id,
            source_opportunity_id=opp["opportunity_id"],
            repository="click",
            base_commit=base_commit,
            title="Declarative Dependent Options (requires)",
            status=SpecificationStatus.DRAFT.value,
            summary="Add declarative option prerequisite tracking (`requires`) to `click.Option`, automatically validating that dependent options are provided when a triggering option is explicitly supplied.",
            problem_statement=(
                "In modern CLI applications, certain options only make sense when used in combination with other options "
                "(e.g. '--output-format' requires '--output-file', or '--auth-token' requires '--auth-url'). In Click 8.1.8, "
                "authors must manually write imperative checks in callback functions or command bodies. This creates repetitive "
                "boilerplate, inconsistent error messages, and lacks declarative discoverability in help records."
            ),
            current_limitation=(
                "`click.Option.__init__` has no prerequisite option declaration parameter. `Command.parse_args` iterates over "
                "parser results without validating inter-option presence dependencies, allowing orphaned dependent options "
                "to pass unvalidated to the command callback."
            ),
            expected_behavior=(
                "Developers can declare `@click.option(..., requires=['--other-opt'])` or `Option(..., requires=['--other-opt'])`. "
                "When an option is explicitly supplied by the user (source is COMMANDLINE, ENVIRONMENT, or PROMPT), Click verifies "
                "that all options listed in 'requires' were also explicitly provided. If any required partner is missing, Click raises "
                "click.BadOptionUsage naming the required option."
            ),
            requirements=requirements,
            acceptance_criteria=criteria,
            edge_cases=edge_cases,
            scope_boundary=scope_boundary,
            evidence=evidence,
            risk_review=risk_review,
            distinctness=distinctness,
        )

    def _build_deprecation_metadata_spec(
        self,
        opp: dict[str, Any],
        base_commit: str,
    ) -> TaskSpecification:
        scope_str = (
            "click.core.Parameter Option and Argument deprecation lifecycle tracking emitting "
            "DeprecationWarning when consumed and annotating help formatting without altering Command.deprecated"
        )
        task_id = compute_task_id(
            repository_id="click",
            base_commit=base_commit,
            source_opportunity_id=opp["opportunity_id"],
            target_api=opp.get("target_api", "click.Parameter"),
            behavioral_scope=scope_str,
        )

        requirements = [
            Requirement(
                requirement_id="REQ-DEPR-01",
                description="Extend click.Parameter (and subclasses Option and Argument) to accept 'deprecated: bool | str = False'.",
                requirement_type=RequirementType.INTERFACE.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Parameter instances store deprecation metadata and message.",
                evidence_reference="src/click/core.py:L2093-L2179",
            ),
            Requirement(
                requirement_id="REQ-DEPR-02",
                description="Issue a DeprecationWarning or formatted warning message to stderr when a deprecated parameter is consumed from explicit user input.",
                requirement_type=RequirementType.BEHAVIORAL.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Consuming a deprecated option or argument at runtime triggers deprecation warning output.",
                evidence_reference="src/click/core.py:L2093-L2179",
            ),
            Requirement(
                requirement_id="REQ-DEPR-03",
                description="Do not emit deprecation warnings when the parameter value is merely resolved from default values without user invocation.",
                requirement_type=RequirementType.BEHAVIORAL.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Default values for unused deprecated parameters remain completely silent.",
                evidence_reference="src/click/core.py:L2093-L2179",
            ),
            Requirement(
                requirement_id="REQ-DEPR-04",
                description="Annotate help formatting: append [Deprecated] or [Deprecated: <message>] to parameter help record.",
                requirement_type=RequirementType.INTERFACE.value,
                priority=Priority.P1_IMPORTANT.value,
                observable_outcome="CLI --help output displays deprecation status alongside parameter description.",
                evidence_reference="src/click/formatting.py:L200-L350",
            ),
            Requirement(
                requirement_id="REQ-DEPR-05",
                description="Explicit Non-Goal: Preserve existing baseline Command.deprecated (L1219, L1436) without regression or duplicate warnings.",
                requirement_type=RequirementType.COMPATIBILITY.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Command deprecation tests in test_basic.py continue passing unchanged.",
                evidence_reference="src/click/core.py:L1206-L1237",
            ),
        ]

        criteria = [
            AcceptanceCriterion(
                criterion_id="CRIT-DEPR-01",
                description="Supplying deprecated=True on an option causes warnings.warn(..., DeprecationWarning) or stderr warning when option is passed on CLI.",
                traceable_requirement_ids=["REQ-DEPR-01", "REQ-DEPR-02"],
                observable_behavior="DeprecationWarning captured via pytest.warns or stderr message.",
            ),
            AcceptanceCriterion(
                criterion_id="CRIT-DEPR-02",
                description="Supplying custom message deprecated='Use --replacement instead' includes message in emitted warning.",
                traceable_requirement_ids=["REQ-DEPR-01", "REQ-DEPR-02"],
                observable_behavior="Warning text contains custom replacement guidance.",
            ),
            AcceptanceCriterion(
                criterion_id="CRIT-DEPR-03",
                description="Invoking command without specifying the deprecated parameter produces zero warnings.",
                traceable_requirement_ids=["REQ-DEPR-03"],
                observable_behavior="No warnings emitted to stderr.",
            ),
            AcceptanceCriterion(
                criterion_id="CRIT-DEPR-04",
                description="Help text for deprecated option contains '(Deprecated)' or '[Deprecated]'.",
                traceable_requirement_ids=["REQ-DEPR-04"],
                observable_behavior="CLI --help stdout contains deprecation annotation.",
            ),
        ]

        edge_cases = [
            EdgeCase(
                edge_case_id="EDGE-DEPR-01",
                category="ARGUMENT_DEPRECATION",
                description="Deprecated click.Argument supplied on command line.",
                expected_handling="Deprecation warning emitted for positional arguments identically to options.",
            ),
            EdgeCase(
                edge_case_id="EDGE-DEPR-02",
                category="HELP_FORMATTING",
                description="Parameter with hidden=True and deprecated=True.",
                expected_handling="Hidden parameters remain hidden from help output despite deprecation flag.",
            ),
            EdgeCase(
                edge_case_id="EDGE-DEPR-03",
                category="ENVVAR_SOURCE",
                description="Deprecated parameter supplied via environment variable.",
                expected_handling="Warns user that the environment variable consumed is deprecated.",
            ),
        ]

        scope_boundary = ScopeBoundary(
            in_scope=[
                "click.Parameter.__init__ parameter 'deprecated'",
                "click.Option and click.Argument deprecation warnings on consumption",
                "HelpFormatter and get_help_record deprecation annotations",
            ],
            explicit_non_goals=[
                "Command.deprecated (already implemented in baseline Click 8.1.8)",
                "Forced parameter removal or deprecation error raising",
            ],
            relevant_modules=["src/click/core.py", "src/click/formatting.py"],
            extension_points=["click.Parameter", "click.Option", "click.Argument"],
            compatibility_requirements=["Zero regression on baseline Command.deprecated behavior"],
        )

        evidence = EvidenceProvenance(
            baseline_commit=base_commit,
            source_opportunity_id=opp["opportunity_id"],
            source_evidence=opp.get("source_evidence", []),
            test_evidence=opp.get("test_evidence", []),
            novelty_evidence="Command.__init__ has deprecated (L1219) but Parameter.__init__ (L2093-L2179) completely lacks deprecation attributes in Click 8.1.8.",
            evidence_limitations=["Evidence extracted from pinned Click 8.1.8 commit 934813e4."],
            confidence_notes="High qualitative confidence; clear historical absence until Click 8.2.",
        )

        risk_review = RiskReview(
            technical_risk="Warning filter configurations in user applications might suppress DeprecationWarning by default in Python 3.12.",
            scope_risk="Low: parameter lifecycle metadata addition.",
            compatibility_risk="Zero regression risk with default deprecated=False.",
            specification_uncertainty="Low: well-established Python library pattern.",
            review_flags=["CONFIRM_WARNING_CATEGORY_VS_STDERR_FORMATTING"],
            unresolved_questions=["Should warnings use standard library warnings.warn(..., DeprecationWarning, stacklevel=...) or click.echo(..., err=True)?"],
        )

        distinctness = TaskDistinctness(
            classification=DistinctnessClassification.DISTINCT.value,
            distinguishable_from=[
                "click_mutually_exclusive_options (Candidate 1)",
                "Command.deprecated (existing baseline Click 8.1.8 capability)",
            ],
            rationale=(
                "Distinct from Candidate 1: manages parameter lifecycle deprecation rather than flag exclusivity. "
                "Distinct from baseline Click 8.1.8 Command.deprecated by scoping strictly to Parameter/Option/Argument."
            ),
        )

        return TaskSpecification(
            schema_version="1.0",
            task_id=task_id,
            source_opportunity_id=opp["opportunity_id"],
            repository="click",
            base_commit=base_commit,
            title="First-Class Parameter Deprecation Lifecycle",
            status=SpecificationStatus.DRAFT.value,
            summary="Introduce first-class deprecation lifecycle tracking to `click.Parameter` (options and arguments), issuing deprecation warnings upon explicit usage and annotating help records.",
            problem_statement=(
                "While Click 8.1.8 supports command-level deprecation via `Command(deprecated=True)`, individual options "
                "and arguments have no native mechanism for deprecation. CLI authors retiring specific flags or arguments "
                "must write manual boilerplate warnings in parameter callbacks. Furthermore, deprecated parameters appear "
                "indistinguishable from active parameters in auto-generated help documentation."
            ),
            current_limitation=(
                "`click.Parameter.__init__` lacks a `deprecated` attribute. There is no automated warning emission or "
                "help text badge for deprecated options and arguments in baseline Click 8.1.8."
            ),
            expected_behavior=(
                "Developers can specify `deprecated=True` or `deprecated='Use --new instead'` on options and arguments. "
                "When a deprecated parameter is explicitly supplied by the user, Click emits a deprecation warning. "
                "In help output, deprecated parameters are marked with a deprecation notice."
            ),
            requirements=requirements,
            acceptance_criteria=criteria,
            edge_cases=edge_cases,
            scope_boundary=scope_boundary,
            evidence=evidence,
            risk_review=risk_review,
            distinctness=distinctness,
        )

    def _build_fuzzy_suggestion_spec(
        self,
        opp: dict[str, Any],
        base_commit: str,
    ) -> TaskSpecification:
        scope_str = (
            "click.core.MultiCommand and Group resolve_command fuzzy suggestion using difflib "
            "when unknown subcommand is invoked, appending Did you mean suggestions"
        )
        task_id = compute_task_id(
            repository_id="click",
            base_commit=base_commit,
            source_opportunity_id=opp["opportunity_id"],
            target_api=opp.get("target_api", "click.Group"),
            behavioral_scope=scope_str,
        )

        requirements = [
            Requirement(
                requirement_id="REQ-FUZZY-01",
                description="Extend MultiCommand.resolve_command to compute close string matches when an unknown subcommand name is provided.",
                requirement_type=RequirementType.FUNCTIONAL.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="MultiCommand identifies close matches among registered subcommands in list_commands(ctx).",
                evidence_reference="src/click/core.py:L1731-L1756",
            ),
            Requirement(
                requirement_id="REQ-FUZZY-02",
                description="Use difflib.get_close_matches with cutoff=0.6 and maximum 3 candidates, with deterministic alphabetical tie-breaking.",
                requirement_type=RequirementType.BEHAVIORAL.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Deterministic, consistent suggestion lists matching Click's OptionParser convention.",
                evidence_reference="src/click/parser.py:L397-L400",
            ),
            Requirement(
                requirement_id="REQ-FUZZY-03",
                description="Format error message to include 'Did you mean: <candidate>?' or 'Did you mean one of these?\\n    <candidates>' in UsageError.",
                requirement_type=RequirementType.INTERFACE.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Users receive helpful error recovery suggestions on typos.",
                evidence_reference="src/click/core.py:L1731-L1756",
            ),
            Requirement(
                requirement_id="REQ-FUZZY-04",
                description="If no registered subcommands meet the similarity cutoff (0.6), preserve the standard 'No such command {name!r}.' error.",
                requirement_type=RequirementType.BEHAVIORAL.value,
                priority=Priority.P1_IMPORTANT.value,
                observable_outcome="No spurious or irrelevant suggestions on completely unrecognized words.",
                evidence_reference="src/click/core.py:L1731-L1756",
            ),
            Requirement(
                requirement_id="REQ-FUZZY-05",
                description="Explicit Non-Goal: Do not modify OptionParser._match_long_opt which handles option-name suggestions.",
                requirement_type=RequirementType.COMPATIBILITY.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Option typo suggestion mechanism remains completely independent.",
                evidence_reference="src/click/parser.py:L397-L400",
            ),
        ]

        criteria = [
            AcceptanceCriterion(
                criterion_id="CRIT-FUZZY-01",
                description="Typo on registered subcommand 'status' (e.g. 'statsu') outputs 'Did you mean: status?'.",
                traceable_requirement_ids=["REQ-FUZZY-01", "REQ-FUZZY-02", "REQ-FUZZY-03"],
                observable_behavior="UsageError message in stderr includes suggested correction.",
            ),
            AcceptanceCriterion(
                criterion_id="CRIT-FUZZY-02",
                description="Multiple close matches (e.g. 'comit', 'conit' vs 'commit', 'config') lists up to 3 candidates in alphabetical order.",
                traceable_requirement_ids=["REQ-FUZZY-02", "REQ-FUZZY-03"],
                observable_behavior="Suggestions ordered deterministically.",
            ),
            AcceptanceCriterion(
                criterion_id="CRIT-FUZZY-03",
                description="Completely arbitrary string 'xyz123' produces standard error without suggestions.",
                traceable_requirement_ids=["REQ-FUZZY-04"],
                observable_behavior="stderr contains 'No such command' without 'Did you mean'.",
            ),
            AcceptanceCriterion(
                criterion_id="CRIT-FUZZY-04",
                description="Exact match continues to resolve immediately without triggering fuzzy matching overhead.",
                traceable_requirement_ids=["REQ-FUZZY-01"],
                observable_behavior="Command callback invoked normally.",
            ),
        ]

        edge_cases = [
            EdgeCase(
                edge_case_id="EDGE-FUZZY-01",
                category="EMPTY_GROUP",
                description="MultiCommand has zero registered subcommands.",
                expected_handling="Preserve standard error without failing or attempting fuzzy match on empty collection.",
            ),
            EdgeCase(
                edge_case_id="EDGE-FUZZY-02",
                category="TOKEN_NORMALIZATION",
                description="Context has token_normalize_func configured (e.g. case folding or dash/underscore translation).",
                expected_handling="Token normalization applies before fuzzy suggestion comparison.",
            ),
            EdgeCase(
                edge_case_id="EDGE-FUZZY-03",
                category="CASE_SENSITIVITY",
                description="Subcommand entered with differing case without token_normalize_func.",
                expected_handling="Fuzzy matcher suggests correctly cased command if cutoff is exceeded.",
            ),
        ]

        scope_boundary = ScopeBoundary(
            in_scope=[
                "click.core.MultiCommand.resolve_command error recovery",
                "click.core.Group subcommand resolution",
                "difflib close match suggestion formatting in UsageError",
            ],
            explicit_non_goals=[
                "Option matching (handled in OptionParser._match_long_opt)",
                "Automatic execution of guessed subcommands",
                "Interactive prompts asking user to confirm command choice",
            ],
            relevant_modules=["src/click/core.py"],
            extension_points=["click.MultiCommand", "click.Group"],
            compatibility_requirements=["Zero regression on exact command resolution and exit code 2 on unknown commands"],
        )

        evidence = EvidenceProvenance(
            baseline_commit=base_commit,
            source_opportunity_id=opp["opportunity_id"],
            source_evidence=opp.get("source_evidence", []),
            test_evidence=opp.get("test_evidence", []),
            novelty_evidence="MultiCommand.resolve_command (L1731-L1756) only performs exact lookup and fails without suggestions.",
            evidence_limitations=["Evidence extracted from pinned Click 8.1.8 commit 934813e4."],
            confidence_notes="High qualitative confidence based on direct source comparison between parser.py and core.py.",
        )

        risk_review = RiskReview(
            technical_risk="Computing list_commands(ctx) on dynamic MultiCommand instances could trigger custom lazy loading.",
            scope_risk="Low: localized entirely inside resolve_command error handling branch.",
            compatibility_risk="Low: only alters the error message text when an unknown command error already occurs.",
            specification_uncertainty="Low: mirrors existing option typo pattern in Click parser.py.",
            review_flags=["CONFIRM_LIST_COMMANDS_PERFORMANCE_ON_CUSTOM_MULTI_COMMAND"],
            unresolved_questions=["Should suggestion count be fixed at 3 or configurable via Context?"],
        )

        distinctness = TaskDistinctness(
            classification=DistinctnessClassification.DISTINCT.value,
            distinguishable_from=[
                "click_mutually_exclusive_options (Candidate 1)",
                "OptionParser._match_long_opt (existing baseline option suggestion)",
            ],
            rationale=(
                "Distinct from Candidate 1 and parameter validation: operates at MultiCommand/Group dispatch. "
                "Distinct from OptionParser option suggestions by targeting unknown subcommands."
            ),
        )

        return TaskSpecification(
            schema_version="1.0",
            task_id=task_id,
            source_opportunity_id=opp["opportunity_id"],
            repository="click",
            base_commit=base_commit,
            title="Fuzzy Subcommand Suggestion on Unknown Command",
            status=SpecificationStatus.DRAFT.value,
            summary="Enhance `MultiCommand.resolve_command` to suggest close matching subcommands using `difflib` when a user enters an unrecognized command name.",
            problem_statement=(
                "When a user mistypes a subcommand in Click 8.1.8 (e.g. `cli statsu` instead of `cli status`), "
                "`MultiCommand.resolve_command` immediately aborts with an unassisted error: `No such command 'statsu'.` "
                "In contrast, Click's `OptionParser._match_long_opt` already provides fuzzy correction for option typos. "
                "The lack of command suggestion harms user experience, especially in CLI suites with numerous subcommands."
            ),
            current_limitation=(
                "`MultiCommand.resolve_command` performs only exact dictionary lookup against `get_command(ctx, cmd_name)`. "
                "If the name is not found, no similarity metric is computed against `list_commands(ctx)`."
            ),
            expected_behavior=(
                "When an unknown command name is passed to a `Group` or `MultiCommand`, Click queries `list_commands(ctx)` "
                "and computes close matches using `difflib.get_close_matches(name, commands, n=3, cutoff=0.6)`. "
                "If matches exist, it appends a formatted `Did you mean ...?` suggestion list to the error message."
            ),
            requirements=requirements,
            acceptance_criteria=criteria,
            edge_cases=edge_cases,
            scope_boundary=scope_boundary,
            evidence=evidence,
            risk_review=risk_review,
            distinctness=distinctness,
        )

    def _build_generic_spec(
        self,
        opp: dict[str, Any],
        base_commit: str,
    ) -> TaskSpecification:
        scope_str = f"click {opp.get('capability_category', 'FEATURE')} {opp.get('title', '')}"
        task_id = compute_task_id(
            repository_id="click",
            base_commit=base_commit,
            source_opportunity_id=opp["opportunity_id"],
            target_api=opp.get("target_api", "click"),
            behavioral_scope=scope_str,
        )

        requirements = [
            Requirement(
                requirement_id="REQ-GEN-01",
                description=opp.get("expected_user_behavior", "Implement proposed capability."),
                requirement_type=RequirementType.FUNCTIONAL.value,
                priority=Priority.P0_CORE.value,
                observable_outcome="Feature functions as specified.",
            )
        ]

        criteria = [
            AcceptanceCriterion(
                criterion_id="CRIT-GEN-01",
                description="Observable behavior satisfies expected user behavior.",
                traceable_requirement_ids=["REQ-GEN-01"],
                observable_behavior="Verified through automated test execution.",
            )
        ]

        edge_cases = [
            EdgeCase(
                edge_case_id="EDGE-GEN-01",
                category="BOUNDARY",
                description="Standard boundary verification.",
                expected_handling="Handled gracefully with clean error message.",
            )
        ]

        scope_boundary = ScopeBoundary(
            in_scope=[opp.get("target_api", "click")],
            explicit_non_goals=["Out of scope modifications"],
            relevant_modules=["src/click/core.py"],
            extension_points=[opp.get("target_api", "click")],
            compatibility_requirements=["Preserve Click baseline compatibility"],
        )

        evidence = EvidenceProvenance(
            baseline_commit=base_commit,
            source_opportunity_id=opp["opportunity_id"],
            source_evidence=opp.get("source_evidence", []),
            test_evidence=opp.get("test_evidence", []),
            novelty_evidence="Extracted from opportunity discovery report.",
            evidence_limitations=["Generic specification extraction."],
            confidence_notes="Preliminary specification.",
        )

        risk_review = RiskReview(
            technical_risk="Requires implementation validation.",
            scope_risk="Medium: generic template.",
            compatibility_risk="Verify against regression tests.",
            specification_uncertainty="High: requires manual review.",
            review_flags=["NEEDS_MANUAL_REVIEW"],
            unresolved_questions=["Refine specification details."],
        )

        distinctness = TaskDistinctness(
            classification=DistinctnessClassification.NEEDS_MANUAL_REVIEW.value,
            distinguishable_from=["click_mutually_exclusive_options (Candidate 1)"],
            rationale="Generic opportunity conversion requires manual review.",
        )

        return TaskSpecification(
            schema_version="1.0",
            task_id=task_id,
            source_opportunity_id=opp["opportunity_id"],
            repository="click",
            base_commit=base_commit,
            title=opp.get("title", "Proposed Feature"),
            status=SpecificationStatus.NEEDS_REVIEW.value,
            summary=opp.get("why_valuable", "Feature capability proposal."),
            problem_statement=opp.get("why_valuable", "Identified capability gap."),
            current_limitation="Missing from baseline repository.",
            expected_behavior=opp.get("expected_user_behavior", "Feature behavior."),
            requirements=requirements,
            acceptance_criteria=criteria,
            edge_cases=edge_cases,
            scope_boundary=scope_boundary,
            evidence=evidence,
            risk_review=risk_review,
            distinctness=distinctness,
        )
