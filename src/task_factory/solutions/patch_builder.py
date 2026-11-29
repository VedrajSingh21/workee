"""
Controlled unified patch generation, normalization, and integrity verification.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from task_factory.errors import SolutionValidationError

DIFF_GIT_HEADER_REGEX = re.compile(r"^diff --git a/(.*?) b/(.*?)$", re.MULTILINE)
DIFF_MINUS_HEADER_REGEX = re.compile(r"^--- [ab]/(.*?)$", re.MULTILINE)
DIFF_PLUS_HEADER_REGEX = re.compile(r"^\+\+\+ [ab]/(.*?)$", re.MULTILINE)
HUNK_HEADER_REGEX = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@", re.MULTILINE)

# Prohibited host path pattern to prevent leakage of machine-specific paths
PROHIBITED_PATH_PATTERN = re.compile(r"(?:[a-zA-Z]:[\\/]|/Users/|/home/|/root/|/tmp/|/var/)")


class PatchBuilder:
    """Utilities for validating, normalizing, and calculating checksums of unified patches."""

    @staticmethod
    def normalize_patch(patch_content: str) -> str:
        """Normalizes line endings to LF and ensures a trailing newline."""
        normalized = patch_content.replace("\r\n", "\n").replace("\r", "\n")
        if not normalized.endswith("\n"):
            normalized += "\n"
        return normalized

    @staticmethod
    def compute_sha256(patch_content: str) -> str:
        """Computes the SHA-256 checksum of normalized patch content."""
        normalized = PatchBuilder.normalize_patch(patch_content)
        return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

    @staticmethod
    def extract_modified_files(patch_content: str) -> list[str]:
        """
        Extracts repository-relative paths of modified files from unified diff headers.
        Returns a sorted, deduplicated list.
        """
        normalized = PatchBuilder.normalize_patch(patch_content)
        modified_files: set[str] = set()

        # Try git diff headers
        for match in DIFF_GIT_HEADER_REGEX.finditer(normalized):
            file_a, file_b = match.group(1).strip(), match.group(2).strip()
            if file_b != "/dev/null":
                modified_files.add(file_b)
            elif file_a != "/dev/null":
                modified_files.add(file_a)

        # Also inspect --- / +++ headers if no git diff header matched
        if not modified_files:
            for match in DIFF_PLUS_HEADER_REGEX.finditer(normalized):
                path = match.group(1).strip()
                if path != "/dev/null":
                    modified_files.add(path)

        return sorted(modified_files)

    @staticmethod
    def validate_patch_structure(patch_content: str, task_id: str = "") -> None:
        """
        Validates the fundamental structure of a unified patch.
        Fails closed on empty content, malformed headers, missing hunks,
        path traversal, or prohibited absolute paths.
        """
        prefix = f"Patch for '{task_id}': " if task_id else "Patch: "

        if not patch_content or not patch_content.strip():
            raise SolutionValidationError(f"{prefix}Patch content cannot be empty.")

        normalized = PatchBuilder.normalize_patch(patch_content)

        # Prohibited path check
        if PROHIBITED_PATH_PATTERN.search(normalized):
            raise SolutionValidationError(
                f"{prefix}Patch contains prohibited host-specific absolute paths."
            )

        # Must contain at least one hunk header
        if not HUNK_HEADER_REGEX.search(normalized):
            raise SolutionValidationError(
                f"{prefix}Patch does not contain any valid unified diff hunk headers ('@@ -... +... @@')."
            )

        # Extract and check modified files
        modified_files = PatchBuilder.extract_modified_files(normalized)
        if not modified_files:
            raise SolutionValidationError(
                f"{prefix}Could not extract any modified files from diff headers."
            )

        for rel_path in modified_files:
            path_obj = Path(rel_path)
            if path_obj.is_absolute() or rel_path.startswith("/") or rel_path.startswith("\\"):
                raise SolutionValidationError(
                    f"{prefix}Modified file path '{rel_path}' must be repository-relative."
                )
            if ".." in path_obj.parts:
                raise SolutionValidationError(
                    f"{prefix}Modified file path '{rel_path}' attempts path traversal outside repository root."
                )
