"""Core engine for generating independent feature test suites from specifications."""

import hashlib
from pathlib import Path
from typing import Dict, List, Optional

from ..errors import TaskFactoryError
from ..specification.models import TaskSpecification
from .click_adapter import ClickTestAdapter
from .models import FeatureTestManifest, TestSuiteDefinition
from .serialization import (
    serialize_fail_to_pass,
    serialize_generation_report,
    serialize_pass_to_pass,
    serialize_test_manifest,
)


class FeatureTestGenerator:
    """Orchestrates deterministic generation of feature tests for task specifications."""

    GENERATOR_VERSION = "0.1.0"

    def __init__(self, workspace_root: Path):
        self.workspace_root = workspace_root
        self.adapters = {
            "click": ClickTestAdapter(),
        }

    def generate_suite_for_specification(
        self, spec: TaskSpecification
    ) -> TestSuiteDefinition:
        """Generates independent test suite for a validated specification."""
        adapter = self.adapters.get(spec.repository)
        if not adapter:
            raise TaskFactoryError(f"No test adapter registered for repo '{spec.repository}'.")

        return adapter.build_test_suite(spec)

    def persist_task_test_artifacts(
        self,
        suite: TestSuiteDefinition,
        output_dir: Path,
        overwrite: bool = False,
    ) -> Dict[str, Path]:
        """Writes generated test file, manifests, and definitions to task test folder."""
        task_dir = output_dir / suite.task_id
        tests_dir = task_dir / "tests"
        test_file = tests_dir / suite.test_module_filename
        manifest_file = task_dir / "test_manifest.json"
        fail_to_pass_file = task_dir / "fail_to_pass.json"
        pass_to_pass_file = task_dir / "pass_to_pass.json"

        if not overwrite and test_file.exists():
            raise TaskFactoryError(
                f"Feature test file already exists at '{test_file}'. "
                "Use overwrite=True to replace existing tests."
            )

        tests_dir.mkdir(parents=True, exist_ok=True)
        test_file.write_text(suite.test_module_content, encoding="utf-8")

        fail_to_pass_ids = [
            f"{suite.test_module_filename}::{c.test_id}" for c in suite.cases
        ]

        req_map: Dict[str, List[str]] = {}
        for c in suite.cases:
            for req in c.requirement_ids:
                req_map.setdefault(req, []).append(c.test_id)

        manifest = FeatureTestManifest(
            schema_version="1.0",
            task_id=suite.task_id,
            repository=suite.repository,
            base_commit=suite.base_commit,
            generator_version=self.GENERATOR_VERSION,
            test_file_path=str(test_file.relative_to(output_dir.parent.parent)),
            test_file_checksum_sha256=suite.checksum_sha256,
            fail_to_pass_tests=fail_to_pass_ids,
            pass_to_pass_tests=suite.pass_to_pass_test_files,
            requirement_coverage_map=req_map,
        )

        serialize_test_manifest(manifest, manifest_file)
        serialize_fail_to_pass(fail_to_pass_ids, fail_to_pass_file)
        serialize_pass_to_pass(suite.pass_to_pass_test_files, pass_to_pass_file)

        return {
            "test_file": test_file,
            "manifest_file": manifest_file,
            "fail_to_pass_file": fail_to_pass_file,
            "pass_to_pass_file": pass_to_pass_file,
        }
