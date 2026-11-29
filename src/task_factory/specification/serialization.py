"""
Deterministic JSON serialization and atomic file output for task specifications.
"""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from task_factory.errors import TaskFactoryError
from task_factory.specification.models import TaskSpecificationReport

# Disallow Windows drive letters (C:\ or C:/) or unix root paths (/Users/, /home/) leaking into serialized output
PROHIBITED_PATH_PATTERN = re.compile(
    r'(?:[a-zA-Z]:[\\/]|/Users/|/home/|/root/|/tmp/|/var/)'
)


def serialize_task_specification_report(report: TaskSpecificationReport) -> str:
    """
    Serializes a TaskSpecificationReport to deterministic JSON.
    Guarantees sorted keys, 2-space indentation, and asserts zero host-path leakage.
    """
    data = report.to_dict()
    json_str = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False)

    # Absolute host-path leakage assertion
    match = PROHIBITED_PATH_PATTERN.search(json_str)
    if match:
        raise TaskFactoryError(
            f"Prohibited absolute host path detected in serialized task specification output: {match.group(0)}"
        )

    return json_str


def write_task_specification_report_atomic(
    output_path: Path,
    report: TaskSpecificationReport,
    overwrite: bool = False,
) -> Path:
    """
    Writes a TaskSpecificationReport atomically to disk.
    Creates parent directories if necessary and guards against unintended overwrites.
    """
    resolved_path = output_path.resolve()

    if resolved_path.exists() and not overwrite:
        raise TaskFactoryError(
            f"Task specifications destination already exists: {resolved_path}. "
            "Refusing to silently overwrite without overwrite flag."
        )

    resolved_path.parent.mkdir(parents=True, exist_ok=True)
    serialized_data = serialize_task_specification_report(report)

    # Write to temporary file in the same directory, then atomic rename
    temp_file = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=resolved_path.parent,
        delete=False,
        suffix=".tmp",
    )
    temp_path = Path(temp_file.name)
    try:
        temp_file.write(serialized_data)
        temp_file.write("\n")
        temp_file.flush()
        temp_file.close()

        temp_path.replace(resolved_path)
    except Exception as exc:
        if temp_path.exists():
            temp_path.unlink()
        raise TaskFactoryError(f"Failed to atomically write task specification report: {exc}") from exc

    return resolved_path
