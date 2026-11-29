"""
Unit tests for ReferenceSolutionEngine orchestrator.
"""

from pathlib import Path
import pytest

from task_factory.errors import (
    SolutionValidationError,
    UnsupportedSolutionRepositoryError,
)
from task_factory.solutions.click_adapter import SUPPORTED_CLICK_COMMIT
from task_factory.solutions.generator import ReferenceSolutionEngine

CLICK_INTAKE_DIR = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "intake" / "click"


def test_generator_non_dict_report(tmp_path):
    engine = ReferenceSolutionEngine()
    with pytest.raises(SolutionValidationError, match="must be a dictionary"):
        engine.generate_solutions("not a dict", tmp_path)


def test_generator_unsupported_repository(tmp_path):
    engine = ReferenceSolutionEngine()
    with pytest.raises(UnsupportedSolutionRepositoryError, match="only supports 'click'"):
        engine.generate_solutions({"repository_id": "zod"}, tmp_path)


def test_generator_missing_commit(tmp_path):
    engine = ReferenceSolutionEngine()
    with pytest.raises(SolutionValidationError, match="missing 'commit_sha'"):
        engine.generate_solutions({"repository_id": "click"}, tmp_path)


def test_generator_specifications_not_list(tmp_path):
    engine = ReferenceSolutionEngine()
    with pytest.raises(SolutionValidationError, match="'specifications' must be a list"):
        engine.generate_solutions(
            {
                "repository_id": "click",
                "commit_sha": SUPPORTED_CLICK_COMMIT,
                "specifications": "not a list",
            },
            tmp_path,
        )


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_generator_full_run():
    engine = ReferenceSolutionEngine()
    dummy_report = {
        "repository_id": "click",
        "commit_sha": SUPPORTED_CLICK_COMMIT,
        "specifications": [
            {
                "task_id": "task-click-option-dependent-0fb4e7ef9861",
                "source_opportunity_id": "HYP_OPTION_DEPENDENT",
                "base_commit": SUPPORTED_CLICK_COMMIT,
                "title": "Dependent Options",
                "summary": "Summary",
                "status": "DRAFT",
                "requirements": [{"requirement_id": "REQ-1"}],
            }
        ],
    }
    report, patches = engine.generate_solutions(dummy_report, CLICK_INTAKE_DIR)
    assert report.total_specifications_evaluated == 1
    assert report.solutions_generated_count == 1
    assert report.solutions_validated_count == 1
    assert "task-click-option-dependent-0fb4e7ef9861" in patches
    assert report.solutions[0].patch_checksum_sha256 != ""
    assert report.validation_results[0].valid is True
    assert report.validation_results[0].patch_application.applied_cleanly is True
