"""
Unit tests for patch builder and unified diff validation.
"""

import pytest

from task_factory.errors import SolutionValidationError
from task_factory.solutions.patch_builder import PatchBuilder

SAMPLE_DIFF = """\
diff --git a/src/click/core.py b/src/click/core.py
--- a/src/click/core.py
+++ b/src/click/core.py
@@ -10,6 +10,7 @@
 import os
+import sys
"""


def test_normalize_patch_crlf_to_lf():
    raw = "line1\r\nline2\r\n"
    normalized = PatchBuilder.normalize_patch(raw)
    assert normalized == "line1\nline2\n"
    assert "\r" not in normalized


def test_compute_sha256_deterministic():
    patch = SAMPLE_DIFF
    hash1 = PatchBuilder.compute_sha256(patch)
    hash2 = PatchBuilder.compute_sha256(patch.replace("\n", "\r\n"))
    assert hash1 == hash2
    assert len(hash1) == 64


def test_extract_modified_files():
    files = PatchBuilder.extract_modified_files(SAMPLE_DIFF)
    assert files == ["src/click/core.py"]


def test_validate_patch_structure_success():
    PatchBuilder.validate_patch_structure(SAMPLE_DIFF, task_id="test-task")


def test_validate_patch_structure_empty():
    with pytest.raises(SolutionValidationError, match="cannot be empty"):
        PatchBuilder.validate_patch_structure("", task_id="test-task")


def test_validate_patch_structure_missing_hunk():
    diff_no_hunk = "diff --git a/file.py b/file.py\n--- a/file.py\n+++ b/file.py\n"
    with pytest.raises(SolutionValidationError, match="hunk headers"):
        PatchBuilder.validate_patch_structure(diff_no_hunk, task_id="test-task")


def test_validate_patch_structure_prohibited_host_path():
    diff_host_path = SAMPLE_DIFF + "\n# C:/Users/secret/file\n"
    with pytest.raises(SolutionValidationError, match="prohibited host-specific absolute paths"):
        PatchBuilder.validate_patch_structure(diff_host_path, task_id="test-task")


def test_validate_patch_structure_path_traversal():
    diff_traversal = """\
diff --git a/../secret.py b/../secret.py
--- a/../secret.py
+++ b/../secret.py
@@ -1,1 +1,2 @@
+malicious
"""
    with pytest.raises(SolutionValidationError, match="attempts path traversal"):
        PatchBuilder.validate_patch_structure(diff_traversal, task_id="test-task")
