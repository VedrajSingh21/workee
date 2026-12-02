"""
Unified Quality & Validation Orchestration Engine.
Coordinates quality gates, task manifest generation, and deterministic evidence collection.
"""

from __future__ import annotations

import ast
import datetime
import hashlib
import os
import platform
import re
import sys
import tomllib
from pathlib import Path
from typing import Any, Dict, List, Optional

from task_factory.git import get_git_version

from .gates import (
    BaseQualityGate,
    BaselineIntegrityGate,
    BlindSolverValidationGate,
    FeatureNoveltyGate,
    MutationTestingGate,
    NopValidationGate,
    OracleValidationGate,
    TaskDistinctnessGate,
    TaskValidationContext,
)
from .models import (
    FailureClassification,
    GateResult,
    GateState,
    TaskPackageManifest,
    TaskValidationResult,
    ValidationReport,
)
from .serialization import (
    compute_directory_hash,
    compute_file_sha256,
    write_validation_report_atomic,
)


class QualityValidationEngine:
    """
    Coordinates quality gates, task-level execution, evidence collection,
    and report generation across benchmark tasks.
    """

    ENGINE_VERSION = "1.0.0"

    def __init__(
        self,
        workspace_root: Path,
        tasks_dir: Optional[Path] = None,
        intake_dir: Optional[Path] = None,
        python_bin: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        repo_id: Optional[str] = None,
        commit_sha: Optional[str] = None,
    ):
        self.workspace_root = workspace_root.resolve()
        self.tasks_dir = (tasks_dir or (self.workspace_root / "tasks")).resolve()
        self.repo_id = repo_id or "click"
        self.commit_sha = commit_sha or ""
        self.intake_dir = (intake_dir or (self.workspace_root / "workspace" / "intake" / self.repo_id)).resolve()
        self.python_bin = python_bin or sys.executable
        self.timeout_seconds = float(timeout_seconds) if timeout_seconds is not None else 180.0

        # Registered quality gates in logical execution order
        self.gates: List[BaseQualityGate] = [
            BaselineIntegrityGate(),
            NopValidationGate(),
            OracleValidationGate(),
            MutationTestingGate(),
            BlindSolverValidationGate(),
            FeatureNoveltyGate(),
            TaskDistinctnessGate(),
        ]

    def discover_benchmark_tasks(self, task_filter: Optional[str] = None) -> List[TaskPackageManifest]:
        """
        Discovers all benchmark tasks in tasks_dir, computes integrity hashes,
        and returns their package manifests. Ignores infrastructure-only smoke tests.
        """
        if not self.tasks_dir.is_dir():
            raise FileNotFoundError(f"Tasks directory not found: {self.tasks_dir}")

        manifests: List[TaskPackageManifest] = []

        for entry in sorted(self.tasks_dir.iterdir()):
            if not entry.is_dir():
                continue
            toml_path = entry / "task.toml"
            if not toml_path.is_file():
                continue

            try:
                cfg = tomllib.loads(toml_path.read_text(encoding="utf-8"))
            except Exception:
                continue

            task_name = cfg.get("task", {}).get("name", "")
            # Skip infrastructure smoke tests
            if "smoke_test" in entry.name or "smoke-test" in task_name:
                continue

            # Apply task filter if requested
            if task_filter:
                if task_filter not in (entry.name, task_name, task_name.split("/")[-1]):
                    continue

            manifest = self.build_task_manifest(entry, cfg)
            manifests.append(manifest)

        return manifests

    def build_task_manifest(self, task_dir: Path, cfg: Dict[str, Any]) -> TaskPackageManifest:
        """Constructs an integrity manifest with canonical hashes for a task package."""
        task_name = cfg.get("task", {}).get("name", task_dir.name)
        schema_version = str(cfg.get("schema_version", "1.4"))

        # Extract base commit from Dockerfile or default Click baseline
        dockerfile_path = task_dir / "environment" / "Dockerfile"
        base_commit = BaselineIntegrityGate.PINNED_CLICK_BASELINE
        if dockerfile_path.is_file():
            dockerfile_text = dockerfile_path.read_text(encoding="utf-8")
            match = re.search(r"git checkout\s+([0-9a-fA-F]{40})", dockerfile_text)
            if match:
                base_commit = match.group(1).lower()

        # Compute package hash
        package_hash = compute_directory_hash(task_dir)

        # Patch hash
        patch_file = task_dir / "solution" / "implementation.patch"
        patch_hash = compute_file_sha256(patch_file) if patch_file.is_file() else ""

        # Test hash, per-file test counts, and total test count
        tests_dir = task_dir / "tests"
        test_files = sorted(list(tests_dir.glob("test_*.py")))
        test_hash = ""
        test_count = 0
        per_file_test_counts: Dict[str, int] = {}

        if test_files:
            # Composite test hash across all test files
            hasher = hashlib.sha256()
            for tf in test_files:
                tf_bytes = tf.read_bytes()
                hasher.update(tf.name.encode("utf-8"))
                hasher.update(tf_bytes)
                
                # Count top-level test functions using AST
                file_test_count = 0
                try:
                    tree = ast.parse(tf_bytes.decode("utf-8", errors="replace"), filename=str(tf))
                    for node in tree.body:
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            if node.name.startswith("test_"):
                                file_test_count += 1
                except Exception:
                    # Fallback to regex if AST parse fails
                    content = tf_bytes.decode("utf-8", errors="replace")
                    file_test_count = len([line for line in content.splitlines() if line.strip().startswith("def test_")])

                per_file_test_counts[tf.name] = file_test_count
                test_count += file_test_count

            test_hash = hasher.hexdigest()

        # Instruction word count
        inst_file = task_dir / "instruction.md"
        word_count = len(inst_file.read_text(encoding="utf-8").split()) if inst_file.is_file() else 0

        return TaskPackageManifest(
            task_id=task_dir.name,
            task_dir=task_dir.as_posix(),
            task_name=task_name,
            schema_version=schema_version,
            base_commit=base_commit,
            package_hash=package_hash,
            patch_hash=patch_hash,
            test_hash=test_hash,
            instruction_word_count=word_count,
            test_count=test_count,
            per_file_test_counts=per_file_test_counts,
        )

    def validate_task(
        self,
        manifest: TaskPackageManifest,
        all_manifests: List[TaskPackageManifest],
        options: Optional[Dict[str, Any]] = None,
    ) -> TaskValidationResult:
        """Executes all registered quality gates for a single task."""
        task_dir = Path(manifest.task_dir)
        opts = dict(options or {})
        if opts.get("enable_mutation_testing") and "mutation_engine" not in opts:
            from .mutation import DiffScopedMutationEngine

            opts["mutation_engine"] = DiffScopedMutationEngine()

        context = TaskValidationContext(
            task_dir=task_dir,
            task_manifest=manifest,
            intake_dir=self.intake_dir,
            workspace_root=self.workspace_root,
            python_bin=self.python_bin,
            timeout_seconds=self.timeout_seconds,
            all_task_manifests=all_manifests,
            previous_results={},
            options=opts,
        )

        gate_results: Dict[str, GateResult] = {}
        passed_mandatory: List[str] = []
        failed_mandatory: List[str] = []
        blocked_gates: List[str] = []
        skipped_gates: List[str] = []
        failed_optional_gates: List[str] = []

        mandatory_gates = [g.gate_id for g in self.gates if g.is_mandatory]
        for gate in self.gates:
            res = gate.execute(context)
            gate_results[gate.gate_id] = res
            context.previous_results[gate.gate_id] = res

            if res.state == GateState.PASS:
                if gate.is_mandatory:
                    passed_mandatory.append(gate.gate_id)
            elif res.state in (GateState.FAIL, GateState.ERROR):
                if gate.is_mandatory:
                    failed_mandatory.append(gate.gate_id)
                elif gate.gate_id == "G4":
                    failed_optional_gates.append(gate.gate_id)
            elif res.state == GateState.BLOCKED:
                blocked_gates.append(gate.gate_id)
                if gate.is_mandatory:
                    failed_mandatory.append(gate.gate_id)
                elif gate.gate_id == "G4":
                    failed_optional_gates.append(gate.gate_id)
            elif res.state == GateState.SKIPPED:
                skipped_gates.append(gate.gate_id)
                if gate.is_mandatory:
                    failed_mandatory.append(gate.gate_id)
                elif gate.gate_id == "G4":
                    failed_optional_gates.append(gate.gate_id)
            elif res.state == GateState.NOT_RUN:
                if gate.is_mandatory:
                    failed_mandatory.append(gate.gate_id)

        # Overall task state: PASS iff every mandatory gate passed AND enabled G4 passed (NOT_RUN stays non-blocking)
        all_mandatory_passed = all(gid in passed_mandatory for gid in mandatory_gates)
        overall_state = (
            GateState.PASS
            if all_mandatory_passed and len(failed_mandatory) == 0 and len(failed_optional_gates) == 0
            else GateState.FAIL
        )

        return TaskValidationResult(
            task_manifest=manifest,
            overall_state=overall_state,
            gate_results=gate_results,
            passed_mandatory_gates=passed_mandatory,
            failed_mandatory_gates=failed_mandatory,
            blocked_gates=blocked_gates,
            skipped_gates=skipped_gates,
            failed_optional_gates=failed_optional_gates,
        )

    def validate_all(
        self,
        task_filter: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> ValidationReport:
        """Validates all discovered benchmark tasks and produces an audit report."""
        manifests = self.discover_benchmark_tasks(task_filter=task_filter)
        if not manifests:
            raise ValueError(f"No benchmark tasks found matching filter: {task_filter}")

        report_id = f"val_{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()

        harbor_version = "0.25.0"
        try:
            import harbor
            harbor_version = getattr(harbor, "__version__", "0.25.0")
        except Exception:
            pass

        task_results: List[TaskValidationResult] = []
        for manifest in manifests:
            result = self.validate_task(manifest, all_manifests=manifests, options=options)
            task_results.append(result)

        passed_count = sum(1 for t in task_results if t.overall_state == GateState.PASS)
        failed_count = sum(1 for t in task_results if t.overall_state != GateState.PASS)

        summary = {
            "total_tasks_evaluated": len(task_results),
            "passed_tasks_count": passed_count,
            "failed_tasks_count": failed_count,
            "overall_status": "ALL_PASSED" if failed_count == 0 else "VALIDATION_FAILED",
        }

        environment = {
            "repository_id": self.repo_id,
            "commit_sha": self.commit_sha,
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "git_version": get_git_version(),
            "workspace_root": self.workspace_root.as_posix(),
        }

        return ValidationReport(
            report_id=report_id,
            timestamp_utc=now_utc,
            engine_version=self.ENGINE_VERSION,
            harbor_version=harbor_version,
            environment=environment,
            task_results=task_results,
            summary=summary,
        )
