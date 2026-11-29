"""
Unit tests for quality gates, prerequisite blocking, and state transitions.
"""

from pathlib import Path

from task_factory.validation.gates.base import BaseQualityGate, TaskValidationContext
from task_factory.validation.gates.g0_baseline import BaselineIntegrityGate
from task_factory.validation.gates.g1_nop import NopValidationGate
from task_factory.validation.gates.g2_oracle import OracleValidationGate
from task_factory.validation.gates.g3_mutation import MutationTestingGate
from task_factory.validation.gates.g4_blind_solver import BlindSolverValidationGate
from task_factory.validation.gates.g5_novelty import FeatureNoveltyGate
from task_factory.validation.gates.g6_distinctness import TaskDistinctnessGate
from task_factory.validation.models import (
    FailureClassification,
    GateResult,
    GateState,
    TaskPackageManifest,
)


def _make_dummy_manifest(
    task_id: str = "task_test",
    task_name: str = "click/option-dependent",
    base_commit: str = BaselineIntegrityGate.PINNED_CLICK_BASELINE,
    test_count: int = 10,
    patch_hash: str = "patch_hash_1",
) -> TaskPackageManifest:
    return TaskPackageManifest(
        task_id=task_id,
        task_dir=f"tasks/{task_id}",
        task_name=task_name,
        schema_version="1.4",
        base_commit=base_commit,
        package_hash="pkg_hash_1",
        patch_hash=patch_hash,
        test_hash="test_hash_1",
        instruction_word_count=200,
        test_count=test_count,
    )


def test_prerequisite_blocking():
    class DependentGate(BaseQualityGate):
        gate_id = "TEST_DEP"
        gate_name = "Dependent Gate"
        is_mandatory = True
        dependencies = ["G0"]

        def run_gate(self, context: TaskValidationContext) -> GateResult:
            return GateResult(
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                state=GateState.PASS,
                is_mandatory=True,
                execution_command="dummy",
                start_time_utc="",
                end_time_utc="",
                duration_seconds=0.1,
            )

    gate = DependentGate()
    manifest = _make_dummy_manifest()
    ctx = TaskValidationContext(
        task_dir=Path("tasks/dummy"),
        task_manifest=manifest,
        intake_dir=Path("workspace/intake"),
        workspace_root=Path("."),
        python_bin="python",
        previous_results={},  # G0 missing!
    )

    res = gate.execute(ctx)
    assert res.state == GateState.BLOCKED
    assert "Prerequisite gate 'G0' did not pass" in res.failure_message


def test_g0_baseline_commit_mismatch(tmp_path: Path):
    manifest = _make_dummy_manifest(base_commit="1111111111111111111111111111111111111111")
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=tmp_path / "intake",
        workspace_root=tmp_path,
        python_bin="python",
    )
    gate = BaselineIntegrityGate()
    res = gate.execute(ctx)
    assert res.state == GateState.FAIL
    assert res.failure_classification == FailureClassification.INTEGRITY_FAILURE
    assert "does not match pinned Click baseline" in res.failure_message


def test_g0_baseline_missing_intake_dir(tmp_path: Path):
    manifest = _make_dummy_manifest()
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=tmp_path / "nonexistent_intake",
        workspace_root=tmp_path,
        python_bin="python",
    )
    gate = BaselineIntegrityGate()
    res = gate.execute(ctx)
    assert res.state == GateState.FAIL
    assert "Intake repository checkout directory not found" in res.failure_message


def test_g1_nop_missing_test_files(tmp_path: Path):
    manifest = _make_dummy_manifest()
    task_dir = tmp_path / "task"
    (task_dir / "tests").mkdir(parents=True)
    ctx = TaskValidationContext(
        task_dir=task_dir,
        task_manifest=manifest,
        intake_dir=tmp_path / "intake",
        workspace_root=tmp_path,
        python_bin="python",
    )
    gate = NopValidationGate()
    res = gate.run_gate(ctx)
    assert res.state == GateState.FAIL
    assert "No test files found" in res.failure_message


def test_g2_oracle_missing_patch(tmp_path: Path):
    manifest = _make_dummy_manifest()
    task_dir = tmp_path / "task"
    task_dir.mkdir(parents=True)
    ctx = TaskValidationContext(
        task_dir=task_dir,
        task_manifest=manifest,
        intake_dir=tmp_path / "intake",
        workspace_root=tmp_path,
        python_bin="python",
    )
    gate = OracleValidationGate()
    res = gate.run_gate(ctx)
    assert res.state == GateState.FAIL
    assert res.failure_classification == FailureClassification.PATCH_APPLICATION_FAILURE


def test_g3_mutation_testing_not_run_by_default(tmp_path: Path):
    manifest = _make_dummy_manifest()
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=tmp_path / "intake",
        workspace_root=tmp_path,
        python_bin="python",
        options={},
    )
    gate = MutationTestingGate()
    res = gate.run_gate(ctx)
    assert res.state == GateState.NOT_RUN
    assert res.is_mandatory is False


def test_g0_baseline_full_regression_passes(tmp_path: Path):
    manifest = _make_dummy_manifest()
    intake_dir = Path("workspace/intake/click")
    if not intake_dir.is_dir():
        intake_dir = tmp_path / "intake"
        intake_dir.mkdir(parents=True)
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=intake_dir,
        workspace_root=tmp_path,
        python_bin="python",
        options={"fast_baseline": False, "skip_baseline_regression": False},
    )
    gate = BaselineIntegrityGate()
    gate.verify_pinned_baseline = lambda d, c: (True, c)
    # If run in real intake, it verifies full regression; if mocked, tests G0 flow
    # Here we mock subprocess.run to simulate green full suite
    import subprocess
    orig_run = subprocess.run
    def mock_run(cmd, *args, **kwargs):
        if "pytest" in cmd:
            return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="100 passed", stderr="")
        return orig_run(cmd, *args, **kwargs)
    
    import unittest.mock as mock
    with mock.patch("subprocess.run", side_effect=mock_run):
        res = gate.run_gate(ctx)
        assert res.state == GateState.PASS
        assert res.metrics["baseline_mode"] == "FULL_BASELINE_REGRESSION"
        assert res.metrics["test_target"] == "tests"


def test_g0_baseline_fast_subset_cannot_pass(tmp_path: Path):
    manifest = _make_dummy_manifest()
    intake_dir = Path("workspace/intake/click")
    if not intake_dir.is_dir():
        intake_dir = tmp_path / "intake"
        intake_dir.mkdir(parents=True)
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=intake_dir,
        workspace_root=tmp_path,
        python_bin="python",
        options={"fast_baseline": True, "skip_baseline_regression": False},
    )
    gate = BaselineIntegrityGate()
    gate.verify_pinned_baseline = lambda d, c: (True, c)
    
    import subprocess
    import unittest.mock as mock
    orig_run = subprocess.run
    def mock_run(cmd, *args, **kwargs):
        if "pytest" in cmd:
            return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="10 passed", stderr="")
        return orig_run(cmd, *args, **kwargs)

    with mock.patch("subprocess.run", side_effect=mock_run):
        res = gate.run_gate(ctx)
        # MUST NOT PASS: Must be SKIPPED with DIAGNOSTIC_ONLY
        assert res.state == GateState.SKIPPED
        assert res.state != GateState.PASS
        assert res.failure_classification == FailureClassification.DIAGNOSTIC_ONLY
        assert res.metrics["baseline_mode"] == "DIAGNOSTIC_FAST_SUBSET"
        assert res.metrics["test_target"] == "tests/test_basic.py"
        assert "does not satisfy mandatory full baseline regression" in res.failure_message


def test_g0_baseline_fast_subset_failure_reports_fail(tmp_path: Path):
    manifest = _make_dummy_manifest()
    intake_dir = Path("workspace/intake/click")
    if not intake_dir.is_dir():
        intake_dir = tmp_path / "intake"
        intake_dir.mkdir(parents=True)
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=intake_dir,
        workspace_root=tmp_path,
        python_bin="python",
        options={"fast_baseline": True, "skip_baseline_regression": False},
    )
    gate = BaselineIntegrityGate()
    gate.verify_pinned_baseline = lambda d, c: (True, c)

    import subprocess
    import unittest.mock as mock
    orig_run = subprocess.run
    def mock_run(cmd, *args, **kwargs):
        if "pytest" in cmd:
            return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="1 failed", stderr="error")
        return orig_run(cmd, *args, **kwargs)

    with mock.patch("subprocess.run", side_effect=mock_run):
        res = gate.run_gate(ctx)
        assert res.state == GateState.FAIL
        assert res.failure_classification == FailureClassification.REGRESSION_FAILURE
        assert "Diagnostic baseline subset failed" in res.failure_message


def test_g0_baseline_skipped_regression_fails_gate(tmp_path: Path):
    manifest = _make_dummy_manifest()
    intake_dir = Path("workspace/intake/click")
    if not intake_dir.is_dir():
        # Fallback dummy dir if not present
        intake_dir = tmp_path / "intake"
        intake_dir.mkdir(parents=True)
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=intake_dir,
        workspace_root=tmp_path,
        python_bin="python",
        options={"skip_baseline_regression": True},
    )
    gate = BaselineIntegrityGate()
    # Mocking verify_pinned_baseline on gate to pass commit check
    gate.verify_pinned_baseline = lambda d, c: (True, c)
    res = gate.run_gate(ctx)
    assert res.state == GateState.SKIPPED
    assert res.failure_classification == FailureClassification.REGRESSION_FAILURE
    assert "cannot receive overall PASS" in res.failure_message


def test_g3_mutation_testing_blocked_when_enabled_without_engine(tmp_path: Path):
    manifest = _make_dummy_manifest()
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=tmp_path / "intake",
        workspace_root=tmp_path,
        python_bin="python",
        options={"enable_mutation_testing": True},
    )
    gate = MutationTestingGate()
    res = gate.run_gate(ctx)
    assert res.state == GateState.BLOCKED
    assert res.failure_classification == FailureClassification.INFRASTRUCTURE_ERROR
    assert "Synthetic or simulated PASS is prohibited" in res.failure_message


def test_g4_blind_solver_blocked_when_enabled_without_solver(tmp_path: Path):
    manifest = _make_dummy_manifest()
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=tmp_path / "intake",
        workspace_root=tmp_path,
        python_bin="python",
        options={"enable_blind_solver": True},
    )
    gate = BlindSolverValidationGate()
    res = gate.run_gate(ctx)
    assert res.state == GateState.BLOCKED
    assert res.failure_classification == FailureClassification.INFRASTRUCTURE_ERROR
    assert "Synthetic or simulated PASS is prohibited" in res.failure_message


def test_g4_blind_solver_not_run_by_default(tmp_path: Path):
    manifest = _make_dummy_manifest()
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=tmp_path / "intake",
        workspace_root=tmp_path,
        python_bin="python",
        options={},
    )
    gate = BlindSolverValidationGate()
    res = gate.run_gate(ctx)
    assert res.state == GateState.NOT_RUN
    assert res.is_mandatory is False


def test_g5_novelty_missing_core_py(tmp_path: Path):
    manifest = _make_dummy_manifest()
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=tmp_path / "empty_intake",
        workspace_root=tmp_path,
        python_bin="python",
    )
    gate = FeatureNoveltyGate()
    res = gate.run_gate(ctx)
    assert res.state == GateState.FAIL
    assert "Missing core.py" in res.failure_message


def test_g6_distinctness_trivial_test_count_rejected(tmp_path: Path):
    manifest = _make_dummy_manifest(test_count=1)  # < 3
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=manifest,
        intake_dir=tmp_path / "intake",
        workspace_root=tmp_path,
        python_bin="python",
        all_task_manifests=[manifest],
    )
    gate = TaskDistinctnessGate()
    res = gate.run_gate(ctx)
    assert res.state == GateState.FAIL
    assert "fails non-triviality threshold" in res.failure_message


def test_g6_distinctness_duplicate_name_rejected(tmp_path: Path):
    m1 = _make_dummy_manifest(task_id="t1", task_name="click/same-name")
    m2 = _make_dummy_manifest(task_id="t2", task_name="click/same-name")
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=m1,
        intake_dir=tmp_path / "intake",
        workspace_root=tmp_path,
        python_bin="python",
        all_task_manifests=[m1, m2],
    )
    gate = TaskDistinctnessGate()
    res = gate.run_gate(ctx)
    assert res.state == GateState.FAIL
    assert "Duplicate task name" in res.failure_message


def test_g6_distinctness_duplicate_patch_hash_rejected(tmp_path: Path):
    m1 = _make_dummy_manifest(task_id="t1", task_name="click/task-1", patch_hash="identical_hash")
    m2 = _make_dummy_manifest(task_id="t2", task_name="click/task-2", patch_hash="identical_hash")
    ctx = TaskValidationContext(
        task_dir=tmp_path / "task",
        task_manifest=m1,
        intake_dir=tmp_path / "intake",
        workspace_root=tmp_path,
        python_bin="python",
        all_task_manifests=[m1, m2],
    )
    gate = TaskDistinctnessGate()
    res = gate.run_gate(ctx)
    assert res.state == GateState.FAIL
    assert "shares identical patch" in res.failure_message
