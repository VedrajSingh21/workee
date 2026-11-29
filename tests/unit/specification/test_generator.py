"""
Unit tests for TaskSpecificationEngine orchestration and architectural invariants.
"""

from pathlib import Path
import pytest

from task_factory.specification.generator import TaskSpecificationEngine
from task_factory.specification.models import SpecificationStatus

CLICK_INTAKE_DIR = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "intake" / "click"
CLICK_DISCOVERY_REPORT = (
    Path(__file__).resolve().parent.parent.parent.parent
    / "workspace"
    / "discovery"
    / "click"
    / "934813e4d421071a1b3db3973c02fe2721359a6e"
    / "opportunities.json"
)
CLICK_COMMIT = "934813e4d421071a1b3db3973c02fe2721359a6e"


@pytest.mark.skipif(
    not CLICK_INTAKE_DIR.exists() or not CLICK_DISCOVERY_REPORT.exists(),
    reason="Click intake or discovery report not present",
)
def test_full_specification_generation():
    engine = TaskSpecificationEngine(checkout_dir=CLICK_INTAKE_DIR)
    report = engine.generate_from_report(
        report_input=CLICK_DISCOVERY_REPORT,
        expected_repo_id="click",
        expected_commit_sha=CLICK_COMMIT,
    )

    assert report.repository_id == "click"
    assert report.commit_sha == CLICK_COMMIT
    assert report.total_opportunities_evaluated == 7
    assert report.specifications_generated_count == 3
    assert len(report.specifications) == 3
    assert len(report.rejected_or_blocked_opportunities) == 4

    opp_ids = [spec.source_opportunity_id for spec in report.specifications]
    assert "HYP_OPTION_DEPENDENT" in opp_ids
    assert "HYP_DEPRECATION_METADATA" in opp_ids
    assert "HYP_GROUP_FUZZY_SUGGESTION" in opp_ids

    # Verify conservative status
    for spec in report.specifications:
        assert spec.status in (SpecificationStatus.DRAFT.value, SpecificationStatus.NEEDS_REVIEW.value)
        assert spec.status != "ACCEPTED"
        assert spec.status != "BENCHMARK_READY"
        assert spec.distinctness.classification == "DISTINCT"

    # Traceability assertions
    for spec in report.specifications:
        req_ids = {r.requirement_id for r in spec.requirements}
        crit_traceable_ids = set()
        for crit in spec.acceptance_criteria:
            crit_traceable_ids.update(crit.traceable_requirement_ids)
            assert len(crit.traceable_requirement_ids) > 0
        # Ensure acceptance criteria map back to valid requirements
        assert crit_traceable_ids.issubset(req_ids)


@pytest.mark.skipif(
    not CLICK_INTAKE_DIR.exists() or not CLICK_DISCOVERY_REPORT.exists(),
    reason="Click intake or discovery report not present",
)
def test_architectural_boundary_phase_5d_does_not_generate_solutions_or_tests():
    """
    Asserts Phase 5D invariants: does not generate reference implementations, patches,
    hidden test manifests, or execute target code.
    """
    engine = TaskSpecificationEngine(checkout_dir=CLICK_INTAKE_DIR)
    report = engine.generate_from_report(CLICK_DISCOVERY_REPORT)

    for spec in report.specifications:
        spec_dict = spec.to_dict()
        # Verify no patch, solve script, or test runner code is present
        assert "solution_patch" not in spec_dict
        assert "implementation_patch" not in spec_dict
        assert "solve_script" not in spec_dict
        assert "test_patch" not in spec_dict
        assert "test_script" not in spec_dict
        assert "dockerfile" not in spec_dict
