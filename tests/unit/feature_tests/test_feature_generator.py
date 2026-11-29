"""Unit tests for Click test adapter and test generator."""

import pytest
from pathlib import Path
from task_factory.feature_tests.click_adapter import ClickTestAdapter
from task_factory.feature_tests.generator import FeatureTestGenerator
from task_factory.specification.models import TaskSpecification
import json


def test_click_adapter_builds_all_three_suites():
    adapter = ClickTestAdapter()
    specs_file = Path("workspace/task_specs/click/934813e4d421071a1b3db3973c02fe2721359a6e/task_specs.json")
    specs_data = json.loads(specs_file.read_text("utf-8"))

    for spec_dict in specs_data["specifications"]:
        spec = TaskSpecification.from_dict(spec_dict)
        suite = adapter.build_test_suite(spec)
        assert suite.task_id == spec.task_id
        assert suite.repository == "click"
        assert len(suite.cases) > 0
        assert suite.checksum_sha256
        assert len(suite.test_module_content) > 100


def test_feature_test_generator_dispatch():
    generator = FeatureTestGenerator(workspace_root=Path.cwd())
    specs_file = Path("workspace/task_specs/click/934813e4d421071a1b3db3973c02fe2721359a6e/task_specs.json")
    specs_data = json.loads(specs_file.read_text("utf-8"))
    spec = TaskSpecification.from_dict(specs_data["specifications"][0])

    suite = generator.generate_suite_for_specification(spec)
    assert suite.task_id == spec.task_id
    assert len(suite.cases) == 12
