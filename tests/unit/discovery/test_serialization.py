"""
Unit tests for discovery report serialization and atomic write safety.
"""

from pathlib import Path
import pytest

from task_factory.analyzers.models import SourceLocation
from task_factory.discovery.models import (
    DiscoveryReport,
    FeatureOpportunity,
    NoveltyVerdict,
    OpportunityStatus,
    ScoreBreakdown,
    SourceEvidence,
)
from task_factory.discovery.serialization import (
    _assert_no_absolute_paths,
    serialize_discovery_report,
    write_discovery_report_atomic,
)
from task_factory.errors import TaskFactoryError


@pytest.fixture
def dummy_report():
    loc = SourceLocation("src/click/core.py", 10, 20, 0, 10)
    ev = SourceEvidence("AST_DEF", "src/click/core.py", "L10-L20", "evidence")
    score = ScoreBreakdown(25, 20, 20, 15, 10, 10, "exp")
    opp = FeatureOpportunity(
        opportunity_id="OPP_1",
        title="Title",
        capability_category="CAT",
        target_api="click.Option",
        status=OpportunityStatus.ACCEPTED,
        novelty_verdict=NoveltyVerdict.CLEARLY_ABSENT,
        score=score,
        expected_user_behavior="behavior",
        why_valuable="value",
        source_evidence=[ev],
        test_evidence=[],
    )
    return DiscoveryReport(
        schema_version="1.0",
        discovery_engine_version="0.1.0",
        discovery_timestamp_utc="2026-11-28T16:00:00Z",
        repository_id="click",
        commit_sha="934813e4d421071a1b3db3973c02fe2721359a6e",
        total_signals_extracted=1,
        total_hypotheses_evaluated=1,
        counts_by_status={"ACCEPTED": 1},
        opportunities=[opp],
    )


def test_deterministic_serialization(dummy_report):
    s1 = serialize_discovery_report(dummy_report)
    s2 = serialize_discovery_report(dummy_report)
    assert s1 == s2


def test_prohibited_absolute_path_detected(dummy_report):
    bad_dict = dummy_report.to_dict()
    bad_dict["opportunities"][0]["source_evidence"][0]["file_path"] = "C:\\Users\\vedra\\secret\\file.py"
    with pytest.raises(TaskFactoryError) as exc_info:
        _assert_no_absolute_paths(bad_dict)
    assert "Prohibited absolute host path" in str(exc_info.value)


def test_write_discovery_report_atomic_overwrite_protection(dummy_report, tmp_path):
    target = tmp_path / "opportunities.json"
    write_discovery_report_atomic(target, dummy_report, overwrite=False)
    assert target.is_file()

    # Second write without overwrite=True must raise TaskFactoryError
    with pytest.raises(TaskFactoryError) as exc_info:
        write_discovery_report_atomic(target, dummy_report, overwrite=False)
    assert "Refusing to silently overwrite" in str(exc_info.value)

    # Write with overwrite=True succeeds
    write_discovery_report_atomic(target, dummy_report, overwrite=True)
    assert target.is_file()
