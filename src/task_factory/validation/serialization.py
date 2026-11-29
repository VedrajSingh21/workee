"""
Deterministic serialization, hashing, and atomic persistence for validation reports.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict

from .models import ValidationReport


def compute_file_sha256(file_path: Path) -> str:
    """Computes hexadecimal SHA-256 checksum of a single file."""
    if not file_path.is_file():
        raise FileNotFoundError(f"File not found for checksum calculation: {file_path}")

    hasher = hashlib.sha256()
    with open(file_path, "rb") as f:
        while chunk := f.read(65536):
            hasher.update(chunk)
    return hasher.hexdigest()


def compute_directory_hash(dir_path: Path, ignore_patterns: tuple[str, ...] = ("__pycache__", ".pytest_cache", ".git")) -> str:
    """
    Computes a canonical SHA-256 hash of a directory tree based on sorted
    relative file paths and file contents.
    """
    if not dir_path.is_dir():
        raise NotADirectoryError(f"Directory not found for checksum calculation: {dir_path}")

    hasher = hashlib.sha256()
    all_files: list[Path] = []

    for root, dirs, files in os.walk(dir_path):
        dirs[:] = [d for d in dirs if not any(ign in d for ign in ignore_patterns)]
        for file in sorted(files):
            if any(ign in file for ign in ignore_patterns):
                continue
            all_files.append(Path(root) / file)

    all_files.sort(key=lambda p: p.relative_to(dir_path).as_posix())

    for file_path in all_files:
        rel_path = file_path.relative_to(dir_path).as_posix().encode("utf-8")
        hasher.update(rel_path)
        hasher.update(b"\x00")
        with open(file_path, "rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        hasher.update(b"\x00")

    return hasher.hexdigest()


def serialize_json_deterministic(data: Dict[str, Any]) -> str:
    """Serializes a dictionary to deterministic formatted JSON with newline."""
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def write_validation_report_atomic(target_path: Path, report: ValidationReport, overwrite: bool = True) -> None:
    """Atomically writes a validation report to disk with overwrite protection."""
    target_path = target_path.resolve()
    target_path.parent.mkdir(parents=True, exist_ok=True)

    if target_path.exists() and not overwrite:
        raise FileExistsError(f"Target validation report already exists and overwrite is False: {target_path}")

    content = serialize_json_deterministic(report.to_dict())

    temp_fd, temp_path_str = tempfile.mkstemp(
        dir=str(target_path.parent),
        prefix=f"{target_path.stem}_",
        suffix=".tmp",
    )
    temp_path = Path(temp_path_str)

    try:
        with open(temp_fd, "w", encoding="utf-8") as f:
            f.write(content)
        temp_path.replace(target_path)
    except Exception:
        if temp_path.exists():
            temp_path.unlink()
        raise
