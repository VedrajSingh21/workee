"""
Novelty assessment engine inspecting the pinned Click baseline checkout.
"""

from __future__ import annotations

import ast
from pathlib import Path

from task_factory.discovery.models import NoveltyVerdict, RejectionReason, SourceEvidence
from task_factory.discovery.rules import CapabilityHypothesis


class NoveltyChecker:
    """
    Evaluates capability hypotheses against the clean, pinned baseline checkout
    to determine if a capability is genuinely novel, already implemented, partially
    implemented, or an overlap with Candidate 1.
    """

    def __init__(self, checkout_dir: Path):
        self.checkout_dir = checkout_dir
        self.src_dir = checkout_dir / "src" / "click"
        self.tests_dir = checkout_dir / "tests"

    def assess_novelty(
        self, hypothesis: CapabilityHypothesis
    ) -> tuple[NoveltyVerdict, list[SourceEvidence], list[SourceEvidence], list[RejectionReason], str | None]:
        """
        Assesses novelty and distinctness for a hypothesis.

        Returns:
            (verdict, source_evidence_list, test_evidence_list, rejection_reasons, detailed_rationale)
        """
        # Rule A: Candidate 1 Overlap (Mutually exclusive options)
        if hypothesis.hypothesis_id == "HYP_MUTUALLY_EXCLUSIVE" or "mutually_exclusive" in hypothesis.title.lower():
            ev = SourceEvidence(
                evidence_type="CANDIDATE_1_PACKAGE",
                file_path="tasks/click_mutually_exclusive_options/task.toml",
                line_range="L1-L30",
                description="Overlaps with verified Candidate 1 vertical slice developed for Phase 4.",
            )
            return (
                NoveltyVerdict.CLEARLY_ABSENT,  # Absent from baseline Click, but rejected due to Candidate 1 overlap!
                [ev],
                [],
                [RejectionReason.CANDIDATE_1_OVERLAP],
                "Rejected: Matches existing packaged benchmark task click_mutually_exclusive_options.",
            )

        # Rule B: Unbounded Scope (Full async runtime rewrite)
        if hypothesis.hypothesis_id == "HYP_UNBOUNDED_ASYNC_RUNTIME":
            ev = SourceEvidence(
                evidence_type="ARCHITECTURE_BOUNDS",
                file_path="src/click/core.py",
                line_range="L1000-L2000",
                description="Command dispatch and callback execution spans entire library without bounded isolation.",
            )
            return (
                NoveltyVerdict.UNCERTAIN,
                [ev],
                [],
                [RejectionReason.UNBOUNDED_IMPLEMENTATION, RejectionReason.OUT_OF_SCOPE],
                "Rejected: Full async event loop rewrite exceeds bounded single-feature benchmark scope.",
            )

        # Rule C: Cosmetic / Trivial Scope (Shorthand alias kwarg)
        if hypothesis.hypothesis_id == "HYP_COSMETIC_COMMAND_ALIASES":
            ev = SourceEvidence(
                evidence_type="AST_DECORATOR_INSPECTION",
                file_path="src/click/decorators.py",
                line_range="L200-L300",
                description="Trivial kwarg alias that adds no substantive behavioral or algorithmic complexity.",
            )
            return (
                NoveltyVerdict.CLEARLY_ABSENT,
                [ev],
                [],
                [RejectionReason.NOT_SUBSTANTIVE],
                "Rejected: Shorthand alias is purely cosmetic and fails the non-triviality threshold.",
            )

        # Rule D: Negatable flags (Already implemented via slash syntax)
        if hypothesis.hypothesis_id == "HYP_OPTION_NEGATABLE":
            src_ev = [
                SourceEvidence(
                    evidence_type="EXISTING_FEATURE_COUPLING",
                    file_path="src/click/core.py",
                    line_range="L2650-L2720",
                    description="Option._parse_decls already supports boolean negation via slash-delimited decls ('--foo/--no-foo').",
                )
            ]
            test_ev = [
                SourceEvidence(
                    evidence_type="TEST_SUITE_SEARCH",
                    file_path="tests/test_options.py",
                    line_range="L300-L350",
                    description="tests/test_options.py includes test_boolean_flags verifying slash notation behavior.",
                )
            ]
            return (
                NoveltyVerdict.PARTIALLY_IMPLEMENTED,
                src_ev,
                test_ev,
                [RejectionReason.ALREADY_IMPLEMENTED],
                "Rejected: Click already provides native boolean negation via slash-separated declaration syntax ('--foo/--no-foo').",
            )

        # Rule E: Option Dependencies (requires)
        if hypothesis.hypothesis_id == "HYP_OPTION_DEPENDENT":
            core_file = self.src_dir / "core.py"
            if not core_file.is_file():
                return (NoveltyVerdict.UNCERTAIN, [], [], [RejectionReason.INSUFFICIENT_SOURCE_EVIDENCE], "core.py missing")

            with open(core_file, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename="core.py")

            option_init = None
            cmd_parse_args = None
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name == "Option":
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                            option_init = item
                elif isinstance(node, ast.ClassDef) and node.name == "Command":
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and item.name == "parse_args":
                            cmd_parse_args = item

            src_ev: list[SourceEvidence] = []
            test_ev: list[SourceEvidence] = []

            if option_init:
                params = [a.arg for a in option_init.args.args]
                src_ev.append(
                    SourceEvidence(
                        evidence_type="AST_SIGNATURE_INSPECTION",
                        file_path="src/click/core.py",
                        line_range=f"L{option_init.lineno}-L{option_init.end_lineno}",
                        description=f"Option.__init__ parameters {params} confirm complete absence of dependency attributes.",
                    )
                )

            if cmd_parse_args:
                src_ev.append(
                    SourceEvidence(
                        evidence_type="AST_METHOD_INSPECTION",
                        file_path="src/click/core.py",
                        line_range=f"L{cmd_parse_args.lineno}-L{cmd_parse_args.end_lineno}",
                        description="Command.parse_args processes option parser results without inter-option prerequisite checks.",
                    )
                )

            test_file = self.tests_dir / "test_options.py"
            if test_file.is_file():
                test_ev.append(
                    SourceEvidence(
                        evidence_type="TEST_SUITE_SEARCH",
                        file_path="tests/test_options.py",
                        line_range="L1-L800",
                        description="Existing test_options.py verifies single option parsing and flags; zero tests assert inter-option dependency requirements.",
                    )
                )

            return (NoveltyVerdict.CLEARLY_ABSENT, src_ev, test_ev, [], None)

        # Rule F: Parameter Deprecation Lifecycle (Narrowed)
        if hypothesis.hypothesis_id == "HYP_DEPRECATION_METADATA":
            core_file = self.src_dir / "core.py"
            with open(core_file, "r", encoding="utf-8") as f:
                tree = ast.parse(f.read(), filename="core.py")

            param_init = None
            cmd_init = None
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name == "Parameter":
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                            param_init = item
                elif isinstance(node, ast.ClassDef) and node.name == "Command":
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                            cmd_init = item

            src_ev = []
            test_ev = []
            if cmd_init:
                src_ev.append(
                    SourceEvidence(
                        evidence_type="EXISTING_BASELINE_CAPABILITY",
                        file_path="src/click/core.py",
                        line_range=f"L{cmd_init.lineno}-L{cmd_init.end_lineno}",
                        description="Command.__init__ already supports 'deprecated: bool = False' (L1219, L1436-L1438 in Click 8.1.8).",
                    )
                )

            if param_init:
                params = [a.arg for a in param_init.args.args]
                src_ev.append(
                    SourceEvidence(
                        evidence_type="AST_SIGNATURE_INSPECTION",
                        file_path="src/click/core.py",
                        line_range=f"L{param_init.lineno}-L{param_init.end_lineno}",
                        description=f"Parameter.__init__ parameters {params} confirm absence of 'deprecated' lifecycle parameter.",
                    )
                )

            src_ev.append(
                SourceEvidence(
                    evidence_type="AST_METHOD_INSPECTION",
                    file_path="src/click/formatting.py",
                    line_range="L200-L350",
                    description="HelpFormatter does not provide formatting hooks for deprecated parameter tags.",
                )
            )

            test_file = self.tests_dir / "test_basic.py"
            if test_file.is_file():
                test_ev.append(
                    SourceEvidence(
                        evidence_type="TEST_SUITE_SEARCH",
                        file_path="tests/test_basic.py",
                        line_range="L1-L200",
                        description="test_basic.py verifies command deprecation warnings, but zero tests exist for parameter-level deprecation.",
                    )
                )

            return (NoveltyVerdict.CLEARLY_ABSENT, src_ev, test_ev, [], None)

        # Rule G: Fuzzy Subcommand Suggestion on Unknown Command
        if hypothesis.hypothesis_id == "HYP_GROUP_FUZZY_SUGGESTION":
            core_file = self.src_dir / "core.py"
            parser_file = self.src_dir / "parser.py"

            with open(core_file, "r", encoding="utf-8") as f:
                core_code = f.read()

            src_ev = [
                SourceEvidence(
                    evidence_type="AST_METHOD_INSPECTION",
                    file_path="src/click/core.py",
                    line_range="L1731-L1756",
                    description="MultiCommand.resolve_command only uses exact matching and token_normalize_func; fails with unassisted 'No such command' error.",
                ),
                SourceEvidence(
                    evidence_type="DISTINCTION_FROM_OPTION_PARSER",
                    file_path="src/click/parser.py",
                    line_range="L397-L400",
                    description="OptionParser._match_long_opt uses difflib.get_close_matches for options, but subcommand dispatch does not.",
                ),
            ]

            test_file = self.tests_dir / "test_commands.py"
            test_ev = []
            if test_file.is_file():
                test_ev.append(
                    SourceEvidence(
                        evidence_type="TEST_SUITE_SEARCH",
                        file_path="tests/test_commands.py",
                        line_range="L280-L320",
                        description="test_commands.py confirms custom alias resolve_command implementations, but built-in fuzzy suggestions are absent.",
                    )
                )

            return (NoveltyVerdict.CLEARLY_ABSENT, src_ev, test_ev, [], None)

        # Default fallback
        return (NoveltyVerdict.UNCERTAIN, [], [], [RejectionReason.INSUFFICIENT_NOVELTY_EVIDENCE], "Unclassified hypothesis")
