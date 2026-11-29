"""
Unit tests for Click reference solution adapter.
"""

from pathlib import Path
import pytest

from task_factory.errors import SolutionValidationError
from task_factory.solutions.click_adapter import (
    CLICK_ADAPTER_NAME,
    CLICK_ADAPTER_VERSION,
    ClickSolutionAdapter,
    SUPPORTED_CLICK_COMMIT,
)

CLICK_INTAKE_DIR = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "intake" / "click"


def test_click_adapter_properties():
    adapter = ClickSolutionAdapter()
    assert adapter.adapter_name == CLICK_ADAPTER_NAME
    assert adapter.adapter_version == CLICK_ADAPTER_VERSION


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_generate_dependent_options_solution():
    adapter = ClickSolutionAdapter()
    spec = {
        "task_id": "task-click-option-dependent-0fb4e7ef9861",
        "source_opportunity_id": "HYP_OPTION_DEPENDENT",
        "base_commit": SUPPORTED_CLICK_COMMIT,
    }
    patch, modified_files, review_flags, unresolved = adapter.generate_solution(spec, CLICK_INTAKE_DIR)
    assert "diff --git a/src/click/core.py" in patch
    assert "_validate_dependent_options" in patch
    assert modified_files == ["src/click/core.py"]
    assert "VERIFY_PARSER_ORDER_INDEPENDENCE" in review_flags


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_generate_deprecation_metadata_solution():
    adapter = ClickSolutionAdapter()
    spec = {
        "task_id": "task-click-deprecation-metadata-99fd28ca682c",
        "source_opportunity_id": "HYP_DEPRECATION_METADATA",
        "base_commit": SUPPORTED_CLICK_COMMIT,
    }
    patch, modified_files, review_flags, unresolved = adapter.generate_solution(spec, CLICK_INTAKE_DIR)
    assert "diff --git a/src/click/core.py" in patch
    assert "deprecated: t.Union[bool, str] = False" in patch
    assert modified_files == ["src/click/core.py"]
    assert "CONFIRM_WARNING_CATEGORY_VS_STDERR_FORMATTING" in review_flags


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_generate_fuzzy_suggestion_solution():
    adapter = ClickSolutionAdapter()
    spec = {
        "task_id": "task-click-group-fuzzy-suggestion-df0b6a0a85a1",
        "source_opportunity_id": "HYP_GROUP_FUZZY_SUGGESTION",
        "base_commit": SUPPORTED_CLICK_COMMIT,
    }
    patch, modified_files, review_flags, unresolved = adapter.generate_solution(spec, CLICK_INTAKE_DIR)
    assert "diff --git a/src/click/core.py" in patch
    assert "difflib.get_close_matches" in patch
    assert modified_files == ["src/click/core.py"]
    assert "VERIFY_DIFFLIB_CUTOFF_THRESHOLD" in review_flags


def test_unsupported_commit_rejected(tmp_path):
    adapter = ClickSolutionAdapter()
    spec = {
        "task_id": "test-task",
        "source_opportunity_id": "HYP_OPTION_DEPENDENT",
        "base_commit": "1111111111111111111111111111111111111111",
    }
    with pytest.raises(SolutionValidationError, match="only supports commit"):
        adapter.generate_solution(spec, tmp_path)


def test_unsupported_opportunity_rejected(tmp_path):
    adapter = ClickSolutionAdapter()
    spec = {
        "task_id": "test-task",
        "source_opportunity_id": "HYP_UNKNOWN_OPPORTUNITY",
        "base_commit": SUPPORTED_CLICK_COMMIT,
    }
    # Create fake core.py
    src_dir = tmp_path / "src" / "click"
    src_dir.mkdir(parents=True)
    (src_dir / "core.py").write_text("# dummy", encoding="utf-8")

    with pytest.raises(SolutionValidationError, match="Unsupported opportunity ID"):
        adapter.generate_solution(spec, tmp_path)
