"""
Unit tests for DiscoveryEngine orchestration.
"""

from pathlib import Path
import pytest

from task_factory.analyzers.click_analyzer import ClickAnalyzer
from task_factory.discovery.engine import DiscoveryEngine
from task_factory.discovery.models import OpportunityStatus, RejectionReason
from task_factory.errors import TaskFactoryError

CLICK_INTAKE_DIR = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "intake" / "click"
CLICK_COMMIT = "934813e4d421071a1b3db3973c02fe2721359a6e"


@pytest.mark.skipif(
    not CLICK_INTAKE_DIR.exists() or not (CLICK_INTAKE_DIR / "src" / "click").exists(),
    reason="Click intake checkout not present",
)
def test_discovery_engine_full_run():
    analyzer = ClickAnalyzer()
    analysis = analyzer.analyze(CLICK_INTAKE_DIR, "click", CLICK_COMMIT)

    engine = DiscoveryEngine(CLICK_INTAKE_DIR)
    report = engine.discover(analysis)

    assert report.repository_id == "click"
    assert report.commit_sha == CLICK_COMMIT
    assert report.total_signals_extracted >= 20
    assert report.total_hypotheses_evaluated == 7

    assert report.counts_by_status[OpportunityStatus.ACCEPTED.value] == 3
    assert report.counts_by_status[OpportunityStatus.REJECTED.value] == 4

    # Accepted opportunities verification
    accepted_ids = [o.opportunity_id for o in report.opportunities if o.status == OpportunityStatus.ACCEPTED]
    assert "HYP_OPTION_DEPENDENT" in accepted_ids
    assert "HYP_DEPRECATION_METADATA" in accepted_ids
    assert "HYP_GROUP_FUZZY_SUGGESTION" in accepted_ids

    # Rejected opportunities verification with explicit rationale
    rejected_map = {o.opportunity_id: o for o in report.opportunities if o.status == OpportunityStatus.REJECTED}
    assert RejectionReason.CANDIDATE_1_OVERLAP in rejected_map["HYP_MUTUALLY_EXCLUSIVE"].rejection_reasons
    assert RejectionReason.ALREADY_IMPLEMENTED in rejected_map["HYP_OPTION_NEGATABLE"].rejection_reasons
    assert RejectionReason.NOT_SUBSTANTIVE in rejected_map["HYP_COSMETIC_COMMAND_ALIASES"].rejection_reasons
    assert RejectionReason.UNBOUNDED_IMPLEMENTATION in rejected_map["HYP_UNBOUNDED_ASYNC_RUNTIME"].rejection_reasons

    # Check deterministic ordering: ACCEPTED first
    for i in range(3):
        assert report.opportunities[i].status == OpportunityStatus.ACCEPTED
