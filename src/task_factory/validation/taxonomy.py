"""
Failure classification taxonomy for Quality & Validation Orchestration Engine.
"""

from __future__ import annotations

import re
from typing import Optional

from .models import FailureClassification


def classify_test_failure(
    stdout: str,
    stderr: str,
    exit_code: int,
    is_nop_context: bool = False,
) -> FailureClassification:
    """
    Classifies a test or process execution failure using the standardized taxonomy.

    Distinguishes intended behavioral test failures (e.g. absent feature in G1 NOP)
    from technical errors (syntax errors, import errors, collection crashes).
    """
    if exit_code == 0:
        return FailureClassification.NONE

    combined = f"{stdout}\n{stderr}"

    # 1. Syntax Error
    if "SyntaxError:" in combined:
        return FailureClassification.SYNTAX_ERROR

    # 2. Import / Module Error
    if "ModuleNotFoundError:" in combined or "ImportError:" in combined:
        return FailureClassification.IMPORT_ERROR

    # 3. Pytest Collection Error
    if "ERROR collecting" in combined or "error during collection" in combined:
        return FailureClassification.COLLECTION_ERROR

    # 4. Dependency / Environment Error
    if "DistributionNotFound" in combined or "VersionConflict" in combined:
        return FailureClassification.DEPENDENCY_ERROR

    # 5. Docker / Container Error
    if (
        "docker: command not found" in combined.lower()
        or "cannot connect to the docker daemon" in combined.lower()
        or "error response from daemon" in combined.lower()
        or "the term 'docker' is not recognized" in combined.lower()
    ):
        return FailureClassification.DOCKER_ERROR

    # 6. Patch Application Error
    if "error: patch failed:" in combined or "error: cannot apply" in combined or "patch does not apply" in combined:
        return FailureClassification.PATCH_APPLICATION_FAILURE

    # 7. Timeout
    if "timed out" in combined.lower() or "timeout expired" in combined.lower():
        return FailureClassification.TIMEOUT

    # 8. Behavioral Assertion Failure vs Regression/General Assertion
    has_assertion = (
        "AssertionError" in combined
        or "Failed: DID NOT RAISE" in combined
        or "FAILED " in stdout
        or re.search(r"\bFAILED\b", combined) is not None
    )

    if has_assertion:
        if is_nop_context:
            return FailureClassification.INTENDED_BEHAVIORAL_FAILURE
        return FailureClassification.ASSERTION_FAILURE

    # 9. Fallback to infrastructure error
    return FailureClassification.INFRASTRUCTURE_ERROR
