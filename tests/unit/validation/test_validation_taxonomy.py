"""
Unit tests for the failure classification taxonomy.
"""

from task_factory.validation.models import FailureClassification
from task_factory.validation.taxonomy import classify_test_failure


def test_classify_success():
    assert classify_test_failure("all passed", "", 0) == FailureClassification.NONE


def test_classify_syntax_error():
    stdout = "File 'test.py', line 1\n    def foo(\nSyntaxError: invalid syntax"
    assert classify_test_failure(stdout, "", 1) == FailureClassification.SYNTAX_ERROR


def test_classify_import_error():
    stdout = "ImportError: cannot import name 'Option' from 'click'"
    assert classify_test_failure(stdout, "", 1) == FailureClassification.IMPORT_ERROR

    stderr = "ModuleNotFoundError: No module named 'click.nonexistent'"
    assert classify_test_failure("", stderr, 1) == FailureClassification.IMPORT_ERROR


def test_classify_collection_error():
    stdout = "ERROR collecting tests/test_demo.py\n1 error during collection"
    assert classify_test_failure(stdout, "", 1) == FailureClassification.COLLECTION_ERROR


def test_classify_docker_error():
    stderr = "docker: Cannot connect to the Docker daemon at unix:///var/run/docker.sock."
    assert classify_test_failure("", stderr, 1) == FailureClassification.DOCKER_ERROR


def test_classify_patch_application_failure():
    stderr = "error: patch failed: src/click/core.py:100\nerror: cannot apply patch"
    assert classify_test_failure("", stderr, 1) == FailureClassification.PATCH_APPLICATION_FAILURE


def test_classify_timeout():
    stderr = "Command timed out after 60 seconds"
    assert classify_test_failure("", stderr, 1) == FailureClassification.TIMEOUT


def test_classify_behavioral_failure_in_nop_context():
    stdout = "FAILED tests/test_dependent.py::test_missing_required - AssertionError: assert False"
    assert classify_test_failure(stdout, "", 1, is_nop_context=True) == FailureClassification.INTENDED_BEHAVIORAL_FAILURE


def test_classify_assertion_failure_in_standard_context():
    stdout = "FAILED tests/test_dependent.py::test_missing_required - AssertionError: assert False"
    assert classify_test_failure(stdout, "", 1, is_nop_context=False) == FailureClassification.ASSERTION_FAILURE


def test_classify_fallback_infrastructure_error():
    assert classify_test_failure("unexpected process termination", "", 137) == FailureClassification.INFRASTRUCTURE_ERROR
