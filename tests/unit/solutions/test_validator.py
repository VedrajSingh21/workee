"""
Unit tests for solution input and patch validators.
"""

from pathlib import Path
import pytest

from task_factory.errors import SolutionValidationError
from task_factory.solutions.click_adapter import SUPPORTED_CLICK_COMMIT
from task_factory.solutions.validator import (
    SolutionInputValidator,
    SolutionPatchValidator,
)

CLICK_INTAKE_DIR = Path(__file__).resolve().parent.parent.parent.parent / "workspace" / "intake" / "click"


def test_input_validator_non_dict():
    validator = SolutionInputValidator()
    with pytest.raises(SolutionValidationError, match="must be a dictionary"):
        validator.validate_solution_input("not a dict", CLICK_INTAKE_DIR)


def test_input_validator_unsupported_repo():
    validator = SolutionInputValidator()
    spec = {
        "repository": "zod",
        "base_commit": SUPPORTED_CLICK_COMMIT,
        "task_id": "test-task",
        "requirements": [{"id": "REQ-1"}],
    }
    with pytest.raises(SolutionValidationError, match="only supports 'click'"):
        validator.validate_solution_input(spec, CLICK_INTAKE_DIR)


def test_input_validator_missing_commit():
    validator = SolutionInputValidator()
    spec = {
        "repository": "click",
        "task_id": "test-task",
        "requirements": [{"id": "REQ-1"}],
    }
    with pytest.raises(SolutionValidationError, match="missing valid 'base_commit'"):
        validator.validate_solution_input(spec, CLICK_INTAKE_DIR)


def test_input_validator_commit_mismatch():
    validator = SolutionInputValidator()
    spec = {
        "repository": "click",
        "base_commit": "1111111111111111111111111111111111111111",
        "task_id": "test-task",
        "requirements": [{"id": "REQ-1"}],
    }
    with pytest.raises(SolutionValidationError, match="does not match expected"):
        validator.validate_solution_input(
            spec,
            CLICK_INTAKE_DIR,
            expected_commit_sha=SUPPORTED_CLICK_COMMIT,
        )


def test_input_validator_missing_task_id():
    validator = SolutionInputValidator()
    spec = {
        "repository": "click",
        "base_commit": SUPPORTED_CLICK_COMMIT,
        "requirements": [{"id": "REQ-1"}],
    }
    with pytest.raises(SolutionValidationError, match="missing valid 'task_id'"):
        validator.validate_solution_input(spec, CLICK_INTAKE_DIR)


def test_input_validator_missing_requirements():
    validator = SolutionInputValidator()
    spec = {
        "repository": "click",
        "base_commit": SUPPORTED_CLICK_COMMIT,
        "task_id": "test-task",
        "requirements": [],
    }
    with pytest.raises(SolutionValidationError, match="has no requirements"):
        validator.validate_solution_input(spec, CLICK_INTAKE_DIR)


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_patch_validator_unauthorized_file_modification():
    validator = SolutionPatchValidator()
    unauthorized_diff = """\
diff --git a/tests/test_basic.py b/tests/test_basic.py
--- a/tests/test_basic.py
+++ b/tests/test_basic.py
@@ -1,1 +1,2 @@
+# modified tests
"""
    val_res = validator.validate_patch(
        patch_content=unauthorized_diff,
        checkout_dir=CLICK_INTAKE_DIR,
        base_commit=SUPPORTED_CLICK_COMMIT,
        task_id="test-task",
    )
    assert val_res.valid is False
    assert val_res.validation_status == "REJECTED"
    assert "unauthorized files outside allowed set" in val_res.validation_errors[0]


@pytest.mark.skipif(not CLICK_INTAKE_DIR.exists(), reason="Click checkout not present")
def test_patch_validator_malformed_patch():
    validator = SolutionPatchValidator()
    val_res = validator.validate_patch(
        patch_content="not a patch",
        checkout_dir=CLICK_INTAKE_DIR,
        base_commit=SUPPORTED_CLICK_COMMIT,
        task_id="test-task",
    )
    assert val_res.valid is False
    assert val_res.validation_status == "REJECTED"
