"""
Deterministic serialization and atomic storage for Discovery Engine deliverables.
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

from task_factory.discovery.models import DiscoveryReport
from task_factory.errors import TaskFactoryError


def serialize_discovery_report(report: DiscoveryReport) -> str:
    """Serializes DiscoveryReport to canonical, sorted JSON string."""
    data = report.to_dict()
    return json.dumps(data, indent=2, sort_keys=True)


def _assert_no_absolute_paths(obj: object) -> None:
    """Verifies that no host-specific personal absolute paths leak into serialized path keys."""
    path_keys = {"file_path", "checkout_path", "source_directories", "test_directories"}

    def _walk(item: object) -> None:
        if isinstance(item, dict):
            for k, v in item.items():
                if k in path_keys and isinstance(v, str):
                    if (
                        v.startswith("/")
                        or (len(v) >= 3 and v[1:3] == ":\\")
                        or (len(v) >= 3 and v[1:3] == ":/")
                        or "Users" in v
                        or "home" in v
                    ):
                        raise TaskFactoryError(f"Prohibited absolute host path detected in key {k!r}: {v!r}")
                _walk(v)
        elif isinstance(item, list):
            for elem in item:
                _walk(elem)

    _walk(obj)


def write_discovery_report_atomic(
    target_path: Path,
    report: DiscoveryReport,
    overwrite: bool = False,
) -> None:
    """
    Atomically writes DiscoveryReport to disk.
    If overwrite is False and file exists, raises TaskFactoryError to protect existing artifacts.
    """
    if target_path.exists() and not overwrite:
        raise TaskFactoryError(
            f"Discovery report destination already exists: {target_path}. "
            "Refusing to silently overwrite existing discovery artifact."
        )

    data_dict = report.to_dict()
    _assert_no_absolute_paths(data_dict)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = target_path.parent / f".tmp_discovery_{uuid.uuid4().hex}.json"

    json_str = serialize_discovery_report(report)
    try:
        temp_path.write_text(json_str + "\n", encoding="utf-8")
        os.replace(temp_path, target_path)
    except Exception as exc:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass
        raise TaskFactoryError(f"Failed to atomically write discovery report to {target_path}: {exc}") from exc
