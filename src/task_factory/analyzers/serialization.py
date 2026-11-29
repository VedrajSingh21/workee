"""
Deterministic serialization and atomic storage for repository analysis results.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from task_factory.analyzers.models import AnalysisResult
from task_factory.errors import TaskFactoryError


def serialize_analysis_result(result: AnalysisResult, indent: int = 2) -> str:
    """
    Serializes an AnalysisResult into deterministic, stably ordered JSON.

    Guarantees:
    - Keys are sorted alphabetically.
    - Floating point values, timestamps, and lists maintain deterministic structure.
    - Absolute host paths are strictly prohibited.
    """
    raw_dict = result.to_dict()

    # Deep verification: ensure no machine-specific absolute paths leaked into output
    _assert_no_absolute_paths(raw_dict)

    return json.dumps(raw_dict, indent=indent, sort_keys=True) + "\n"


PATH_KEYS = {"file_path", "module_path", "source_directories", "test_directories", "checkout_path"}


def _assert_no_absolute_paths(data: Any, path_prefix: str = "") -> None:
    """Verifies that no machine-specific absolute host paths leaked into path attributes."""
    if isinstance(data, dict):
        for k, v in data.items():
            current_path = f"{path_prefix}.{k}" if path_prefix else k
            if k in PATH_KEYS:
                if isinstance(v, str):
                    if Path(v).is_absolute() or v.startswith(("/", "\\", "C:", "c:")):
                        raise TaskFactoryError(f"Prohibited absolute host path detected in '{current_path}': {v!r}")
                elif isinstance(v, list):
                    for idx, item in enumerate(v):
                        if isinstance(item, str) and (Path(item).is_absolute() or item.startswith(("/", "\\", "C:", "c:"))):
                            raise TaskFactoryError(f"Prohibited absolute host path detected in '{current_path}[{idx}]': {item!r}")
            _assert_no_absolute_paths(v, current_path)
    elif isinstance(data, list):
        for idx, item in enumerate(data):
            _assert_no_absolute_paths(item, f"{path_prefix}[{idx}]")


def write_analysis_result_atomic(target_path: Path, result: AnalysisResult) -> None:
    """
    Writes analysis result JSON atomically to target_path to prevent partial corruption.

    Uses temporary file in same directory followed by os.replace, with automatic
    cleanup on failure.
    """
    target_dir = target_path.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    json_content = serialize_analysis_result(result)
    tmp_path = target_dir / f".tmp_{target_path.name}_{os.getpid()}"

    try:
        tmp_path.write_text(json_content, encoding="utf-8")
        os.replace(tmp_path, target_path)
    except Exception as exc:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise TaskFactoryError(f"Failed to atomically write analysis file to {target_path}: {exc}") from exc
