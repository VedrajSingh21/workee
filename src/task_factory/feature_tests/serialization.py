"""Serialization and report persistence for feature test generation."""

import json
from pathlib import Path
from typing import Any, Dict, List

from .models import (
    FeatureTestManifest,
    TaskTestValidationResult,
    TestSuiteDefinition,
)


def serialize_test_manifest(manifest: FeatureTestManifest, output_path: Path) -> None:
    """Serializes test manifest to JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(manifest.to_dict(), f, indent=2, sort_keys=True)
        f.write("\n")


def serialize_fail_to_pass(fail_to_pass_tests: List[str], output_path: Path) -> None:
    """Serializes fail-to-pass test list to JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(fail_to_pass_tests, f, indent=2)
        f.write("\n")


def serialize_pass_to_pass(pass_to_pass_tests: List[str], output_path: Path) -> None:
    """Serializes pass-to-pass test list to JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(pass_to_pass_tests, f, indent=2)
        f.write("\n")


def serialize_generation_report(
    suites: List[TestSuiteDefinition],
    repository: str,
    base_commit: str,
    output_path: Path,
) -> None:
    """Serializes complete feature test generation report."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0",
        "repository": repository,
        "base_commit": base_commit,
        "generator_version": "0.1.0",
        "suites_count": len(suites),
        "suites": [s.to_dict() for s in suites],
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
        f.write("\n")


def serialize_validation_report(
    results: List[TaskTestValidationResult],
    repository: str,
    base_commit: str,
    output_path: Path,
) -> None:
    """Serializes G1 NOP and G2 Oracle validation report."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": "1.0",
        "repository": repository,
        "base_commit": base_commit,
        "evaluator_version": "0.1.0",
        "total_executions": len(results),
        "all_passed": all(r.passed for r in results),
        "executions": [r.to_dict() for r in results],
    }
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
        f.write("\n")
