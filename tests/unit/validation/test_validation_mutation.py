"""
Comprehensive unit and integration tests for Scope A baseline hardening (G2/G5/G6)
and Scope B deterministic diff-scoped G3 Mutation Testing.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from task_factory.git import run_git
from task_factory.validation.engine import QualityValidationEngine
from task_factory.validation.gates.base import TaskValidationContext
from task_factory.validation.gates.g0_baseline import BaselineIntegrityGate
from task_factory.validation.gates.g3_mutation import MutationTestingGate
from task_factory.validation.gates.g5_novelty import FeatureNoveltyGate
from task_factory.validation.gates.g6_distinctness import TaskDistinctnessGate
from task_factory.validation.models import FailureClassification, GateState, TaskPackageManifest
from task_factory.validation.serialization import (
    compute_file_sha256,
    serialize_json_deterministic,
)
from task_factory.validation.mutation import (
    DiffScopedMutationEngine,
    MutantCandidate,
    MutantEvaluationResult,
    MutantStatus,
    compute_mutation_score_metrics,
    generate_mutants_for_file,
    generate_mutants_from_patch,
    parse_patch_added_lines,
)


def _init_mini_repo(repo_dir: Path) -> str:
    """Initializes a clean git repo mimicking a Click-like layout and returns HEAD SHA."""
    (repo_dir / "src" / "pkg").mkdir(parents=True)
    (repo_dir / "tests").mkdir(parents=True)
    (repo_dir / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo_dir / "src" / "pkg" / "core.py").write_text(
        '"""Unmodified module docstring."""\n'
        "def existing_fn(x: int) -> int:\n"
        "    if x > 0:\n"
        "        return x + 1\n"
        "    return 0\n",
        encoding="utf-8",
    )
    (repo_dir / "tests" / "test_basic.py").write_text(
        "from pkg.core import existing_fn\n\n"
        "def test_existing():\n"
        "    assert existing_fn(1) == 2\n"
        "    assert existing_fn(-1) == 0\n",
        encoding="utf-8",
    )
    run_git(["init", "-b", "main"], cwd=repo_dir)
    run_git(["config", "user.email", "test@example.com"], cwd=repo_dir)
    run_git(["config", "user.name", "Tester"], cwd=repo_dir)
    run_git(["add", "."], cwd=repo_dir)
    run_git(["commit", "-m", "baseline"], cwd=repo_dir)
    return run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()


def _make_manifest(task_dir: Path, base_commit: str, task_id: str = "click_mini") -> TaskPackageManifest:
    patch_file = task_dir / "solution" / "implementation.patch"
    patch_hash = hashlib.sha256(patch_file.read_bytes()).hexdigest() if patch_file.is_file() else ""
    return TaskPackageManifest(
        task_id=task_id,
        task_dir=task_dir.as_posix(),
        task_name="click/mini-feature",
        schema_version="1.4",
        base_commit=base_commit,
        package_hash="pkg_hash",
        patch_hash=patch_hash,
        test_hash="test_hash",
        instruction_word_count=50,
        test_count=4,
    )


# =============================================================================
# 1. Patch-hunk scoping & non-mutation outside patch
# =============================================================================
def test_parse_patch_added_lines_and_scoping_ignores_untouched_code(tmp_path: Path):
    """Mutants are strictly generated on added/modified Python lines, never untouched lines."""
    src_file = tmp_path / "src" / "pkg" / "core.py"
    src_file.parent.mkdir(parents=True)
    patched_code = (
        "def untouched(x: int) -> bool:\n"
        "    if x == 0 and True:\n"
        "        return False\n"
        "    return True\n\n"
        "def added_feature(flag: bool, val: int) -> int:\n"
        '    """Feature docstring True == False should not mutate."""\n'
        "    if not flag:\n"
        "        raise ValueError('bad')\n"
        "    if val >= 2 and flag is True:\n"
        "        return 10\n"
        "    return 0\n"
    )
    src_file.write_text(patched_code, encoding="utf-8")

    # Patch only touches lines 6..12 (added_feature); lines 1..4 are untouched
    patch_text = (
        "diff --git a/README.md b/README.md\n"
        "--- a/README.md\n"
        "+++ b/README.md\n"
        "@@ -1 +1 @@\n"
        "+Non-python file ignored\n"
        "diff --git a/src/pkg/core.py b/src/pkg/core.py\n"
        "--- a/src/pkg/core.py\n"
        "+++ b/src/pkg/core.py\n"
        "@@ -4,0 +6,7 @@\n"
        "+def added_feature(flag: bool, val: int) -> int:\n"
        '+    \"\"\"Feature docstring True == False should not mutate.\"\"\"\n'
        "+    if not flag:\n"
        "+        raise ValueError('bad')\n"
        "+    if val >= 2 and flag is True:\n"
        "+        return 10\n"
        "+    return 0\n"
    )
    changed = parse_patch_added_lines(patch_text)
    assert list(changed.keys()) == ["src/pkg/core.py"]
    assert changed["src/pkg/core.py"] == {6, 7, 8, 9, 10, 11, 12}

    mutants = generate_mutants_from_patch(tmp_path, patch_text)
    assert len(mutants) > 0
    assert all(m.line_number >= 8 for m in mutants), "Must never mutate untouched lines 1-4 or docstring/annotations"


# =============================================================================
# 2. Every Mutation Operator & Determinism
# =============================================================================
def test_all_mutation_operators_and_deterministic_stable_ids():
    """Verifies every supported AST mutation operator and identical repeat generation."""
    code = (
        "def check(a, b, items):\n"
        "    if a == b and not (a is None):\n"
        "        pass\n"
        "    if a in items or False:\n"
        "        self.fail('err')\n"
        "    if a < 1:\n"
        "        raise ValueError('bad')\n"
        "    return 5\n"
    )
    changed = set(range(1, 9))
    m1 = generate_mutants_for_file("src/mod.py", code, changed)
    m2 = generate_mutants_for_file("src/mod.py", code, changed)

    assert [m.mutant_id for m in m1] == [m.mutant_id for m in m2]
    assert [m.unified_diff for m in m1] == [m.unified_diff for m in m2]

    operators_seen = {m.operator for m in m1}
    expected_ops = {
        "compare_op_invert",
        "bool_op_invert",
        "unary_not_remove",
        "bool_const_flip",
        "number_const_perturb",
        "return_none",
        "statement_drop_raise",
        "statement_drop_fail",
    }
    assert expected_ops.issubset(operators_seen)


# =============================================================================
# 3. Real Worktree Execution: Killed, Survived, Isolation & Cleanup
# =============================================================================
def test_g3_engine_end_to_end_killed_survived_and_isolation(tmp_path: Path):
    """Runs real pytest inside isolated per-mutant copies; intake & task stay untouched."""
    intake_dir = tmp_path / "intake"
    base_sha = _init_mini_repo(intake_dir)

    # Create a real patch adding compute_discount
    patched_code = (
        '"""Unmodified module docstring."""\n'
        "def existing_fn(x: int) -> int:\n"
        "    if x > 0:\n"
        "        return x + 1\n"
        "    return 0\n\n"
        "def compute_discount(amount: int, vip: bool = False) -> int:\n"
        "    if amount < 0:\n"
        "        raise ValueError('negative')\n"
        "    if vip and amount >= 100:\n"
        "        return 20\n"
        "    unused_threshold = 999\n"
        "    return 0\n"
    )
    core_p = intake_dir / "src" / "pkg" / "core.py"
    orig_core_bytes = core_p.read_bytes()
    core_p.write_text(patched_code, encoding="utf-8")
    patch_text = run_git(["diff"], cwd=intake_dir).stdout
    core_p.write_bytes(orig_core_bytes)  # restore clean baseline intake

    task_dir = tmp_path / "tasks" / "click_mini"
    (task_dir / "solution").mkdir(parents=True)
    (task_dir / "tests").mkdir(parents=True)
    (task_dir / "solution" / "implementation.patch").write_text(patch_text, encoding="utf-8")
    (task_dir / "tests" / "test_mini.py").write_text(
        "import pytest\n"
        "from pkg.core import compute_discount\n\n"
        "def test_negative():\n"
        "    with pytest.raises(ValueError):\n"
        "        compute_discount(-1)\n\n"
        "def test_vip():\n"
        "    assert compute_discount(100, vip=True) == 20\n"
        "    assert compute_discount(100, vip=False) == 0\n"
        "    assert compute_discount(99, vip=True) == 0\n",
        encoding="utf-8",
    )

    manifest = _make_manifest(task_dir, base_sha)
    ctx = TaskValidationContext(
        task_dir=task_dir,
        task_manifest=manifest,
        intake_dir=intake_dir,
        workspace_root=tmp_path / "workspace",
        python_bin=sys.executable,
        options={"enable_mutation_testing": True},
    )
    engine = DiffScopedMutationEngine(regression_targets=["tests/test_basic.py"])
    outcomes = engine.evaluate(ctx)

    # Intake checkout must remain completely clean & unmutated
    assert core_p.read_bytes() == orig_core_bytes
    assert not run_git(["status", "--porcelain"], cwd=intake_dir).stdout.strip()

    assert outcomes["framework_status"] == "EXECUTED"
    assert outcomes["mutants_killed"] >= 5
    # `unused_threshold = 999 -> 1000` survives without affecting assertions
    assert outcomes["mutants_survived"] >= 1
    assert outcomes["mutants_invalid"] == 0
    assert outcomes["mutants_infrastructure_error"] == 0
    assert Path(outcomes["mutation_report_path"]).is_file()


# =============================================================================
# 4. Mutant Classification Edge Cases (Invalid, Timeout, Infra, Regression-Only)
# =============================================================================
def test_mutant_classification_invalid_timeout_infra_and_regression(tmp_path: Path):
    """Verifies INVALID_MUTANT, TIMED_OUT, INFRASTRUCTURE_ERROR, and regression-only SURVIVED."""
    base_dir = tmp_path / "patched_base"
    (base_dir / "src" / "pkg").mkdir(parents=True)
    (base_dir / "tests").mkdir(parents=True)
    (base_dir / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (base_dir / "src" / "pkg" / "mod.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    (base_dir / "tests" / "test_feature.py").write_text(
        "from pkg.mod import ok\n\ndef test_ok():\n    assert ok() == 1\n",
        encoding="utf-8",
    )
    (base_dir / "tests" / "test_basic.py").write_text(
        "def test_base():\n    assert True\n",
        encoding="utf-8",
    )

    from task_factory.validation.gates.base import build_gate_subprocess_environment

    engine = DiffScopedMutationEngine(regression_targets=["tests/test_basic.py"])
    env = build_gate_subprocess_environment()

    # A. INVALID_MUTANT (broken syntax)
    bad_syntax = MutantCandidate(
        mutant_id="mut_bad",
        file_path="src/pkg/mod.py",
        line_number=2,
        col_offset=4,
        end_line_number=2,
        end_col_offset=12,
        operator="broken",
        original_code="return 1",
        mutated_code="return (",
        mutated_file_source="def ok():\n    return (\n",
        unified_diff="",
    )
    res_inv = engine.evaluate_mutant_in_copy(
        base_dir, tmp_path / "w_inv", bad_syntax, ["tests/test_feature.py"], sys.executable, 15.0, env
    )
    assert res_inv.status == MutantStatus.INVALID_MUTANT
    assert not (tmp_path / "w_inv").exists()  # Cleaned up

    # B. INFRASTRUCTURE_ERROR (ModuleNotFoundError, must NOT count as KILLED)
    broken_import = MutantCandidate(
        mutant_id="mut_infra",
        file_path="src/pkg/mod.py",
        line_number=1,
        col_offset=0,
        end_line_number=2,
        end_col_offset=12,
        operator="import_err",
        original_code="",
        mutated_code="",
        mutated_file_source="import nonexistent_pkg_xyz_123\ndef ok():\n    return 1\n",
        unified_diff="",
    )
    res_infra = engine.evaluate_mutant_in_copy(
        base_dir, tmp_path / "w_infra", broken_import, ["tests/test_feature.py"], sys.executable, 15.0, env
    )
    assert res_infra.status == MutantStatus.INFRASTRUCTURE_ERROR

    # C. TIMED_OUT
    slow_mutant = MutantCandidate(
        mutant_id="mut_slow",
        file_path="src/pkg/mod.py",
        line_number=2,
        col_offset=0,
        end_line_number=2,
        end_col_offset=12,
        operator="slow",
        original_code="",
        mutated_code="",
        mutated_file_source="import time\ndef ok():\n    time.sleep(5)\n    return 1\n",
        unified_diff="",
    )
    res_to = engine.evaluate_mutant_in_copy(
        base_dir, tmp_path / "w_to", slow_mutant, ["tests/test_feature.py"], sys.executable, 0.5, env
    )
    assert res_to.status == MutantStatus.TIMED_OUT

    # D. Unrelated regression failure while feature tests PASS must remain SURVIVED (never KILLED!)
    (base_dir / "src" / "pkg" / "mod.py").write_text("def ok():\n    return 1\n\ndef base_helper():\n    return 1\n", encoding="utf-8")
    (base_dir / "tests" / "test_basic.py").write_text(
        "from pkg.mod import base_helper\n\ndef test_base():\n    assert base_helper() == 1\n",
        encoding="utf-8",
    )
    reg_only_mutant = MutantCandidate(
        mutant_id="mut_reg",
        file_path="src/pkg/mod.py",
        line_number=5,
        col_offset=4,
        end_line_number=5,
        end_col_offset=12,
        operator="return_none",
        original_code="return 1",
        mutated_code="return None",
        mutated_file_source="def ok():\n    return 1\n\ndef base_helper():\n    return None\n",
        unified_diff="",
    )
    res_reg = engine.evaluate_mutant_in_copy(
        base_dir, tmp_path / "w_reg", reg_only_mutant, ["tests/test_feature.py"], sys.executable, 15.0, env
    )
    assert res_reg.status == MutantStatus.SURVIVED
    assert res_reg.feature_test_exit_code == 0
    assert res_reg.regression_test_exit_code != 0
    assert res_reg.regression_safe is False


# =============================================================================
# 5. Empty/Unsupported Patches, Denominator, Threshold, & Fail-Closed
# =============================================================================
def test_mutation_score_denominator_excludes_invalid_and_infra_and_gate_thresholds(tmp_path: Path):
    """INVALID_MUTANT and INFRASTRUCTURE_ERROR never count as killed or inflate denominator."""
    sample_results = [
        MutantEvaluationResult("m1", "a.py", 1, "op", "", MutantStatus.KILLED, 1, FailureClassification.ASSERTION_FAILURE, 0, FailureClassification.NONE, True, 0.1, "killed"),
        MutantEvaluationResult("m2", "a.py", 2, "op", "", MutantStatus.KILLED, 1, FailureClassification.ASSERTION_FAILURE, 0, FailureClassification.NONE, True, 0.1, "killed"),
        MutantEvaluationResult("m3", "a.py", 3, "op", "", MutantStatus.KILLED, 1, FailureClassification.ASSERTION_FAILURE, 0, FailureClassification.NONE, True, 0.1, "killed"),
        MutantEvaluationResult("m4", "a.py", 4, "op", "", MutantStatus.KILLED, 1, FailureClassification.ASSERTION_FAILURE, 0, FailureClassification.NONE, True, 0.1, "killed"),
        MutantEvaluationResult("m5", "a.py", 5, "op", "", MutantStatus.SURVIVED, 0, FailureClassification.NONE, 0, FailureClassification.NONE, True, 0.1, "survived"),
        MutantEvaluationResult("m6", "a.py", 6, "op", "", MutantStatus.INVALID_MUTANT, None, FailureClassification.SYNTAX_ERROR, None, FailureClassification.NONE, False, 0.0, "invalid"),
        MutantEvaluationResult("m7", "a.py", 7, "op", "", MutantStatus.INFRASTRUCTURE_ERROR, 2, FailureClassification.IMPORT_ERROR, None, FailureClassification.NONE, False, 0.1, "infra"),
        MutantEvaluationResult("m8", "a.py", 8, "op", "", MutantStatus.TIMED_OUT, None, FailureClassification.TIMEOUT, None, FailureClassification.NONE, False, 1.0, "timeout"),
    ]
    metrics = compute_mutation_score_metrics(sample_results)
    assert metrics["mutants_total"] == 8
    assert metrics["mutants_killed"] == 4
    assert metrics["mutants_survived"] == 1
    assert metrics["mutants_timed_out"] == 1
    assert metrics["mutants_invalid"] == 1
    assert metrics["mutants_infrastructure_error"] == 1
    # Denominator = 4 killed + 1 survived + 1 timed_out = 6 (excludes invalid & infra)
    assert metrics["mutants_valid_evaluated"] == 6
    assert metrics["score_denominator"] == 6
    assert metrics["mutation_score"] == round(4 / 6, 4)

    # Gate fails when score (0.6667) < 0.8 threshold
    gate = MutationTestingGate()
    manifest = _make_manifest(tmp_path / "t", BaselineIntegrityGate.PINNED_CLICK_BASELINE)

    class StubEngine:
        def __init__(self, payload):
            self.payload = payload

        def evaluate(self, context):
            return self.payload

    fail_ctx = TaskValidationContext(
        task_dir=tmp_path / "t",
        task_manifest=manifest,
        intake_dir=tmp_path,
        workspace_root=tmp_path,
        python_bin=sys.executable,
        options={"enable_mutation_testing": True, "mutation_engine": StubEngine({**metrics, "pass_threshold": 0.8})},
    )
    res_fail = gate.run_gate(fail_ctx)
    assert res_fail.state == GateState.FAIL
    assert res_fail.metrics["score_denominator"] == 6

    # If ALL evaluations are infrastructure errors (0 valid evaluated), gate MUST return BLOCKED
    infra_ctx = TaskValidationContext(
        task_dir=tmp_path / "t",
        task_manifest=manifest,
        intake_dir=tmp_path,
        workspace_root=tmp_path,
        python_bin=sys.executable,
        options={
            "enable_mutation_testing": True,
            "mutation_engine": StubEngine({
                "mutants_total": 2,
                "mutants_valid_evaluated": 0,
                "mutants_killed": 0,
                "mutants_survived": 0,
                "mutants_timed_out": 0,
                "mutants_invalid": 0,
                "mutants_infrastructure_error": 2,
                "mutation_score": 0.0,
            }),
        },
    )
    res_blocked = gate.run_gate(infra_ctx)
    assert res_blocked.state == GateState.BLOCKED

    # Empty patch -> fail truthfully (never fake pass)
    empty_task = tmp_path / "empty_task"
    (empty_task / "solution").mkdir(parents=True)
    (empty_task / "tests").mkdir(parents=True)
    (empty_task / "solution" / "implementation.patch").write_text("", encoding="utf-8")
    empty_ctx = TaskValidationContext(
        task_dir=empty_task,
        task_manifest=_make_manifest(empty_task, BaselineIntegrityGate.PINNED_CLICK_BASELINE),
        intake_dir=tmp_path,
        workspace_root=tmp_path,
        python_bin=sys.executable,
        options={"enable_mutation_testing": True, "mutation_engine": DiffScopedMutationEngine()},
    )
    res_empty = gate.run_gate(empty_ctx)
    assert res_empty.state == GateState.FAIL


# =============================================================================
# 6. Scope A Baseline Gate Checks (click_duration_type & G4 untouched)
# =============================================================================
def test_scope_a_duration_type_novelty_distinctness_and_g4_untouched(tmp_path: Path):
    """click_duration_type has explicit G5/G6 checks, and G4 remains NOT_RUN."""
    engine = QualityValidationEngine(workspace_root=Path("."))
    manifests = {m.task_id: m for m in engine.discover_benchmark_tasks()}
    dur_manifest = manifests["click_duration_type"]

    ctx = TaskValidationContext(
        task_dir=Path(dur_manifest.task_dir),
        task_manifest=dur_manifest,
        intake_dir=Path("workspace/intake/click"),
        workspace_root=Path("."),
        python_bin=sys.executable,
        all_task_manifests=list(manifests.values()),
    )
    if (ctx.intake_dir / "src" / "click" / "types.py").is_file():
        g5_res = FeatureNoveltyGate().run_gate(ctx)
        assert g5_res.state == GateState.PASS
        assert "Duration" in g5_res.details["rationale"]
        assert "Generic novelty check" not in g5_res.details["rationale"]

    g6_res = TaskDistinctnessGate().run_gate(ctx)
    assert g6_res.state == GateState.PASS
    assert "Duration" in g6_res.details["target_symbols"]


# =============================================================================
# 7. Surgical G3 Hardening Tests (State, Denominator Fallback, Classification)
# =============================================================================
def test_mutation_engine_does_not_mutate_regression_targets_across_evaluations(tmp_path: Path):
    """Per-call mutation_regression_targets override must not leak into subsequent runs."""
    repo_dir = tmp_path / "repo"
    base_sha = _init_mini_repo(repo_dir)
    (repo_dir / "tests" / "test_custom.py").write_text(
        "from pkg.core import existing_fn\n\n"
        "def test_custom_baseline():\n"
        "    assert existing_fn(2) == 3\n",
        encoding="utf-8",
    )
    run_git(["add", "tests/test_custom.py"], cwd=repo_dir)
    run_git(["commit", "-m", "add custom regression test"], cwd=repo_dir)
    base_sha = run_git(["rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()

    task_dir = tmp_path / "task_pkg"
    (task_dir / "solution").mkdir(parents=True)
    (task_dir / "tests").mkdir(parents=True)
    (task_dir / "tests" / "test_added.py").write_text(
        "from pkg.core import added_flag\n\n"
        "def test_added_flag():\n"
        "    assert added_flag(10) is True\n"
        "    assert added_flag(0) is False\n",
        encoding="utf-8",
    )
    patch_diff = (
        "diff --git a/src/pkg/core.py b/src/pkg/core.py\n"
        "--- a/src/pkg/core.py\n"
        "+++ b/src/pkg/core.py\n"
        "@@ -4,3 +4,8 @@\n"
        "     if x > 0:\n"
        "         return x + 1\n"
        "     return 0\n"
        "+\n"
        "+def added_flag(v: int) -> bool:\n"
        "+    if v > 5:\n"
        "+        return True\n"
        "+    return False\n"
    )
    (task_dir / "solution" / "implementation.patch").write_text(patch_diff, encoding="utf-8")

    manifest = _make_manifest(task_dir, base_sha, task_id="click_mini_targets")
    engine = DiffScopedMutationEngine(regression_targets=["tests/test_basic.py"])
    custom_reports = tmp_path / "custom_reports"

    ctx_override = TaskValidationContext(
        task_dir=task_dir,
        task_manifest=manifest,
        intake_dir=repo_dir,
        workspace_root=tmp_path,
        python_bin=sys.executable,
        options={
            "enable_mutation_testing": True,
            "mutation_regression_targets": ["tests/test_custom.py"],
            "mutation_reports_dir": str(custom_reports),
            "max_mutants": 3,
        },
    )
    payload_override = engine.evaluate(ctx_override)
    assert payload_override["framework_status"] == "EXECUTED"
    assert payload_override["regression_targets"] == ["tests/test_custom.py"]
    assert engine.regression_targets == ["tests/test_basic.py"]
    assert (custom_reports / manifest.task_id / "mutation_report.json").is_file()

    ctx_default = TaskValidationContext(
        task_dir=task_dir,
        task_manifest=manifest,
        intake_dir=repo_dir,
        workspace_root=tmp_path,
        python_bin=sys.executable,
        options={
            "enable_mutation_testing": True,
            "mutation_reports_dir": str(tmp_path / "default_reports"),
            "max_mutants": 3,
        },
    )
    payload_default = engine.evaluate(ctx_default)
    assert payload_default["framework_status"] == "EXECUTED"
    assert payload_default["regression_targets"] == ["tests/test_basic.py"]
    assert engine.regression_targets == ["tests/test_basic.py"]


def test_g3_gate_fallback_denominator_excludes_invalid_and_infra(tmp_path: Path):
    """When mutants_valid_evaluated is omitted, fallback denominator excludes invalid and infra cleanly."""
    gate = MutationTestingGate()
    manifest = _make_manifest(tmp_path / "t", BaselineIntegrityGate.PINNED_CLICK_BASELINE)

    class StubEngine:
        def __init__(self, payload):
            self.payload = payload

        def evaluate(self, context):
            return self.payload

    def _run(payload):
        ctx = TaskValidationContext(
            task_dir=tmp_path / "t",
            task_manifest=manifest,
            intake_dir=tmp_path,
            workspace_root=tmp_path,
            python_bin=sys.executable,
            options={"enable_mutation_testing": True, "mutation_engine": StubEngine(payload)},
        )
        return gate.run_gate(ctx)

    # All valid evaluated mutants killed, even with survived=0 and timed_out=0 alongside invalid & infra errors
    res_all_killed = _run({
        "mutants_total": 10,
        "mutants_killed": 8,
        "mutants_survived": 0,
        "mutants_timed_out": 0,
        "mutants_invalid": 1,
        "mutants_infrastructure_error": 1,
    })
    assert res_all_killed.state == GateState.PASS
    assert res_all_killed.metrics["score_denominator"] == 8
    assert res_all_killed.metrics["mutation_score"] == 1.0

    # Partial payload omitting outcome keys MUST fail closed as BLOCKED (never assume 0 survivors)
    res_omitted_buckets = _run({
        "mutants_total": 6,
        "mutants_killed": 4,
        "mutants_invalid": 1,
        "mutants_infrastructure_error": 1,
    })
    assert res_omitted_buckets.state == GateState.BLOCKED
    assert res_omitted_buckets.failure_classification == FailureClassification.INTEGRITY_FAILURE

    # Zero valid evaluated denominator with all outcome keys present -> BLOCKED (due to infra_err > 0)
    res_zero_denom = _run({
        "mutants_total": 3,
        "mutants_killed": 0,
        "mutants_survived": 0,
        "mutants_timed_out": 0,
        "mutants_invalid": 1,
        "mutants_infrastructure_error": 2,
    })
    assert res_zero_denom.state == GateState.BLOCKED
    assert res_zero_denom.metrics["score_denominator"] == 0

    # Explicit mutants_valid_evaluated matching derived denominator remains PASS
    res_explicit = _run({
        "mutants_total": 10,
        "mutants_valid_evaluated": 5,
        "mutants_killed": 4,
        "mutants_survived": 1,
        "mutants_timed_out": 0,
        "mutants_invalid": 2,
        "mutants_infrastructure_error": 3,
    })
    assert res_explicit.state == GateState.PASS
    assert res_explicit.metrics["score_denominator"] == 5
    assert res_explicit.metrics["mutation_score"] == 0.8


def _make_candidate(mutant_id: str) -> MutantCandidate:
    return MutantCandidate(
        mutant_id=mutant_id,
        file_path="src/pkg/mod.py",
        line_number=1,
        col_offset=4,
        end_line_number=1,
        end_col_offset=5,
        operator="const",
        original_code="1",
        mutated_code="2",
        mutated_file_source="x = 2\n",
        unified_diff="",
    )


def test_feature_kill_preserved_when_regression_times_out_case_a(tmp_path: Path):
    """Case A: A valid feature ASSERTION_FAILURE kill is NOT overwritten by regression TIMEOUT."""
    base_dir = tmp_path / "base"
    (base_dir / "src" / "pkg").mkdir(parents=True)
    (base_dir / "tests").mkdir(parents=True)
    (base_dir / "src" / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
    (base_dir / "tests" / "test_basic.py").write_text("def test_ok(): pass\n", encoding="utf-8")

    cand = _make_candidate("mut_001")
    engine = DiffScopedMutationEngine(regression_targets=["tests/test_basic.py"])

    responses = iter([
        (1, FailureClassification.ASSERTION_FAILURE, "FAILED tests/test_feat.py::test_x"),
        (None, FailureClassification.TIMEOUT, "Pytest exceeded 10s timeout."),
    ])

    with patch.object(engine, "_run_pytest", side_effect=lambda **kwargs: next(responses)):
        res = engine.evaluate_mutant_in_copy(
            patched_base_dir=base_dir,
            mutant_work_dir=tmp_path / "copy_a",
            candidate=cand,
            feature_test_targets=["tests/test_feat.py"],
            python_bin=sys.executable,
            timeout_seconds=10.0,
            env={},
        )

    assert res.status == MutantStatus.KILLED
    assert res.feature_test_exit_code == 1
    assert res.feature_failure_classification == FailureClassification.ASSERTION_FAILURE
    assert res.regression_test_exit_code is None
    assert res.regression_failure_classification == FailureClassification.TIMEOUT
    assert res.regression_safe is False
    assert "timed out" in res.reason.lower()


def test_feature_pass_with_regression_runtime_crash_stays_survived_case_b(tmp_path: Path):
    """Case B: Passing feature tests + regression runtime crash stays SURVIVED, while external infra stays INFRASTRUCTURE_ERROR."""
    base_dir = tmp_path / "base"
    (base_dir / "src" / "pkg").mkdir(parents=True)
    (base_dir / "tests").mkdir(parents=True)
    (base_dir / "src" / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
    (base_dir / "tests" / "test_basic.py").write_text("def test_ok(): pass\n", encoding="utf-8")

    cand = _make_candidate("mut_002")
    engine = DiffScopedMutationEngine(regression_targets=["tests/test_basic.py"])

    # Runtime exception inside regression (exit code 1/2 with TypeError/RuntimeError) -> SURVIVED, regression_safe=False
    for rc, detail in (
        (1, "RuntimeError: mutant broke baseline assumption"),
        (2, "Traceback (most recent call last):\nTypeError: unsupported operand"),
    ):
        responses = iter([
            (0, FailureClassification.NONE, ""),
            (rc, FailureClassification.INFRASTRUCTURE_ERROR, detail),
        ])
        with patch.object(engine, "_run_pytest", side_effect=lambda **kwargs: next(responses)):
            res = engine.evaluate_mutant_in_copy(
                patched_base_dir=base_dir,
                mutant_work_dir=tmp_path / f"copy_surv_{rc}",
                candidate=cand,
                feature_test_targets=["tests/test_feat.py"],
                python_bin=sys.executable,
                timeout_seconds=10.0,
                env={},
            )
        assert res.status == MutantStatus.SURVIVED
        assert res.regression_safe is False
        assert "not counted as killed" in res.reason.lower()

    # Genuine external infra / collection / import / executable crash -> INFRASTRUCTURE_ERROR
    for rc, fc, detail in (
        (2, FailureClassification.IMPORT_ERROR, "ModuleNotFoundError: No module named 'missing_dep'"),
        (2, FailureClassification.COLLECTION_ERROR, "ERROR collecting tests/test_basic.py"),
        (127, FailureClassification.INFRASTRUCTURE_ERROR, "pytest: command not found"),
        (3, FailureClassification.INFRASTRUCTURE_ERROR, "INTERNALERROR> pytest crashed"),
        (None, FailureClassification.INFRASTRUCTURE_ERROR, "OSError: cannot spawn"),
    ):
        responses = iter([
            (0, FailureClassification.NONE, ""),
            (rc, fc, detail),
        ])
        with patch.object(engine, "_run_pytest", side_effect=lambda **kwargs: next(responses)):
            res_infra = engine.evaluate_mutant_in_copy(
                patched_base_dir=base_dir,
                mutant_work_dir=tmp_path / f"copy_infra_{fc.value}",
                candidate=cand,
                feature_test_targets=["tests/test_feat.py"],
                python_bin=sys.executable,
                timeout_seconds=10.0,
                env={},
            )
        assert res_infra.status == MutantStatus.INFRASTRUCTURE_ERROR
        assert res_infra.regression_safe is False


def test_import_time_exit_code_4_startup_crash_conservatively_excluded(tmp_path: Path):
    """Module-import/conftest exit-code-4 crash stays conservatively INFRASTRUCTURE_ERROR (never KILLED)."""
    base_dir = tmp_path / "base"
    (base_dir / "src" / "pkg").mkdir(parents=True)
    (base_dir / "tests").mkdir(parents=True)
    (base_dir / "src" / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")

    cand = _make_candidate("mut_003")
    engine = DiffScopedMutationEngine()

    with patch.object(
        engine,
        "_run_pytest",
        return_value=(
            4,
            FailureClassification.INFRASTRUCTURE_ERROR,
            "TypeError: min/max must be an instance of timedelta",
        ),
    ):
        res = engine.evaluate_mutant_in_copy(
            patched_base_dir=base_dir,
            mutant_work_dir=tmp_path / "copy_ec4",
            candidate=cand,
            feature_test_targets=["tests/test_feat.py"],
            python_bin=sys.executable,
            timeout_seconds=10.0,
            env={},
        )

    assert res.status == MutantStatus.INFRASTRUCTURE_ERROR
    assert res.feature_test_exit_code == 4
    assert "exit code 4" in res.reason
    assert res.regression_safe is False


# =============================================================================
# 8. Remediation Verification Tests (Fixes 1–4)
# =============================================================================
def test_subprocess_stderr_warning_preserves_stdout_runtime_crash_real_subprocess(tmp_path: Path):
    """Fix 1: Real subprocess stderr warnings must NOT hide stdout tracebacks or flip Case B to INFRASTRUCTURE_ERROR."""
    from task_factory.validation.gates.base import build_gate_subprocess_environment

    base_dir = tmp_path / "base"
    (base_dir / "src" / "pkg").mkdir(parents=True)
    (base_dir / "tests").mkdir(parents=True)
    (base_dir / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (base_dir / "src" / "pkg" / "mod.py").write_text("def feat():\n    return 1\n", encoding="utf-8")
    (base_dir / "tests" / "test_feat.py").write_text(
        "from pkg.mod import feat\n\ndef test_feat():\n    assert feat() == 1\n",
        encoding="utf-8",
    )
    # Regression file emits non-empty stderr warning + stdout RuntimeError traceback, exiting 2
    (base_dir / "tests" / "test_reg_crash.py").write_text(
        "import os, sys\n\n"
        "def test_reg_crash(capfd):\n"
        "    with capfd.disabled():\n"
        "        print('Deprecation/environment warning noise on stderr', file=sys.stderr, flush=True)\n"
        "        print('Traceback (most recent call last):', file=sys.stdout, flush=True)\n"
        "        print('RuntimeError: mutant broke baseline assumption', file=sys.stdout, flush=True)\n"
        "    os._exit(2)\n",
        encoding="utf-8",
    )

    cand = MutantCandidate(
        mutant_id="mut_subproc",
        file_path="src/pkg/mod.py",
        line_number=1,
        col_offset=0,
        end_line_number=2,
        end_col_offset=12,
        operator="noop",
        original_code="return 1",
        mutated_code="return 1",
        mutated_file_source="def feat():\n    return 1\n",
        unified_diff="",
    )
    engine = DiffScopedMutationEngine(regression_targets=["tests/test_reg_crash.py"])
    env = build_gate_subprocess_environment()

    # Run genuine pytest subprocesses inside evaluate_mutant_in_copy (no mocking)
    res = engine.evaluate_mutant_in_copy(
        patched_base_dir=base_dir,
        mutant_work_dir=tmp_path / "copy_real_subproc",
        candidate=cand,
        feature_test_targets=["tests/test_feat.py"],
        python_bin=sys.executable,
        timeout_seconds=15.0,
        env=env,
    )
    assert res.status == MutantStatus.SURVIVED
    assert res.regression_safe is False
    assert "[stderr]" in res.reason
    assert "[stdout]" in res.reason
    assert "RuntimeError: mutant broke baseline assumption" in res.reason

    # Verify bounded truncation retains BOTH large stdout & stderr tails independently
    (base_dir / "tests" / "test_huge_streams.py").write_text(
        "import os, sys\n\n"
        "def test_huge(capfd):\n"
        "    with capfd.disabled():\n"
        "        sys.stderr.write('E' * 4000 + '\\nSTDERR_TAIL_MARKER\\n'); sys.stderr.flush()\n"
        "        sys.stdout.write('O' * 4000 + '\\nRuntimeError: STDOUT_TAIL_MARKER\\n'); sys.stdout.flush()\n"
        "    os._exit(2)\n",
        encoding="utf-8",
    )
    rc, _, detail = engine._run_pytest(
        python_bin=sys.executable,
        cwd=base_dir,
        targets=["tests/test_huge_streams.py"],
        env=env,
        timeout_seconds=15.0,
        is_regression=True,
    )
    assert rc == 2
    assert "STDERR_TAIL_MARKER" in detail
    assert "STDOUT_TAIL_MARKER" in detail
    assert "...[truncated]" in detail
    assert len(detail) < 3600


def test_g3_gate_strict_score_and_denominator_invariants(tmp_path: Path):
    """Fix 2: Enforce denominator derivation, total cross-check, score validation, and threshold boundaries."""
    gate = MutationTestingGate()
    manifest = _make_manifest(tmp_path / "t", BaselineIntegrityGate.PINNED_CLICK_BASELINE)

    class StubEngine:
        def __init__(self, payload):
            self.payload = payload

        def evaluate(self, context):
            return self.payload

    def _run(payload):
        ctx = TaskValidationContext(
            task_dir=tmp_path / "t",
            task_manifest=manifest,
            intake_dir=tmp_path,
            workspace_root=tmp_path,
            python_bin=sys.executable,
            options={"enable_mutation_testing": True, "mutation_engine": StubEngine(payload)},
        )
        return gate.run_gate(ctx)

    base = {
        "mutants_total": 10,
        "mutants_killed": 4,
        "mutants_survived": 5,
        "mutants_timed_out": 1,
        "mutants_invalid": 0,
        "mutants_infrastructure_error": 0,
    }

    # 1. Forged mutation_score > derived score -> BLOCKED
    res_forged = _run({**base, "mutation_score": 0.90})
    assert res_forged.state == GateState.BLOCKED
    assert res_forged.failure_classification == FailureClassification.INTEGRITY_FAILURE

    # 2. NaN and +/- inf and out-of-range scores -> BLOCKED
    for bad_score in (float("nan"), float("inf"), float("-inf"), 1.2, -0.1):
        res_bad = _run({**base, "mutation_score": bad_score})
        assert res_bad.state == GateState.BLOCKED
        assert res_bad.failure_classification == FailureClassification.INTEGRITY_FAILURE

    # 3. Partial dict containing mutants_timed_out while omitting mutants_survived -> BLOCKED
    res_partial = _run({
        "mutants_total": 10,
        "mutants_killed": 4,
        "mutants_timed_out": 1,
        "mutants_invalid": 0,
        "mutants_infrastructure_error": 0,
    })
    assert res_partial.state == GateState.BLOCKED
    assert "mutants_survived" in res_partial.failure_message

    # 4. Contradictory total counts and contradictory mutants_valid_evaluated -> BLOCKED
    res_bad_total = _run({**base, "mutants_total": 12})
    assert res_bad_total.state == GateState.BLOCKED
    res_bad_valid = _run({**base, "mutants_valid_evaluated": 8})
    assert res_bad_valid.state == GateState.BLOCKED

    # 5. Negative counts and boolean counts -> BLOCKED
    res_neg = _run({**base, "mutants_survived": -1, "mutants_total": 4})
    assert res_neg.state == GateState.BLOCKED
    res_bool = _run({**base, "mutants_killed": True})
    assert res_bool.state == GateState.BLOCKED

    # 6. Zero denominator: infra vs empty/invalid distinction
    res_zero_infra = _run({
        "mutants_total": 2,
        "mutants_killed": 0,
        "mutants_survived": 0,
        "mutants_timed_out": 0,
        "mutants_invalid": 0,
        "mutants_infrastructure_error": 2,
    })
    assert res_zero_infra.state == GateState.BLOCKED
    res_zero_empty = _run({
        "mutants_total": 1,
        "mutants_killed": 0,
        "mutants_survived": 0,
        "mutants_timed_out": 0,
        "mutants_invalid": 1,
        "mutants_infrastructure_error": 0,
    })
    assert res_zero_empty.state == GateState.FAIL

    # 7. Exact 0.8 threshold -> PASS
    res_exact_pass = _run({
        "mutants_total": 5,
        "mutants_killed": 4,
        "mutants_survived": 1,
        "mutants_timed_out": 0,
        "mutants_invalid": 0,
        "mutants_infrastructure_error": 0,
    })
    assert res_exact_pass.state == GateState.PASS

    # 8. Just below 0.8 threshold (including 79999/100000 = 0.79999) -> FAIL
    res_just_below = _run({
        "mutants_total": 100000,
        "mutants_killed": 79999,
        "mutants_survived": 20001,
        "mutants_timed_out": 0,
        "mutants_invalid": 0,
        "mutants_infrastructure_error": 0,
    })
    assert res_just_below.state == GateState.FAIL


def test_mutation_report_reproducibility_hashes_and_early_persistence(tmp_path: Path, monkeypatch):
    """Fix 3: Verify metadata, recomputable report/mutant hashes, determinism, secret/path redaction, and early returns."""
    monkeypatch.setenv("DUMMY_REMEDIATION_API_KEY", "secret_canary_value_998877")

    intake_dir = tmp_path / "intake"
    base_sha = _init_mini_repo(intake_dir)
    patched_code = (
        '"""Unmodified module docstring."""\n'
        "def existing_fn(x: int) -> int:\n"
        "    if x > 0:\n"
        "        return x + 1\n"
        "    return 0\n\n"
        "def f(a: int) -> int:\n"
        "    if a > 0:\n"
        "        return 1\n"
        "    return 0\n"
    )
    core_p = intake_dir / "src" / "pkg" / "core.py"
    orig_bytes = core_p.read_bytes()
    core_p.write_text(patched_code, encoding="utf-8")
    patch_text = run_git(["diff"], cwd=intake_dir).stdout
    core_p.write_bytes(orig_bytes)

    task_dir = tmp_path / "tasks" / "click_repro"
    (task_dir / "solution").mkdir(parents=True)
    (task_dir / "tests").mkdir(parents=True)
    (task_dir / "solution" / "implementation.patch").write_text(patch_text, encoding="utf-8")
    (task_dir / "tests" / "test_repro.py").write_text(
        "from pkg.core import f\n\ndef test_f():\n    assert f(1) == 1\n    assert f(0) == 0\n",
        encoding="utf-8",
    )

    manifest = _make_manifest(task_dir, base_sha, task_id="click_repro")
    reports_dir = tmp_path / "repro_reports"
    engine = DiffScopedMutationEngine(regression_targets=["tests/test_basic.py"])
    ctx = TaskValidationContext(
        task_dir=task_dir,
        task_manifest=manifest,
        intake_dir=intake_dir,
        workspace_root=tmp_path / "ws",
        python_bin=sys.executable,
        options={
            "enable_mutation_testing": True,
            "mutation_timeout_seconds": 12.0,
            "max_mutants": 3,
            "mutation_reports_dir": str(reports_dir),
        },
    )
    res = engine.evaluate(ctx)
    report_path = Path(res["mutation_report_path"])
    assert report_path.is_file()
    raw_json_text = report_path.read_text(encoding="utf-8")
    data = json.loads(raw_json_text)

    # Mandatory report-level fields
    for req_key in (
        "report_schema_version",
        "engine",
        "engine_version",
        "base_commit",
        "base_tree_hash",
        "patch_hash",
        "test_hash",
        "feature_test_targets",
        "regression_targets",
        "timeout_seconds",
        "max_mutants",
        "pass_threshold",
        "environment",
        "generated_at_utc",
        "baseline_regression_verified",
        "report_sha256",
    ):
        assert req_key in data, f"Missing report key: {req_key}"

    assert data["timeout_seconds"] == 12.0
    assert data["max_mutants"] == 3
    assert data["feature_test_targets"] == ["tests/test_repro.py"]
    assert data["base_tree_hash"] and len(data["base_tree_hash"]) == 40
    assert "python_version" in data["environment"]
    assert "pytest_version" in data["environment"]

    # Secret and private host path redaction
    assert "secret_canary_value_998877" not in raw_json_text
    assert str(tmp_path.resolve()) not in raw_json_text
    assert res["mutation_report_sha256"] == data["report_sha256"]

    # Recompute canonical report hash independently
    canonical_copy = {k: v for k, v in data.items() if k != "report_sha256"}
    expected_report_hash = hashlib.sha256(serialize_json_deterministic(canonical_copy).encode("utf-8")).hexdigest()
    assert data["report_sha256"] == expected_report_hash
    # Deterministic serialization
    assert serialize_json_deterministic(data) == raw_json_text

    # Mutant-level fields and independent mutant record hash recomputation
    assert len(data["mutants"]) > 0
    for mut in data["mutants"]:
        for mkey in (
            "mutant_id",
            "operator",
            "file_path",
            "source_location",
            "unified_diff",
            "feature_command",
            "regression_command",
            "feature_test_outcome",
            "regression_test_outcome",
            "duration_seconds",
            "timed_out",
            "regression_safe",
            "failure_origin",
            "reason",
            "record_sha256",
        ):
            assert mkey in mut, f"Missing mutant key: {mkey}"
        m_canon = {k: v for k, v in mut.items() if k != "record_sha256"}
        m_hash = hashlib.sha256(serialize_json_deterministic(m_canon).encode("utf-8")).hexdigest()
        assert mut["record_sha256"] == m_hash

    # Early-return persistence: EMPTY_PATCH and NO_MUTABLE_AST_NODES
    empty_dir = tmp_path / "tasks" / "empty_early"
    (empty_dir / "solution").mkdir(parents=True)
    (empty_dir / "tests").mkdir(parents=True)
    (empty_dir / "solution" / "implementation.patch").write_text("", encoding="utf-8")
    empty_ctx = TaskValidationContext(
        task_dir=empty_dir,
        task_manifest=_make_manifest(empty_dir, base_sha, task_id="empty_early"),
        intake_dir=intake_dir,
        workspace_root=tmp_path / "ws",
        python_bin=sys.executable,
        options={"enable_mutation_testing": True, "mutation_reports_dir": str(reports_dir)},
    )
    empty_out = engine.evaluate(empty_ctx)
    assert empty_out["framework_status"] == "EMPTY_PATCH"
    assert Path(empty_out["mutation_report_path"]).is_file()
    empty_disk = json.loads(Path(empty_out["mutation_report_path"]).read_text(encoding="utf-8"))
    assert empty_disk["report_sha256"] == empty_out["mutation_report_sha256"]

    core_p.write_text(
        core_p.read_text(encoding="utf-8") + "\n# comment-only patch with no mutable AST statements\n",
        encoding="utf-8",
    )
    comment_patch = run_git(["diff"], cwd=intake_dir).stdout
    core_p.write_bytes(orig_bytes)
    nomut_dir = tmp_path / "tasks" / "nomut_early"
    (nomut_dir / "solution").mkdir(parents=True)
    (nomut_dir / "tests").mkdir(parents=True)
    (nomut_dir / "solution" / "implementation.patch").write_text(comment_patch, encoding="utf-8")
    (nomut_dir / "tests" / "test_repro.py").write_text("def test_noop(): pass\n", encoding="utf-8")
    nomut_ctx = TaskValidationContext(
        task_dir=nomut_dir,
        task_manifest=_make_manifest(nomut_dir, base_sha, task_id="nomut_early"),
        intake_dir=intake_dir,
        workspace_root=tmp_path / "ws",
        python_bin=sys.executable,
        options={"enable_mutation_testing": True, "mutation_reports_dir": str(reports_dir)},
    )
    nomut_out = engine.evaluate(nomut_ctx)
    assert nomut_out["framework_status"] == "NO_MUTABLE_AST_NODES"
    assert Path(nomut_out["mutation_report_path"]).is_file()


def test_target_import_crash_singleton_real_subprocess_vs_genuine_infra(tmp_path: Path):
    """Fix 4: Real subprocess module-level singleton crash becomes TARGET_IMPORT_CRASH without inflating score."""
    from task_factory.validation.gates.base import build_gate_subprocess_environment

    base_dir = tmp_path / "base_singleton"
    (base_dir / "src" / "pkg").mkdir(parents=True)
    (base_dir / "tests").mkdir(parents=True)
    (base_dir / "src" / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (base_dir / "src" / "pkg" / "singleton.py").write_text(
        "class Box:\n"
        "    def __init__(self, limit=None):\n"
        "        if limit is not None and not isinstance(limit, int):\n"
        "            raise TypeError('limit must be int')\n"
        "        self.limit = limit\n\n"
        "S = Box()\n",
        encoding="utf-8",
    )
    (base_dir / "tests" / "test_singleton.py").write_text(
        "from pkg.singleton import Box, S\n\n"
        "def test_singleton():\n"
        "    assert isinstance(S, Box)\n"
        "    assert Box(5).limit == 5\n",
        encoding="utf-8",
    )
    (base_dir / "tests" / "test_reg.py").write_text(
        "from pkg.singleton import Box\n\ndef test_ok():\n    assert Box().limit is None\n",
        encoding="utf-8",
    )

    engine = DiffScopedMutationEngine(regression_targets=["tests/test_reg.py"])
    env = build_gate_subprocess_environment()

    # 1. Target import crash caused by mutating Box.__init__ (`is not None` -> `is None`) with singleton `S = Box()`
    crash_cand = MutantCandidate(
        mutant_id="mut_singleton_crash",
        file_path="src/pkg/singleton.py",
        line_number=3,
        col_offset=8,
        end_line_number=3,
        end_col_offset=20,
        operator="compare_op_invert",
        original_code="limit is not None",
        mutated_code="limit is None",
        mutated_file_source=(
            "class Box:\n"
            "    def __init__(self, limit=None):\n"
            "        if limit is None and not isinstance(limit, int):\n"
            "            raise TypeError('limit must be int')\n"
            "        self.limit = limit\n\n"
            "S = Box()\n"
        ),
        unified_diff="",
    )
    res_crash = engine.evaluate_mutant_in_copy(
        patched_base_dir=base_dir,
        mutant_work_dir=tmp_path / "copy_crash",
        candidate=crash_cand,
        feature_test_targets=["tests/test_singleton.py"],
        python_bin=sys.executable,
        timeout_seconds=15.0,
        env=env,
    )
    assert res_crash.status == MutantStatus.TARGET_IMPORT_CRASH
    assert res_crash.failure_origin == "target_import"
    assert "src/pkg/singleton.py" in res_crash.reason.replace("\\", "/")

    # Genuine missing external dependency stays INFRASTRUCTURE_ERROR
    infra_cand = MutantCandidate(
        mutant_id="mut_missing_dep",
        file_path="src/pkg/singleton.py",
        line_number=1,
        col_offset=0,
        end_line_number=1,
        end_col_offset=10,
        operator="broken",
        original_code="",
        mutated_code="",
        mutated_file_source="import nonexistent_dep_abc_999\nclass Box:\n    pass\nS = Box()\n",
        unified_diff="",
    )
    res_infra = engine.evaluate_mutant_in_copy(
        patched_base_dir=base_dir,
        mutant_work_dir=tmp_path / "copy_infra_real",
        candidate=infra_cand,
        feature_test_targets=["tests/test_singleton.py"],
        python_bin=sys.executable,
        timeout_seconds=15.0,
        env=env,
    )
    assert res_infra.status == MutantStatus.INFRASTRUCTURE_ERROR
    assert res_infra.failure_origin == "infrastructure"

    # Genuine pytest startup CLI failure without target traceback stays INFRASTRUCTURE_ERROR
    with patch.object(
        engine,
        "_run_pytest",
        return_value=(4, FailureClassification.INFRASTRUCTURE_ERROR, "pytest: error: unrecognized arguments"),
    ):
        res_cli_err = engine.evaluate_mutant_in_copy(
            patched_base_dir=base_dir,
            mutant_work_dir=tmp_path / "copy_cli_err",
            candidate=crash_cand,
            feature_test_targets=["tests/test_singleton.py"],
            python_bin=sys.executable,
            timeout_seconds=15.0,
            env=env,
        )
    assert res_cli_err.status == MutantStatus.INFRASTRUCTURE_ERROR

    # Aggregate score does NOT count TARGET_IMPORT_CRASH as KILLED or inflate score
    killed_sample = MutantEvaluationResult(
        "m_kill", "src/pkg/singleton.py", 5, "op", "", MutantStatus.KILLED,
        1, FailureClassification.ASSERTION_FAILURE, 0, FailureClassification.NONE, True, 0.1, "killed",
    )
    agg = compute_mutation_score_metrics([killed_sample, res_crash, res_infra])
    assert agg["mutants_killed"] == 1
    assert agg["mutants_target_import_crash"] == 1
    assert agg["mutants_infrastructure_error"] == 1
    assert agg["mutants_valid_evaluated"] == 2
    assert agg["mutation_score"] == 0.5
