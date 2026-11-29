"""
Distinctness analysis and duplicate prevention engine.
"""

from __future__ import annotations

import re
from typing import Any

from task_factory.specification.models import (
    DistinctnessClassification,
    TaskDistinctness,
    TaskSpecification,
)

CANDIDATE_1_SIGNATURES = {
    "target_api": "click.option",
    "keywords": {"mutually_exclusive", "mutual_exclusion", "mutex", "conflicting_options", "exclusive_options"},
}


class DistinctnessAnalyzer:
    """
    Evaluates generated specifications against:
    1. Candidate 1 (Click mutually exclusive options benchmark)
    2. Other specifications in the same generation batch
    3. Triviality / cosmetic thresholds
    """

    def analyze_distinctness(
        self,
        candidate_spec: TaskSpecification,
        other_specs: list[TaskSpecification],
    ) -> TaskDistinctness:
        opp_id_lower = candidate_spec.source_opportunity_id.lower()
        title_lower = candidate_spec.title.lower()
        scope_text = " ".join([
            candidate_spec.title,
            candidate_spec.summary,
            candidate_spec.problem_statement,
            candidate_spec.expected_behavior,
            " ".join(candidate_spec.scope_boundary.in_scope),
        ]).lower()

        # 1. Check against Candidate 1 (Click mutually exclusive options)
        words = set(re.findall(r"\w+", scope_text))
        mutex_overlap = words & CANDIDATE_1_SIGNATURES["keywords"]
        if candidate_spec.source_opportunity_id == "HYP_MUTUALLY_EXCLUSIVE" or (
            "click.option" in [ep.lower() for ep in candidate_spec.scope_boundary.extension_points] and "mutually_exclusive" in words
        ):
            return TaskDistinctness(
                classification=DistinctnessClassification.DUPLICATE.value,
                distinguishable_from=["click_mutually_exclusive_options (Candidate 1)"],
                rationale=(
                    "Identical or overlapping behavioral scope with existing validated Candidate 1 "
                    "(click_mutually_exclusive_options). Must not be duplicated."
                ),
            )

        if len(mutex_overlap) >= 2:
            return TaskDistinctness(
                classification=DistinctnessClassification.POTENTIAL_OVERLAP.value,
                distinguishable_from=["click_mutually_exclusive_options (Candidate 1)"],
                rationale=f"Shares multiple exclusivity concepts with Candidate 1: {sorted(mutex_overlap)}.",
            )

        # 2. Check for triviality / cosmetic tasks
        if "alias" in title_lower and len(candidate_spec.requirements) <= 1:
            return TaskDistinctness(
                classification=DistinctnessClassification.TRIVIAL.value,
                distinguishable_from=[],
                rationale="Task appears to be a trivial alias or renaming change without substantive behavioral depth.",
            )

        # 3. Check for duplicates / pairwise overlaps against other generated specifications
        for other in other_specs:
            if other is candidate_spec:
                continue

            if other.task_id == candidate_spec.task_id or other.source_opportunity_id == candidate_spec.source_opportunity_id:
                return TaskDistinctness(
                    classification=DistinctnessClassification.DUPLICATE.value,
                    distinguishable_from=[other.task_id],
                    rationale=f"Duplicate task specification generated from the same source opportunity '{other.source_opportunity_id}'.",
                )

            # Check if requirements and target APIs are virtually identical
            same_target = set(candidate_spec.scope_boundary.extension_points) == set(other.scope_boundary.extension_points)
            same_modules = set(candidate_spec.scope_boundary.relevant_modules) == set(other.scope_boundary.relevant_modules)
            if same_target and same_modules:
                other_words = set(re.findall(r"\w+", " ".join([other.title, other.expected_behavior]).lower()))
                jaccard = len(words & other_words) / max(len(words | other_words), 1)
                if jaccard > 0.7:
                    return TaskDistinctness(
                        classification=DistinctnessClassification.POTENTIAL_OVERLAP.value,
                        distinguishable_from=[other.task_id],
                        rationale=f"High semantic and scope overlap (Jaccard {jaccard:.2f}) with sibling task '{other.task_id}'.",
                    )

        # 4. Verified Distinct Opportunity Profiles
        if candidate_spec.source_opportunity_id == "HYP_OPTION_DEPENDENT":
            return TaskDistinctness(
                classification=DistinctnessClassification.DISTINCT.value,
                distinguishable_from=[
                    "click_mutually_exclusive_options (Candidate 1)",
                    "HYP_DEPRECATION_METADATA",
                    "HYP_GROUP_FUZZY_SUGGESTION",
                ],
                rationale=(
                    "Distinct from Candidate 1: enforces directional requirement presence (requires), "
                    "whereas Candidate 1 enforces mutual exclusion conflict graphs. "
                    "Distinct from lifecycle deprecation and subcommand dispatch."
                ),
            )

        if candidate_spec.source_opportunity_id == "HYP_DEPRECATION_METADATA":
            return TaskDistinctness(
                classification=DistinctnessClassification.DISTINCT.value,
                distinguishable_from=[
                    "click_mutually_exclusive_options (Candidate 1)",
                    "Command.deprecated (existing baseline Click 8.1.8 capability)",
                    "HYP_OPTION_DEPENDENT",
                ],
                rationale=(
                    "Distinct from Candidate 1 and dependency validation: focuses solely on parameter-level "
                    "lifecycle deprecation warnings and help formatting. "
                    "Distinct from baseline Command.deprecated by scoping strictly to Option and Argument."
                ),
            )

        if candidate_spec.source_opportunity_id == "HYP_GROUP_FUZZY_SUGGESTION":
            return TaskDistinctness(
                classification=DistinctnessClassification.DISTINCT.value,
                distinguishable_from=[
                    "click_mutually_exclusive_options (Candidate 1)",
                    "OptionParser._match_long_opt (existing baseline Click 8.1.8 option typo match)",
                    "HYP_OPTION_DEPENDENT",
                ],
                rationale=(
                    "Distinct from option-level validation tasks: operates strictly at MultiCommand/Group "
                    "subcommand dispatch resolution. Distinct from OptionParser long-option suggestions by "
                    "scoping to command resolution recovery."
                ),
            )

        # Fallback for unprofiled distinct tasks
        return TaskDistinctness(
            classification=DistinctnessClassification.DISTINCT.value,
            distinguishable_from=["click_mutually_exclusive_options (Candidate 1)"],
            rationale="No significant semantic overlap detected with Candidate 1 or sibling specifications.",
        )
