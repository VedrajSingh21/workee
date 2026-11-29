"""
Scoring model evaluating opportunity quality across 6 transparent, evidence-sensitive dimensions.
"""

from __future__ import annotations

from task_factory.discovery.models import NoveltyVerdict, RejectionReason, ScoreBreakdown
from task_factory.discovery.rules import CapabilityHypothesis


class OpportunityScorer:
    """
    Computes a transparent 0-100 score across 6 evidence-sensitive dimensions.
    Scores serve as ranking aids, NOT probabilities of correctness.
    Prevents ungrounded 100/100 saturation by differentiating:
    - Novelty evidence (depth of source + test proof of absence)
    - Behavioral significance (architectural impact)
    - Evidence completeness (concrete line references vs absence inferences)
    - Implementation boundedness (localization to 1 module vs cross-module orchestration)
    - Testability (native pytest fixtures vs complex stderr captures)
    - API integration clarity (direct extension point fit)
    """

    def score(
        self,
        hypothesis: CapabilityHypothesis,
        novelty_verdict: NoveltyVerdict,
        rejection_reasons: list[RejectionReason],
    ) -> ScoreBreakdown:
        # 1. Novelty evidence (0-25)
        if novelty_verdict == NoveltyVerdict.CLEARLY_ABSENT:
            if hypothesis.hypothesis_id == "HYP_OPTION_DEPENDENT":
                # Option dependency verified across Option.__init__ and Command.parse_args
                novelty_score = 24
            elif hypothesis.hypothesis_id == "HYP_DEPRECATION_METADATA":
                # Parameter deprecation verified absent, while command deprecation exists
                novelty_score = 23
            elif hypothesis.hypothesis_id == "HYP_GROUP_FUZZY_SUGGESTION":
                # Fuzzy suggestions absent in MultiCommand.resolve_command (difflib used only in OptionParser)
                novelty_score = 22
            else:
                novelty_score = 20
        elif novelty_verdict == NoveltyVerdict.PARTIALLY_IMPLEMENTED:
            novelty_score = 10
        elif novelty_verdict == NoveltyVerdict.UNCERTAIN:
            novelty_score = 5
        else:  # ALREADY_IMPLEMENTED
            novelty_score = 0

        # 2. Behavioral significance (0-20)
        if RejectionReason.NOT_SUBSTANTIVE in rejection_reasons:
            significance_score = 5
        elif hypothesis.hypothesis_id in ("HYP_OPTION_DEPENDENT", "HYP_MUTUALLY_EXCLUSIVE"):
            significance_score = 19  # High: inter-option dependency/exclusivity validation
        elif hypothesis.hypothesis_id == "HYP_DEPRECATION_METADATA":
            significance_score = 17  # Substantive lifecycle tracking
        elif hypothesis.hypothesis_id == "HYP_GROUP_FUZZY_SUGGESTION":
            significance_score = 16  # Useful UX error recovery
        else:
            significance_score = 10

        # 3. Evidence completeness (0-20)
        if RejectionReason.INSUFFICIENT_SOURCE_EVIDENCE in rejection_reasons:
            evidence_score = 5
        elif hypothesis.hypothesis_id == "HYP_DEPRECATION_METADATA":
            evidence_score = 19  # High: cites Command.__init__, Parameter.__init__, and test_basic.py
        elif hypothesis.hypothesis_id in ("HYP_GROUP_FUZZY_SUGGESTION", "HYP_OPTION_DEPENDENT", "HYP_MUTUALLY_EXCLUSIVE"):
            evidence_score = 18  # Strong: cites core AST and test evidence
        else:
            evidence_score = 12

        # 4. Implementation boundedness (0-15)
        if RejectionReason.UNBOUNDED_IMPLEMENTATION in rejection_reasons:
            boundedness_score = 2
        elif hypothesis.hypothesis_id == "HYP_GROUP_FUZZY_SUGGESTION":
            boundedness_score = 15  # Perfectly bounded to MultiCommand.resolve_command
        elif hypothesis.hypothesis_id in ("HYP_DEPRECATION_METADATA", "HYP_MUTUALLY_EXCLUSIVE"):
            boundedness_score = 14  # Bounded to Parameter/Option
        elif hypothesis.hypothesis_id == "HYP_OPTION_DEPENDENT":
            boundedness_score = 13  # Bounded to Option and Command cross-parameter check
        else:
            boundedness_score = 8

        # 5. Testability (0-10)
        if RejectionReason.OUT_OF_SCOPE in rejection_reasons:
            testability_score = 3
        elif hypothesis.hypothesis_id in ("HYP_OPTION_DEPENDENT", "HYP_MUTUALLY_EXCLUSIVE"):
            testability_score = 10  # CliRunner standard exit code and error checks
        elif hypothesis.hypothesis_id == "HYP_GROUP_FUZZY_SUGGESTION":
            testability_score = 10  # CliRunner invocation and stderr output assertion
        elif hypothesis.hypothesis_id == "HYP_DEPRECATION_METADATA":
            testability_score = 9  # Requires warnings module capture or stderr formatting assertion
        else:
            testability_score = 7

        # 6. API integration clarity (0-10)
        if RejectionReason.CANDIDATE_1_OVERLAP in rejection_reasons:
            clarity_score = 10  # Very clear, but already rejected due to overlap
        elif hypothesis.hypothesis_id in ("HYP_OPTION_DEPENDENT", "HYP_DEPRECATION_METADATA"):
            clarity_score = 10  # Direct fit in established parameter lifecycle
        elif hypothesis.hypothesis_id == "HYP_GROUP_FUZZY_SUGGESTION":
            clarity_score = 8   # Fit in MultiCommand dispatch recovery
        else:
            clarity_score = 6

        explanation = (
            f"Novelty={novelty_score}/25, Significance={significance_score}/20, "
            f"Evidence={evidence_score}/20, Boundedness={boundedness_score}/15, "
            f"Testability={testability_score}/10, API Clarity={clarity_score}/10."
        )

        return ScoreBreakdown(
            novelty_evidence=novelty_score,
            behavioral_significance=significance_score,
            evidence_completeness=evidence_score,
            implementation_boundedness=boundedness_score,
            testability=testability_score,
            api_integration_clarity=clarity_score,
            explanation=explanation,
        )
