"""Feature test suite validator verifying completeness and non-leakage."""

from typing import List, Set

from ..errors import TaskFactoryError
from ..specification.models import TaskSpecification
from .models import TestSuiteDefinition


class FeatureTestValidator:
    """Validates generated feature test suites against specifications and anti-leakage rules."""

    def validate_suite(
        self, suite: TestSuiteDefinition, spec: TaskSpecification
    ) -> List[str]:
        """Validates that all specification requirements and criteria are mapped and covered."""
        issues: List[str] = []

        if suite.task_id != spec.task_id:
            issues.append(f"Task ID mismatch: {suite.task_id} vs {spec.task_id}")

        if not suite.cases:
            issues.append("Test suite contains zero test cases.")

        test_ids: Set[str] = set()
        for case in suite.cases:
            if case.test_id in test_ids:
                issues.append(f"Duplicate test ID '{case.test_id}' in suite.")
            test_ids.add(case.test_id)

            if not case.requirement_ids and not case.criterion_ids:
                issues.append(f"Test case '{case.test_id}' has no requirement or criterion mapping.")

        # Check coverage of mandatory requirements
        spec_req_ids = {
            r.requirement_id
            for r in spec.requirements
            if (getattr(r.priority, "value", r.priority) in ("P0_CORE", "P1_IMPORTANT"))
        }
        covered_req_ids = set(suite.covered_requirements)
        missing_reqs = spec_req_ids - covered_req_ids
        if missing_reqs:
            issues.append(f"Missing test coverage for mandatory requirements: {missing_reqs}")

        # Check anti-leakage: test content should not mention private adapter methods or reference patches
        forbidden_terms = [
            "ClickSolutionAdapter",
            "implementation.patch",
            "solution.patch",
            "workspace/solutions",
            "_build_dependent_options_solution",
        ]
        for term in forbidden_terms:
            if term in suite.test_module_content:
                issues.append(f"Anti-leakage violation: forbidden term '{term}' found in test content.")

        return issues
