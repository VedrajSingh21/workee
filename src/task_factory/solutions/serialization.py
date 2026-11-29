"""
Deterministic serialization and atomic emission of solution patches and metadata.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from task_factory.errors import SolutionError
from task_factory.solutions.models import (
    SolutionMetadata,
    SolutionReport,
    SolutionValidationResult,
)

PROHIBITED_PATH_PATTERN = re.compile(r"(?:[a-zA-Z]:[\\/]|/Users/|/home/|/root/|/tmp/|/var/)")


def serialize_json_deterministic(data: dict[str, Any]) -> str:
    """Serializes a dictionary to deterministic JSON with sorted keys, 2-space indent, and trailing newline."""
    serialized = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"

    # Assert no machine-specific absolute host paths are present
    if PROHIBITED_PATH_PATTERN.search(serialized):
        raise SolutionError(
            "Serialized solution JSON contains prohibited host-specific absolute paths."
        )

    return serialized


def write_file_atomic(target_path: Path, content: str, overwrite: bool = False) -> None:
    """Writes a text file atomically using a temporary file in the same directory."""
    target_path = Path(target_path)
    if target_path.exists() and not overwrite:
        raise FileExistsError(
            f"Target file already exists and overwrite is False: {target_path}"
        )

    parent_dir = target_path.parent
    parent_dir.mkdir(parents=True, exist_ok=True)

    temp_fd, temp_file_path = tempfile.mkstemp(
        dir=str(parent_dir),
        prefix=f".tmp_{target_path.name}_",
        text=True,
    )

    try:
        with open(temp_fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        os.replace(temp_file_path, str(target_path))
    except Exception:
        if os.path.exists(temp_file_path):
            try:
                os.unlink(temp_file_path)
            except OSError:
                pass
        raise


def write_solution_bundle_atomic(
    task_dir: Path,
    patch_content: str,
    solution: SolutionMetadata,
    validation: SolutionValidationResult,
    overwrite: bool = False,
) -> None:
    """
    Writes implementation.patch, solution.json, and validation.json into task_dir.
    """
    task_dir = Path(task_dir)
    task_dir.mkdir(parents=True, exist_ok=True)

    # 1. implementation.patch
    if PROHIBITED_PATH_PATTERN.search(patch_content):
        raise SolutionError("Patch content contains prohibited host-specific absolute paths.")
    write_file_atomic(task_dir / "implementation.patch", patch_content, overwrite=overwrite)

    # 2. solution.json
    solution_json = serialize_json_deterministic(solution.to_dict())
    write_file_atomic(task_dir / "solution.json", solution_json, overwrite=overwrite)

    # 3. validation.json
    validation_json = serialize_json_deterministic(validation.to_dict())
    write_file_atomic(task_dir / "validation.json", validation_json, overwrite=overwrite)


def write_solution_report_atomic(
    target_path: Path,
    report: SolutionReport,
    overwrite: bool = False,
) -> None:
    """Writes solutions_report.json atomically."""
    report_json = serialize_json_deterministic(report.to_dict())
    write_file_atomic(target_path, report_json, overwrite=overwrite)
