"""Feature test models and data structures for independent behavioral test suites."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set


class TestCategory(str, Enum):
    """Category of behavioral feature test case."""
    __test__ = False
    CORE_FUNCTIONALITY = "CORE_FUNCTIONALITY"
    EDGE_CASE = "EDGE_CASE"
    ERROR_HANDLING = "ERROR_HANDLING"
    COMPATIBILITY = "COMPATIBILITY"
    REGRESSION = "REGRESSION"


class ExecutionPhase(str, Enum):
    """Validation execution gate."""
    G1_NOP = "G1_NOP"
    G2_ORACLE = "G2_ORACLE"


@dataclass(frozen=True)
class TestCaseDefinition:
    """Individual behavioral test case specification."""
    __test__ = False
    test_id: str
    requirement_ids: List[str]
    criterion_ids: List[str]
    edge_case_ids: List[str]
    category: TestCategory
    description: str
    rationale: str
    expected_outcome: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "test_id": self.test_id,
            "requirement_ids": self.requirement_ids,
            "criterion_ids": self.criterion_ids,
            "edge_case_ids": self.edge_case_ids,
            "category": self.category.value,
            "description": self.description,
            "rationale": self.rationale,
            "expected_outcome": self.expected_outcome,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TestCaseDefinition":
        return cls(
            test_id=data["test_id"],
            requirement_ids=list(data.get("requirement_ids", [])),
            criterion_ids=list(data.get("criterion_ids", [])),
            edge_case_ids=list(data.get("edge_case_ids", [])),
            category=TestCategory(data["category"]),
            description=data["description"],
            rationale=data["rationale"],
            expected_outcome=data["expected_outcome"],
        )


@dataclass
class TestSuiteDefinition:
    """Complete test suite for a specific task specification."""
    __test__ = False
    task_id: str
    repository: str
    base_commit: str
    test_module_filename: str
    test_module_content: str
    cases: List[TestCaseDefinition]
    checksum_sha256: str
    covered_requirements: List[str]
    covered_criteria: List[str]
    covered_edge_cases: List[str]
    pass_to_pass_test_files: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "repository": self.repository,
            "base_commit": self.base_commit,
            "test_module_filename": self.test_module_filename,
            "checksum_sha256": self.checksum_sha256,
            "total_cases": len(self.cases),
            "covered_requirements": self.covered_requirements,
            "covered_criteria": self.covered_criteria,
            "covered_edge_cases": self.covered_edge_cases,
            "pass_to_pass_test_files": self.pass_to_pass_test_files,
            "cases": [c.to_dict() for c in self.cases],
        }


@dataclass
class TaskTestValidationResult:
    """Execution evidence for G1 NOP and G2 Oracle verification."""
    task_id: str
    phase: ExecutionPhase
    passed: bool
    collected_count: int
    passed_count: int
    failed_count: int
    skipped_count: int
    exit_code: int
    failure_details: List[Dict[str, Any]]
    stdout_summary: str
    stderr_summary: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "phase": self.phase.value,
            "passed": self.passed,
            "collected_count": self.collected_count,
            "passed_count": self.passed_count,
            "failed_count": self.failed_count,
            "skipped_count": self.skipped_count,
            "exit_code": self.exit_code,
            "failure_details": self.failure_details,
            "stdout_summary": self.stdout_summary,
            "stderr_summary": self.stderr_summary,
        }


@dataclass
class FeatureTestManifest:
    """Manifest describing fail-to-pass and pass-to-pass requirements."""
    schema_version: str
    task_id: str
    repository: str
    base_commit: str
    generator_version: str
    test_file_path: str
    test_file_checksum_sha256: str
    fail_to_pass_tests: List[str]
    pass_to_pass_tests: List[str]
    requirement_coverage_map: Dict[str, List[str]]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "task_id": self.task_id,
            "repository": self.repository,
            "base_commit": self.base_commit,
            "generator_version": self.generator_version,
            "test_file_path": self.test_file_path,
            "test_file_checksum_sha256": self.test_file_checksum_sha256,
            "fail_to_pass_tests": self.fail_to_pass_tests,
            "pass_to_pass_tests": self.pass_to_pass_tests,
            "requirement_coverage_map": self.requirement_coverage_map,
        }
