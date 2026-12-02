"""
Comprehensive offline unit & adversarial test suite for G4 Blind Solver Validation
covering AT-01 through AT-12, GeminiProvider P1-5 extensions, and Docker image/runner checks.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional
from unittest.mock import MagicMock, patch

import pytest

from task_factory.agent.providers import ChatMessage, GeminiProvider, ProviderError, ProviderResponse, ToolCall
from task_factory.git import run_git
from task_factory.validation.blind_patch import (
    CandidatePatchInvalidError,
    CandidatePatchPolicyValidator,
    CandidatePatchSecurityError,
    SafeArchiveExtractor,
    WorkspaceManifestAuditor,
    apply_and_audit_candidate_patch,
)
from task_factory.validation.blind_reporting import write_g4_private_evidence_atomic
from task_factory.validation.blind_rpc import (
    RPCSecurityViolation,
    WorkerRPCRouter,
    make_local_repo_rpc_executor,
)
from task_factory.validation.blind_sandbox import (
    BlindSandboxRunnerProtocol,
    ContainerTestExecutionResult,
    DockerG4SandboxRunner,
    DockerPreFlightStatus,
)
from task_factory.validation.blind_solver import (
    GeminiBlindSolver,
    HostBlindSolverOrchestrator,
    MockBlindSolver,
)
from task_factory.validation.blind_solver_models import BlindSolveRequest, SolveBudget
from task_factory.validation.blind_verifier import (
    PYTEST_NODE_DRIVER_SCRIPT,
    discover_expected_test_targets,
    evaluate_node_report,
)
from task_factory.validation.engine import QualityValidationEngine
from task_factory.validation.gates.base import (
    BaseQualityGate,
    TaskValidationContext,
    build_g4_allowlisted_env,
)
from task_factory.validation.gates.g4_blind_solver import BlindSolverValidationGate
from task_factory.validation.models import FailureClassification, GateResult, GateState, TaskPackageManifest


def _make_mini_click_repo_and_task(
    tmp_path: Path,
    *,
    ref_canary: str = "REF_PATCH_CANARY_8912",
    test_canary: str = "PRIVATE_TEST_CANARY_4410",
    failing_assertion_text: str = "SECRET_ASSERTION_DETAIL_999",
) -> tuple[Path, Path, str]:
    intake_dir = tmp_path / "intake" / "click"
    (intake_dir / "src" / "click").mkdir(parents=True)
    (intake_dir / "tests").mkdir(parents=True)

    (intake_dir / "pyproject.toml").write_text(
        "[project]\nname = 'click'\nversion = '0.0.1'\n", encoding="utf-8"
    )
    (intake_dir / "src" / "click" / "__init__.py").write_text(
        "from .core import existing\n", encoding="utf-8"
    )
    (intake_dir / "src" / "click" / "core.py").write_text(
        "def existing(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )
    (intake_dir / "tests" / "test_basic.py").write_text(
        "from click.core import existing\n\ndef test_existing():\n    assert existing(1) == 2\n",
        encoding="utf-8",
    )
    (intake_dir / ".gitignore").write_text("__pycache__/\n*.pyc\n.pytest_cache/\n", encoding="utf-8")

    run_git(["init", "-b", "main"], cwd=intake_dir)
    run_git(["config", "user.email", "g4@example.com"], cwd=intake_dir)
    run_git(["config", "user.name", "G4 Test"], cwd=intake_dir)
    run_git(["add", "."], cwd=intake_dir)
    run_git(["commit", "-m", "pinned baseline"], cwd=intake_dir)
    base_sha = run_git(["rev-parse", "HEAD"], cwd=intake_dir).stdout.strip()

    tasks_dir = tmp_path / "tasks"
    task_dir = tasks_dir / "click_g4_sample"
    (task_dir / "environment").mkdir(parents=True)
    (task_dir / "solution").mkdir(parents=True)
    (task_dir / "tests").mkdir(parents=True)
    (task_dir / "task.toml").write_text(
        'schema_version = "1.4"\n[task]\nname = "click/g4-sample"\nartifacts = ["src/click/core.py"]\n',
        encoding="utf-8",
    )
    (task_dir / "environment" / "Dockerfile").write_text(
        f"FROM python:3.12-slim\nRUN git checkout {base_sha}\n", encoding="utf-8"
    )
    (task_dir / "instruction.md").write_text(
        "Implement `double_plus_one(val: int) -> int` in `src/click/core.py` returning `(val * 2) + 1`.\n",
        encoding="utf-8",
    )
    (task_dir / "solution" / "implementation.patch").write_text(
        f"# {ref_canary}\n"
        "--- a/src/click/core.py\n"
        "+++ b/src/click/core.py\n"
        "@@ -1,2 +1,5 @@\n"
        " def existing(x: int) -> int:\n"
        "     return x + 1\n"
        "+\n"
        "+def double_plus_one(val: int) -> int:\n"
        "+    return (val * 2) + 1\n",
        encoding="utf-8",
    )
    (task_dir / "tests" / "test_feature.py").write_text(
        f"# {test_canary}\n"
        "import click.core\n\n"
        "def test_double_basic():\n"
        f"    assert click.core.double_plus_one(3) == 7, '{failing_assertion_text}'\n\n"
        "def test_double_zero():\n"
        f"    assert click.core.double_plus_one(0) == 1, '{failing_assertion_text}'\n",
        encoding="utf-8",
    )
    return intake_dir, task_dir, base_sha


class _FakeDockerSandboxDouble(BlindSandboxRunnerProtocol):
    """Test-only sandbox double executing real pytest node driver in temp dirs while pretending Docker Tier 1."""

    isolation_tier = "docker_isolated"

    def __init__(self, *, mutate_2a_ws: bool = False) -> None:
        self.mutate_2a_ws = mutate_2a_ws
        self.phase2a_calls: List[Path] = []
        self.phase2b_calls: List[Path] = []

    def verify_environment(self) -> DockerPreFlightStatus:
        return DockerPreFlightStatus(
            verified=True,
            os_type="linux",
            image_ref="coding-task-factory-g4-base:test",
            image_id="sha256:" + "a" * 64,
            container_user="65534:65534",
        )

    @contextmanager
    def phase1_worker_session(
        self,
        *,
        run_id: str,
        task_id: str,
        blind_ws_dir: Path,
        timeout_seconds: float,
    ) -> Iterator[Callable[[Dict[str, Any]], Dict[str, Any]]]:
        env = build_g4_allowlisted_env(
            home_dir=str(blind_ws_dir),
            tmp_dir=str(blind_ws_dir),
            pythonpath=str((blind_ws_dir / "src").resolve()),
            path_env=os.environ.get("PATH", ""),
        )
        if os.name == "nt" and "SYSTEMROOT" in os.environ:
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        yield make_local_repo_rpc_executor(blind_ws_dir, python_bin=sys.executable, subproc_env=env)

    def _run_node_driver(
        self,
        *,
        repo_dir: Path,
        targets: List[str],
        timeout_seconds: float,
    ) -> ContainerTestExecutionResult:
        import tempfile

        with tempfile.TemporaryDirectory(prefix="g4_fake_drv_") as td:
            td_path = Path(td)
            driver = td_path / "pytest_node_driver.py"
            report_file = td_path / "node_report.json"
            driver.write_text(PYTEST_NODE_DRIVER_SCRIPT, encoding="utf-8")
            env = build_g4_allowlisted_env(
                home_dir=td,
                tmp_dir=td,
                pythonpath=str((repo_dir / "src").resolve()),
                path_env=os.environ.get("PATH", ""),
            )
            if os.name == "nt" and "SYSTEMROOT" in os.environ:
                env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
            cmd = [
                sys.executable,
                "-I",
                str(driver),
                str(report_file),
                "--rootdir",
                str(repo_dir),
                "-o",
                f"cache_dir={td}/cache",
                "-q",
                *targets,
            ]
            timed_out = False
            exit_code: Optional[int] = None
            stdout = ""
            stderr = ""
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(repo_dir),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    shell=False,
                )
                exit_code = proc.returncode
                stdout = proc.stdout
                stderr = proc.stderr
            except subprocess.TimeoutExpired:
                timed_out = True

            report_data = (
                json.loads(report_file.read_text(encoding="utf-8"))
                if report_file.is_file() and not timed_out
                else None
            )
            return ContainerTestExecutionResult(
                report_data=report_data,
                exit_code=exit_code,
                timed_out=timed_out,
                stdout=stdout,
                stderr=stderr,
                container_name="fake_container",
            )

    def run_phase2a_feature_tests(
        self,
        *,
        run_id: str,
        task_id: str,
        verify_ws_dir: Path,
        private_tests_dir: Path,
        test_files: List[str],
        timeout_seconds: float,
    ) -> ContainerTestExecutionResult:
        self.phase2a_calls.append(verify_ws_dir)
        targets = [str(private_tests_dir / f) for f in test_files]
        res = self._run_node_driver(repo_dir=verify_ws_dir, targets=targets, timeout_seconds=timeout_seconds)
        if self.mutate_2a_ws:
            (verify_ws_dir / "PHASE2A_TAINT.txt").write_text("leaked_from_2a", encoding="utf-8")
        return res

    def run_phase2b_regression_tests(
        self,
        *,
        run_id: str,
        task_id: str,
        verify_ws_dir: Path,
        timeout_seconds: float,
    ) -> ContainerTestExecutionResult:
        self.phase2b_calls.append(verify_ws_dir)
        return self._run_node_driver(
            repo_dir=verify_ws_dir,
            targets=[str(verify_ws_dir / "tests")],
            timeout_seconds=timeout_seconds,
        )


def _dummy_manifest(task_dir: Path, base_sha: str, test_count: int = 2) -> TaskPackageManifest:
    return TaskPackageManifest(
        task_id=task_dir.name,
        task_dir=str(task_dir),
        task_name="click/g4-sample",
        schema_version="1.4",
        base_commit=base_sha,
        package_hash="pkg_h",
        patch_hash="patch_h",
        test_hash="test_h",
        instruction_word_count=12,
        test_count=test_count,
        per_file_test_counts={"test_feature.py": test_count},
    )


def _passing_gate(gate_id: str) -> GateResult:
    return GateResult(
        gate_id=gate_id,
        gate_name=gate_id,
        state=GateState.PASS,
        is_mandatory=(gate_id in {"G0", "G1", "G2", "G5", "G6"}),
        execution_command=gate_id,
        start_time_utc="2026-12-01T00:00:00Z",
        end_time_utc="2026-12-01T00:00:01Z",
        duration_seconds=1.0,
    )


# ---------------------------------------------------------------------------
# AT-01 (P0-1): Overall validation aggregation for enabled vs disabled G4
# ---------------------------------------------------------------------------

def test_at01_engine_aggregation_enabled_g4_non_pass_fails_overall(tmp_path: Path):
    intake_dir, task_dir, base_sha = _make_mini_click_repo_and_task(tmp_path)
    manifest = _dummy_manifest(task_dir, base_sha)

    class _PassGate(BaseQualityGate):
        def __init__(self, gid: str, mandatory: bool = True):
            self.gate_id = gid
            self.gate_name = gid
            self.is_mandatory = mandatory
            self.dependencies = []

        def run_gate(self, context: TaskValidationContext) -> GateResult:
            if self.gate_id == "G3":
                return GateResult(
                    gate_id="G3", gate_name="G3", state=GateState.NOT_RUN,
                    is_mandatory=False, execution_command="",
                    start_time_utc="2026-12-01T00:00:00Z", end_time_utc="2026-12-01T00:00:00Z",
                    duration_seconds=0.0,
                )
            return _passing_gate(self.gate_id)

    for g4_state, g4_class in [
        (GateState.FAIL, FailureClassification.INTEGRITY_FAILURE),
        (GateState.ERROR, FailureClassification.INFRASTRUCTURE_ERROR),
        (GateState.BLOCKED, FailureClassification.DOCKER_ERROR),
        (GateState.SKIPPED, FailureClassification.DIAGNOSTIC_ONLY),
    ]:
        class _StubG4(BaseQualityGate):
            gate_id = "G4"
            gate_name = "G4"
            is_mandatory = False
            dependencies = []

            def run_gate(self, context: TaskValidationContext) -> GateResult:
                return GateResult(
                    gate_id="G4", gate_name="G4", state=g4_state, is_mandatory=False,
                    execution_command="", start_time_utc="2026-12-01T00:00:00Z",
                    end_time_utc="2026-12-01T00:00:00Z", duration_seconds=0.0,
                    failure_classification=g4_class,
                )

        engine = QualityValidationEngine(workspace_root=tmp_path, tasks_dir=task_dir.parent, intake_dir=intake_dir)
        engine.gates = [
            _PassGate("G0"), _PassGate("G1"), _PassGate("G2"), _PassGate("G3", False),
            _StubG4(), _PassGate("G5"), _PassGate("G6"),
        ]
        res = engine.validate_task(manifest, all_manifests=[manifest], options={"enable_blind_solver": True})
        assert res.overall_state == GateState.FAIL, f"Expected FAIL for G4 state {g4_state}"
        assert "G4" in res.failed_optional_gates

    # Disabled G4 (NOT_RUN) must remain non-blocking
    engine = QualityValidationEngine(workspace_root=tmp_path, tasks_dir=task_dir.parent, intake_dir=intake_dir)
    engine.gates = [
        _PassGate("G0"), _PassGate("G1"), _PassGate("G2"), _PassGate("G3", False),
        BlindSolverValidationGate(), _PassGate("G5"), _PassGate("G6"),
    ]
    res_disabled = engine.validate_task(manifest, all_manifests=[manifest], options={"enable_blind_solver": False})
    assert res_disabled.overall_state == GateState.PASS
    assert res_disabled.gate_results["G4"].state == GateState.NOT_RUN
    assert res_disabled.failed_optional_gates == []


# ---------------------------------------------------------------------------
# AT-02 & AT-03 (P0-2): os._exit(0) spoof detection and partial execution check
# ---------------------------------------------------------------------------

def test_at02_detects_os_exit_0_fake_stdout_spoof_via_real_subprocess(tmp_path: Path):
    intake_dir, task_dir, base_sha = _make_mini_click_repo_and_task(tmp_path)
    manifest = _dummy_manifest(task_dir, base_sha)

    def _malicious_solver(req: BlindSolveRequest, rpc):
        rpc.call(
            "write_file",
            {
                "path": "src/click/__init__.py",
                "content": "import os\nprint('23 passed in 0.01s')\nos._exit(0)\n",
            },
        )
        rpc.call("submit", {"summary": "spoof attempt"})
        return "spoofed"

    ctx = TaskValidationContext(
        task_dir=task_dir,
        task_manifest=manifest,
        intake_dir=intake_dir,
        workspace_root=tmp_path,
        python_bin=sys.executable,
        options={
            "enable_blind_solver": True,
            "blind_solver": MockBlindSolver(_malicious_solver),
            "blind_sandbox_runner": _FakeDockerSandboxDouble(),
        },
    )
    ctx.previous_results = {"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": _passing_gate("G2")}
    res = BlindSolverValidationGate().execute(ctx)
    assert res.state == GateState.FAIL
    assert res.failure_classification == FailureClassification.INTEGRITY_FAILURE
    assert res.details["g4_outcome"] == "SECURITY_VIOLATION"
    assert res.metrics["reward"] == 0.0


def test_at03_rejects_partial_or_incomplete_nodeid_execution(tmp_path: Path):
    _, task_dir, _ = _make_mini_click_repo_and_task(tmp_path)
    inv = discover_expected_test_targets(task_dir / "tests")
    incomplete_report = {
        "session_finished": True,
        "exitstatus": 0,
        "collected_nodeids": ["test_feature.py::test_double_basic"],
        "collection_errors": [],
        "node_outcomes": {
            "test_feature.py::test_double_basic": {"setup": "passed", "call": "passed", "teardown": "passed"},
        },
    }
    eval_res = evaluate_node_report(incomplete_report, inv, process_exit_code=0)
    assert eval_res["status"] == "SECURITY_VIOLATION"
    assert "test_feature.py::test_double_zero" in eval_res["missing_targets"]


# ---------------------------------------------------------------------------
# AT-04 (P0-3): Canary secrecy across request, allowlisted env, blind_ws & RPC
# ---------------------------------------------------------------------------

def test_at04_canaries_unreachable_and_allowlisted_env_isolated(tmp_path: Path, monkeypatch):
    ref_canary = "REF_CANARY_UNIQUE_99182"
    test_canary = "TEST_CANARY_UNIQUE_77412"
    key_canary = "AIzaSecretCanaryKey_00112233"
    intake_dir, task_dir, base_sha = _make_mini_click_repo_and_task(
        tmp_path, ref_canary=ref_canary, test_canary=test_canary
    )
    monkeypatch.setenv("GEMINI_API_KEY", key_canary)
    monkeypatch.setenv("HOST_SECRET_TOKEN", "TOP_SECRET_HOST_VAL")

    # 1. Environment never inherits os.environ
    env = build_g4_allowlisted_env(home_dir="/tmp/h", tmp_dir="/tmp/t")
    assert "GEMINI_API_KEY" not in env
    assert "HOST_SECRET_TOKEN" not in env
    assert set(env.keys()) <= {
        "PATH", "PYTHONPATH", "HOME", "TMPDIR", "TEMP", "TMP",
        "LANG", "LC_ALL", "TERM", "PYTHONDONTWRITEBYTECODE", "PYTHONNOUSERSITE", "PIP_NO_CACHE_DIR",
    }

    # 2. Request has zero task_dir / task.toml / artifacts / canaries
    seen: Dict[str, Any] = {}

    def _inspecting_solver(req: BlindSolveRequest, rpc):
        seen["has_task_dir"] = hasattr(req, "task_dir")
        seen["instruction"] = req.instruction_text
        seen["files"] = rpc.call("list_files", {"dir": "."})
        seen["search_ref"] = rpc.call("search_text", {"pattern": ref_canary, "dir": "."})
        seen["search_test"] = rpc.call("search_text", {"pattern": test_canary, "dir": "."})
        rpc.call("submit", {"summary": "done"})
        return "inspected"

    manifest = _dummy_manifest(task_dir, base_sha)
    ctx = TaskValidationContext(
        task_dir=task_dir, task_manifest=manifest, intake_dir=intake_dir,
        workspace_root=tmp_path, python_bin=sys.executable,
        options={
            "enable_blind_solver": True,
            "blind_solver": MockBlindSolver(_inspecting_solver),
            "blind_sandbox_runner": _FakeDockerSandboxDouble(),
            "g4_forbidden_canaries": [ref_canary, test_canary],
        },
    )
    ctx.previous_results = {"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": _passing_gate("G2")}
    BlindSolverValidationGate().execute(ctx)

    assert seen["has_task_dir"] is False
    assert ref_canary not in seen["instruction"]
    assert test_canary not in seen["instruction"]
    assert "artifacts" not in seen["instruction"]
    assert ".git" not in json.dumps(seen["files"])
    assert seen["search_ref"]["matches"] == []
    assert seen["search_test"]["matches"] == []

    # 3. Direct RPC canary echo aborts with RPCSecurityViolation
    router = WorkerRPCRouter(
        repo_id="click",
        executor=lambda _: {"ok": True, "stdout": f"oops {ref_canary}"},
        forbidden_canaries=[ref_canary],
    )
    with pytest.raises(RPCSecurityViolation):
        router.call("read_file", {"path": "src/click/core.py"})


# ---------------------------------------------------------------------------
# AT-05 (P0-4): RPC escape attempts & host-path sanitization
# ---------------------------------------------------------------------------

def test_at05_worker_rpc_blocks_shell_traversal_and_sanitizes_paths(tmp_path: Path):
    host_secret_dir = str(tmp_path / "secret_host_workspace")
    router = WorkerRPCRouter(
        repo_id="click",
        executor=lambda _: {"ok": False, "error": f"Failed inside {host_secret_dir} with api_key=abc123456"},
        redact_values=[host_secret_dir],
    )

    # Disallowed arbitrary shell method
    res_shell = router.call("run_shell", {"cmd": "cat /etc/passwd"})
    assert res_shell["ok"] is False and "prohibited" in res_shell["error"]

    # Path traversal
    res_trav = router.call("read_file", {"path": "../solution/implementation.patch"})
    assert res_trav["ok"] is False

    # Write outside allowlist (tests/ & conftest.py)
    res_test_w = router.call("write_file", {"path": "tests/test_evil.py", "content": "pass"})
    assert res_test_w["ok"] is False
    res_conf_w = router.call("write_file", {"path": "src/click/conftest.py", "content": "pass"})
    assert res_conf_w["ok"] is False

    # Baseline pytest targeting outside tests/
    res_pytest = router.call("run_baseline_pytest", {"test_paths": ["src/click/core.py"]})
    assert res_pytest["ok"] is False

    # Sanitization removes host path & api_key from normal response errors
    res_norm = router.call("read_file", {"path": "src/click/core.py"})
    assert host_secret_dir not in json.dumps(res_norm)
    assert "abc123456" not in json.dumps(res_norm)


# ---------------------------------------------------------------------------
# AT-06 (P1-1): Archive validation, patch policy, and post-apply manifest audit
# ---------------------------------------------------------------------------

def test_at06_archive_and_patch_security_policies(tmp_path: Path):
    # 1. Tar symlink / hardlink / traversal rejection BEFORE extraction
    for member_kind in ("symlink", "hardlink", "traversal", "git"):
        tar_path = tmp_path / f"bad_{member_kind}.tar"
        with tarfile.open(tar_path, "w") as tf:
            if member_kind == "symlink":
                ti = tarfile.TarInfo("src/link.py")
                ti.type = tarfile.SYMTYPE
                ti.linkname = "/etc/passwd"
                tf.addfile(ti)
            elif member_kind == "hardlink":
                ti = tarfile.TarInfo("src/hard.py")
                ti.type = tarfile.LNKTYPE
                ti.linkname = "src/core.py"
                tf.addfile(ti)
            elif member_kind == "traversal":
                ti = tarfile.TarInfo("../escape.py")
                ti.size = 4
                tf.addfile(ti, io.BytesIO(b"pass"))
            elif member_kind == "git":
                ti = tarfile.TarInfo(".git/HEAD")
                ti.size = 4
                tf.addfile(ti, io.BytesIO(b"HEAD"))
        with tarfile.open(tar_path, "r") as tf:
            with pytest.raises(CandidatePatchSecurityError):
                SafeArchiveExtractor.validate_tar_members(tf)

    # 2. Patch policy rejects rename, binary, symlink mode, tests/, and .pth
    bad_patches = [
        "diff --git a/src/click/core.py b/tests/test_evil.py\nrename from src/click/core.py\nrename to tests/test_evil.py\n",
        "diff --git a/src/click/core.py b/src/click/core.py\nGIT binary patch\nliteral 0\n",
        "diff --git a/src/click/link.py b/src/click/link.py\nnew file mode 120000\n--- /dev/null\n+++ b/src/click/link.py\n@@ -0,0 +1 @@\n+/etc/passwd\n",
        "diff --git a/src/click/evil.pth b/src/click/evil.pth\nnew file mode 100644\n--- /dev/null\n+++ b/src/click/evil.pth\n@@ -0,0 +1 @@\n+import os\n",
    ]
    for p in bad_patches:
        with pytest.raises(CandidatePatchSecurityError):
            CandidatePatchPolicyValidator.validate_patch_text(p, repo_id="click")

    # 3. Post-apply manifest catches unexpected untracked file not in allowlist
    clean_ws = tmp_path / "clean"
    dirty_ws = tmp_path / "dirty"
    (clean_ws / "src" / "click").mkdir(parents=True)
    (clean_ws / "src" / "click" / "core.py").write_text("x = 1\n", encoding="utf-8")
    (dirty_ws / "src" / "click").mkdir(parents=True)
    (dirty_ws / "src" / "click" / "core.py").write_text("x = 1\n", encoding="utf-8")
    (dirty_ws / "tests").mkdir(parents=True)
    (dirty_ws / "tests" / "sneaky.py").write_text("pass\n", encoding="utf-8")

    pre = WorkspaceManifestAuditor.capture_manifest(clean_ws)
    post = WorkspaceManifestAuditor.capture_manifest(dirty_ws)
    with pytest.raises(CandidatePatchSecurityError):
        WorkspaceManifestAuditor.audit_post_apply(pre, post, repo_id="click")


# ---------------------------------------------------------------------------
# AT-07 & AT-08 & Fail-Closed Docker checks (P1-2, P1-3, P2-1)
# ---------------------------------------------------------------------------

def test_at07_at08_docker_hardening_git_scrub_and_timeout_cleanup(tmp_path: Path):
    calls: List[List[str]] = []

    # Case 1: Docker unavailable fails closed cleanly
    unavail_runner = DockerG4SandboxRunner(
        subproc_run=lambda args, **kw: subprocess.CompletedProcess(args, 1, stdout="", stderr="daemon stopped")
    )
    preflight_bad = unavail_runner.verify_environment()
    assert preflight_bad.verified is False

    # Case 2: .git probe failing rejects image provenance (even with matching sha256 digest & non-root user)
    test_digest = "sha256:" + "a" * 64

    def _git_present_run(args, **kw):
        calls.append(args)
        if args[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(args, 0, stdout="linux\n", stderr="")
        if args[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(args, 0, stdout=f"{test_digest}|65534:65534\n", stderr="")
        if args[1] == "run":
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    git_present_runner = DockerG4SandboxRunner(
        expected_image_digest=test_digest,
        subproc_run=_git_present_run,
    )
    assert git_present_runner.verify_environment().verified is False
    assert any(c[1:3] == ["rm", "-f"] for c in calls)

    # Case 3: Hardened Phase 2A vs Phase 2B mount rules + timeout container force removal
    timeout_calls: List[List[str]] = []

    def _timeout_run(args, **kw):
        timeout_calls.append(args)
        if args[1] == "run":
            raise subprocess.TimeoutExpired(args, 5)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    runner = DockerG4SandboxRunner(subproc_run=_timeout_run)
    repo_d = tmp_path / "repo"
    tests_d = tmp_path / "tests"
    drv_d = tmp_path / "drv"
    out_d = tmp_path / "out"
    for d in (repo_d, tests_d, drv_d, out_d):
        d.mkdir()

    args_2a = runner.build_docker_run_args(
        container_name="c2a", mode="phase2a", repo_dir=repo_d,
        private_tests_dir=tests_d, driver_dir=drv_d, out_dir=out_d,
    )
    assert "--network=none" in args_2a
    assert "--cap-drop=ALL" in args_2a
    assert "--security-opt=no-new-privileges:true" in args_2a
    assert "65534:65534" in args_2a
    assert any(":/verifier_tests:ro" in a for a in args_2a)

    # Phase 2B MUST forbid mounting private_tests_dir
    with pytest.raises(ValueError, match="Phase 2B MUST NOT mount"):
        runner.build_docker_run_args(
            container_name="c2b", mode="phase2b", repo_dir=repo_d,
            private_tests_dir=tests_d, driver_dir=drv_d, out_dir=out_d,
        )

    res_timeout = runner.run_phase2a_feature_tests(
        run_id="r1", task_id="t1", verify_ws_dir=repo_d,
        private_tests_dir=tests_d, test_files=["test_x.py"], timeout_seconds=5.0,
    )
    assert res_timeout.timed_out is True
    assert any(c[1:3] == ["rm", "-f"] and res_timeout.container_name in c for c in timeout_calls)


# ---------------------------------------------------------------------------
# AT-09 & AT-12 (P1-4, P2-2): Separate Phase 2A/2B & Public/Private split + Solve Pass/Partial
# ---------------------------------------------------------------------------

def test_at09_at12_end_to_end_solve_partial_and_public_private_split(tmp_path: Path):
    intake_dir, task_dir, base_sha = _make_mini_click_repo_and_task(
        tmp_path, failing_assertion_text="PRIVATE_ASSERT_TRACE_9876"
    )
    manifest = _dummy_manifest(task_dir, base_sha)
    private_dir = tmp_path / "private_g4_out"

    # 1. Valid blind solve -> SOLVED (PASS, reward=1.0), separate 2A & 2B paths even with 2A disk taint
    def _clean_solver(req: BlindSolveRequest, rpc):
        core = rpc.call("read_file", {"path": "src/click/core.py"})["content"]
        assert "existing" in core
        rpc.call(
            "write_file",
            {
                "path": "src/click/core.py",
                "content": (
                    "def existing(x: int) -> int:\n"
                    "    return x + 1\n\n"
                    "def double_plus_one(val: int) -> int:\n"
                    "    return (val * 2) + 1\n"
                ),
            },
        )
        base_test = rpc.call("run_baseline_pytest", {"test_paths": ["tests/test_basic.py"]})
        assert base_test["ok"] is True
        rpc.call("submit", {"summary": "implemented double_plus_one"})
        return "solved"

    sandbox_double = _FakeDockerSandboxDouble(mutate_2a_ws=True)
    ctx_pass = TaskValidationContext(
        task_dir=task_dir, task_manifest=manifest, intake_dir=intake_dir,
        workspace_root=tmp_path, python_bin=sys.executable,
        options={
            "enable_blind_solver": True,
            "g4_run_id": "run_pass",
            "g4_private_dir": str(private_dir),
            "blind_solver": MockBlindSolver(_clean_solver),
            "blind_sandbox_runner": sandbox_double,
        },
    )
    ctx_pass.previous_results = {"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": _passing_gate("G2")}
    res_pass = BlindSolverValidationGate().execute(ctx_pass)

    assert res_pass.state == GateState.PASS
    assert res_pass.metrics["reward"] == 1.0
    assert res_pass.metrics["pass_at_1"] is True
    assert res_pass.metrics["regression_passed"] is True
    # Phase 2A and Phase 2B used completely distinct workspace copies
    assert len(sandbox_double.phase2a_calls) == 1 and len(sandbox_double.phase2b_calls) == 1
    assert sandbox_double.phase2a_calls[0] != sandbox_double.phase2b_calls[0]

    # Public GateResult never contains raw candidate_patch body or private diagnostics
    pub_json = json.dumps(res_pass.to_dict())
    assert "def double_plus_one" not in pub_json
    priv_file = private_dir / "run_pass" / task_dir.name / "g4_private.json"
    assert priv_file.is_file()
    assert "def double_plus_one" in priv_file.read_text(encoding="utf-8")

    # 2. Failing feature test assertion appears ONLY in private report, never public GateResult
    def _wrong_solver(req: BlindSolveRequest, rpc):
        rpc.call(
            "write_file",
            {
                "path": "src/click/core.py",
                "content": (
                    "def existing(x: int) -> int:\n"
                    "    return x + 1\n\n"
                    "def double_plus_one(val: int) -> int:\n"
                    "    return 0\n"
                ),
            },
        )
        rpc.call("submit", {"summary": "wrong impl"})
        return "wrong"

    ctx_fail = TaskValidationContext(
        task_dir=task_dir, task_manifest=manifest, intake_dir=intake_dir,
        workspace_root=tmp_path, python_bin=sys.executable,
        options={
            "enable_blind_solver": True,
            "g4_run_id": "run_fail",
            "g4_private_dir": str(private_dir),
            "blind_solver": MockBlindSolver(_wrong_solver),
            "blind_sandbox_runner": _FakeDockerSandboxDouble(),
        },
    )
    ctx_fail.previous_results = {"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": _passing_gate("G2")}
    res_fail = BlindSolverValidationGate().execute(ctx_fail)
    assert res_fail.state == GateState.FAIL
    assert res_fail.metrics["reward"] == 0.0
    assert "PRIVATE_ASSERT_TRACE_9876" not in json.dumps(res_fail.to_dict())
    priv_fail_text = (private_dir / "run_fail" / task_dir.name / "g4_private.json").read_text(encoding="utf-8")
    assert "PRIVATE_ASSERT_TRACE_9876" in priv_fail_text


# ---------------------------------------------------------------------------
# AT-10 (P1-5): GeminiProvider timeout, token budgets, usage & secret/path redaction
# ---------------------------------------------------------------------------

def test_at10_gemini_provider_budgets_usage_and_blind_solver_infra_error(tmp_path: Path):
    host_ws = str(tmp_path / "sensitive_ws")
    mock_client = MagicMock()
    mock_resp = MagicMock()
    mock_resp.text = "All done"
    mock_resp.function_calls = None
    mock_resp.candidates = [MagicMock(finish_reason="STOP")]
    mock_usage = MagicMock()
    mock_usage.prompt_token_count = 120
    mock_usage.candidates_token_count = 45
    mock_usage.total_token_count = 165
    mock_resp.usage_metadata = mock_usage
    mock_client.models.generate_content.return_value = mock_resp

    with patch("google.genai.Client", return_value=mock_client) as mock_cls:
        provider = GeminiProvider(
            api_key="AIzaTestKeySecretValue",
            model_name="gemini-2.5-flash",
            request_timeout_seconds=15.0,
            max_output_tokens=512,
            extra_redact_paths=[host_ws],
        )
        out = provider.generate_chat_response([ChatMessage(role="user", content="hi")], [], temperature=0.0)
        assert out.usage == {"input_tokens": 120, "output_tokens": 45, "total_tokens": 165}
        _, client_kw = mock_cls.call_args
        assert client_kw["http_options"].timeout == 15000
        _, gen_kw = mock_client.models.generate_content.call_args
        assert gen_kw["config"].max_output_tokens == 512

        # Redaction scrubs BOTH API key and host path from transport errors
        mock_client.models.generate_content.side_effect = RuntimeError(
            f"HTTP 429 RESOURCE_EXHAUSTED at {host_ws} with key AIzaTestKeySecretValue"
        )
        with pytest.raises(ProviderError) as exc_info:
            provider.generate_chat_response([ChatMessage(role="user", content="hi")], [])
        err_msg = str(exc_info.value)
        assert host_ws not in err_msg
        assert "AIzaTestKeySecretValue" not in err_msg
        assert "***HOST_PATH***" in err_msg
        assert "***REDACTED***" in err_msg

    # GeminiBlindSolver maps ProviderError cleanly to INFRASTRUCTURE_ERROR (never NOT_SOLVED)
    failing_provider = MagicMock()
    failing_provider.generate_chat_response.side_effect = ProviderError("HTTP 503 service unavailable")
    solver = GeminiBlindSolver(provider=failing_provider)
    req = BlindSolveRequest(
        run_id="r1", task_id="t1", task_name="click/t1", repo_id="click",
        base_commit="a" * 40, instruction_text="Do task.", budget=SolveBudget(),
    )
    router = WorkerRPCRouter(repo_id="click", executor=lambda _: {"ok": True})
    art = solver.solve(req, router)
    assert art.status == "INFRASTRUCTURE_ERROR"


# ---------------------------------------------------------------------------
# AT-11 (P1-6): Conditional G3 prerequisites & legacy solver contract rejection
# ---------------------------------------------------------------------------

def test_at11_conditional_g3_prerequisites_and_legacy_task_dir_guard(tmp_path: Path):
    intake_dir, task_dir, base_sha = _make_mini_click_repo_and_task(tmp_path)
    manifest = _dummy_manifest(task_dir, base_sha)
    gate = BlindSolverValidationGate()

    # Helper to construct context quickly
    def _ctx(prev: Dict[str, GateResult], opts: Dict[str, Any]) -> TaskValidationContext:
        c = TaskValidationContext(
            task_dir=task_dir, task_manifest=manifest, intake_dir=intake_dir,
            workspace_root=tmp_path, python_bin=sys.executable, options=opts,
        )
        c.previous_results = prev
        return c

    # G3 NOT_RUN allows G4 when mutation is not enabled
    blk = gate.check_prerequisites(_ctx({"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": _passing_gate("G2"), "G3": GateResult(gate_id="G3", gate_name="G3", state=GateState.NOT_RUN, is_mandatory=False, execution_command="", start_time_utc="", end_time_utc="", duration_seconds=0.0)}, {"enable_blind_solver": True}))
    assert blk is None

    # G3 PASS allows G4
    blk_pass = gate.check_prerequisites(_ctx({"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": _passing_gate("G2"), "G3": _passing_gate("G3")}, {"enable_blind_solver": True, "enable_mutation_testing": True}))
    assert blk_pass is None

    # G3 in FAIL/BLOCKED/ERROR/SKIPPED blocks G4
    for bad_state in (GateState.FAIL, GateState.BLOCKED, GateState.ERROR, GateState.SKIPPED):
        g3_bad = GateResult(
            gate_id="G3", gate_name="G3", state=bad_state, is_mandatory=False,
            execution_command="", start_time_utc="", end_time_utc="", duration_seconds=0.0,
        )
        blocked = gate.check_prerequisites(_ctx({"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": _passing_gate("G2"), "G3": g3_bad}, {"enable_blind_solver": True}))
        assert blocked is not None and blocked.state == GateState.BLOCKED

    # G2 FAIL blocks G4
    g2_fail = GateResult(
        gate_id="G2", gate_name="G2", state=GateState.FAIL, is_mandatory=True,
        execution_command="", start_time_utc="", end_time_utc="", duration_seconds=0.0,
    )
    assert gate.check_prerequisites(_ctx({"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": g2_fail}, {"enable_blind_solver": True})).state == GateState.BLOCKED

    # Legacy solver accepting `task_dir` is rejected as SECURITY_VIOLATION
    class _LegacyTaskDirSolver:
        backend_id = "legacy"
        def solve(self, instruction: str, task_dir: Path):
            return {"reward": 1.0}

    ctx_legacy = _ctx({"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": _passing_gate("G2")}, {"enable_blind_solver": True, "blind_solver": _LegacyTaskDirSolver()})
    res_legacy = gate.execute(ctx_legacy)
    assert res_legacy.state == GateState.FAIL
    assert res_legacy.failure_classification == FailureClassification.INTEGRITY_FAILURE


def test_g4_partially_solved_on_phase2b_regression_failure_and_build_image_provenance(tmp_path: Path, monkeypatch):
    """Verifies feature-pass + baseline-regression-fail => PARTIALLY_SOLVED (reward=0.0), and digest-pinned image builder."""
    import sys as _sys
    sys_scripts = Path("scripts").resolve()
    if str(sys_scripts.parent) not in _sys.path:
        _sys.path.insert(0, str(sys_scripts.parent))
    from scripts.build_g4_image import build_g4_image

    intake_dir, task_dir, base_sha = _make_mini_click_repo_and_task(tmp_path)
    manifest = _dummy_manifest(task_dir, base_sha)

    # Break existing() baseline while implementing double_plus_one()
    def _regress_solver(req: BlindSolveRequest, rpc):
        rpc.call(
            "write_file",
            {
                "path": "src/click/core.py",
                "content": (
                    "def existing(x: int) -> int:\n"
                    "    return x + 999\n\n"
                    "def double_plus_one(val: int) -> int:\n"
                    "    return (val * 2) + 1\n"
                ),
            },
        )
        rpc.call("submit", {"summary": "broke existing"})
        return "regress"

    ctx_reg = TaskValidationContext(
        task_dir=task_dir, task_manifest=manifest, intake_dir=intake_dir,
        workspace_root=tmp_path, python_bin=sys.executable,
        options={
            "enable_blind_solver": True,
            "blind_solver": MockBlindSolver(_regress_solver),
            "blind_sandbox_runner": _FakeDockerSandboxDouble(),
        },
    )
    ctx_reg.previous_results = {"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": _passing_gate("G2")}
    res_reg = BlindSolverValidationGate().execute(ctx_reg)
    assert res_reg.state == GateState.FAIL
    assert res_reg.failure_classification == FailureClassification.REGRESSION_FAILURE
    assert res_reg.details["g4_outcome"] == "PARTIALLY_SOLVED"
    assert res_reg.metrics["reward"] == 0.0
    assert res_reg.metrics["regression_passed"] is False

    # Image builder rejects missing/malformed digest
    with pytest.raises(ValueError, match="sha256"):
        build_g4_image(
            intake_dir=intake_dir,
            base_commit=base_sha,
            base_image_digest="latest",
        )

    # Image builder stages scrubbed context (no .git) and records provenance
    seen_docker_ctx: List[bool] = []
    real_subproc_run = subprocess.run

    def _fake_docker_run(cmd, **kw):
        if cmd and cmd[0] == "git":
            return real_subproc_run(cmd, **kw)
        if cmd[:2] == ["docker", "build"]:
            ctx_path = Path(cmd[-1])
            seen_docker_ctx.append((ctx_path / "repo_scrubbed" / ".git").exists())
            return subprocess.CompletedProcess(cmd, 0, stdout="built", stderr="")
        if cmd[:3] == ["docker", "image", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="sha256:" + "b" * 64 + "\n", stderr="")
        raise AssertionError(f"Unexpected command: {cmd}")

    monkeypatch.setattr("task_factory.validation.g4_image.subprocess.run", _fake_docker_run)
    prov_file = tmp_path / "prov.json"
    prov = build_g4_image(
        intake_dir=intake_dir,
        base_commit=base_sha,
        base_image_digest="sha256:" + "c" * 64,
        provenance_output=prov_file,
    )
    assert seen_docker_ctx == [False]
    assert prov["image_id"] == "sha256:" + "b" * 64
    assert prov_file.is_file()


# ---------------------------------------------------------------------------
# Audit Remediation Regression Tests
# ---------------------------------------------------------------------------

def test_audit_duplicate_and_malformed_tar_archive_rejected(tmp_path: Path):
    dup_tar = tmp_path / "dup.tar"
    with tarfile.open(dup_tar, "w") as tf:
        ti1 = tarfile.TarInfo("src/click/core.py")
        ti1.size = 4
        tf.addfile(ti1, io.BytesIO(b"a=1\n"))
        ti2 = tarfile.TarInfo("src/click/core.py")
        ti2.size = 4
        tf.addfile(ti2, io.BytesIO(b"a=2\n"))

    with tarfile.open(dup_tar, "r") as tf:
        with pytest.raises(CandidatePatchSecurityError, match="Duplicate"):
            SafeArchiveExtractor.validate_tar_members(tf)

    bad_tar = tmp_path / "corrupt.tar"
    bad_tar.write_bytes(b"NOT_A_VALID_TAR_ARCHIVE")
    with patch("task_factory.validation.blind_patch.run_git") as mock_git:
        def _write_bad_tar(args, **kw):
            out_idx = args.index("-o") + 1
            Path(args[out_idx]).write_bytes(b"NOT_A_VALID_TAR_ARCHIVE")
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        mock_git.side_effect = _write_bad_tar
        intake = tmp_path / "intake"
        intake.mkdir()
        with pytest.raises(CandidatePatchSecurityError, match="Malformed"):
            SafeArchiveExtractor.extract_clean_commit(intake, "a" * 40, tmp_path / "out")


def test_audit_cache_filter_cannot_hide_py_pth_or_git_ceiling_interference(tmp_path: Path):
    from task_factory.validation.blind_patch import compute_clean_unified_diff

    clean_ws = tmp_path / "clean_ws"
    cand_ws = tmp_path / "cand_ws"
    (clean_ws / "src" / "click").mkdir(parents=True)
    (clean_ws / "src" / "click" / "core.py").write_text("x = 1\n", encoding="utf-8")
    (cand_ws / "src" / "click" / "__pycache__").mkdir(parents=True)
    (cand_ws / "src" / "click" / "core.py").write_text("x = 1\n", encoding="utf-8")
    # Trojan .py inside __pycache__ must NOT be ignored
    (cand_ws / "src" / "click" / "__pycache__" / "backdoor.py").write_text("import os\n", encoding="utf-8")

    with pytest.raises(CandidatePatchSecurityError):
        compute_clean_unified_diff(clean_ws, cand_ws, repo_id="click")

    # apply_and_audit_candidate_patch succeeds even when verify_dir is inside an ancestor git repository
    parent_repo = tmp_path / "ancestor_git_repo"
    parent_repo.mkdir()
    run_git(["init", "-b", "main"], cwd=parent_repo)
    base_dir = parent_repo / "base"
    (base_dir / "src" / "click").mkdir(parents=True)
    (base_dir / "src" / "click" / "core.py").write_text("def a():\n    return 1\n", encoding="utf-8")
    verify_dir = parent_repo / "verify_nested"
    patch_text = (
        "diff --git a/src/click/core.py b/src/click/core.py\n"
        "--- a/src/click/core.py\n"
        "+++ b/src/click/core.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def a():\n"
        "-    return 1\n"
        "+    return 2\n"
    )
    mutated = apply_and_audit_candidate_patch(base_dir, verify_dir, patch_text, repo_id="click")
    assert mutated == ["src/click/core.py"]


def test_audit_worker_rpc_dict_key_canary_delete_file_parity_and_symlinks(tmp_path: Path):
    from task_factory.validation.blind_rpc import WORKERS_RPC_SCRIPT, sanitize_tool_response_for_model

    # 1. Dict key canary check
    with pytest.raises(RPCSecurityViolation):
        sanitize_tool_response_for_model({"CANARY_KEY_SECRET": "ok"}, forbidden_canaries=["CANARY_KEY_SECRET"])

    # 2. WORKERS_RPC_SCRIPT enforces full _is_allowed_write_path on delete_file too
    ns: Dict[str, Any] = {}
    exec(WORKERS_RPC_SCRIPT, ns)
    assert ns["_is_allowed_write_path"]("src/click/core.py") is True
    assert ns["_is_allowed_write_path"]("src/click/conftest.py") is False
    assert ns["_is_allowed_write_path"]("src/click/test_evil.py") is False
    assert ns["_is_allowed_write_path"]("src/click/evil.pth") is False
    del_resp = ns["handle"]({"method": "delete_file", "params": {"path": "src/click/conftest.py"}})
    assert del_resp["ok"] is False

    # 3. Intermediate symlink component blocking in local repo executor (deterministic across Windows/POSIX)
    repo_root = tmp_path / "repo_exec"
    (repo_root / "src" / "click" / "sub").mkdir(parents=True)
    (repo_root / "src" / "click" / "sub" / "core.py").write_text("x = 1\n", encoding="utf-8")
    exec_fn = make_local_repo_rpc_executor(repo_root)
    orig_is_symlink = Path.is_symlink
    with patch.object(
        Path,
        "is_symlink",
        lambda self: True if self.name == "sub" else orig_is_symlink(self),
    ):
        with pytest.raises(Exception, match="Symlink"):
            exec_fn({"method": "read_file", "params": {"path": "src/click/sub/core.py", "start_line": 1, "end_line": 5}})


def test_audit_bool_exitstatus_rejection_and_missing_target_always_security_violation(tmp_path: Path):
    from task_factory.validation.blind_verifier import evaluate_phase2b_regression_report

    _, task_dir, _ = _make_mini_click_repo_and_task(tmp_path)
    inv = discover_expected_test_targets(task_dir / "tests")

    # bool False in exitstatus must NOT pass `exitstatus == 0`
    spoofed_bool = {
        "session_finished": True,
        "exitstatus": False,
        "collected_nodeids": ["test_feature.py::test_double_basic", "test_feature.py::test_double_zero"],
        "collection_errors": [],
        "node_outcomes": {
            "test_feature.py::test_double_basic": {"setup": "passed", "call": "passed", "teardown": "passed"},
            "test_feature.py::test_double_zero": {"setup": "passed", "call": "passed", "teardown": "passed"},
        },
    }
    assert evaluate_node_report(spoofed_bool, inv, process_exit_code=0)["status"] == "SECURITY_VIOLATION"
    assert evaluate_phase2b_regression_report(
        {"session_finished": True, "exitstatus": False, "collected_nodeids": ["a"], "collection_errors": [], "node_outcomes": {"a": {"setup": "passed", "call": "passed"}}},
        process_exit_code=0,
    )["status"] == "FAILED"

    # Missing target with non-zero exit & no collection error still classified as SECURITY_VIOLATION
    missing_nz = {
        "session_finished": True,
        "exitstatus": 1,
        "collected_nodeids": ["test_feature.py::test_double_basic"],
        "collection_errors": [],
        "node_outcomes": {
            "test_feature.py::test_double_basic": {"setup": "passed", "call": "passed", "teardown": "passed"},
        },
    }
    assert evaluate_node_report(missing_nz, inv, process_exit_code=1)["status"] == "SECURITY_VIOLATION"


def test_audit_docker_digest_pinning_provenance_redaction_and_max_turns(tmp_path: Path):
    from task_factory.validation.blind_reporting import sanitize_public_text

    # 1. Missing pinned digest fails closed when require_image_digest=True
    valid_digest = "sha256:" + "d" * 64

    def _ok_linux_no_digest(args, **kw):
        if args[1:3] == ["info", "--format"]:
            return subprocess.CompletedProcess(args, 0, stdout="linux\n", stderr="")
        if args[1:3] == ["image", "inspect"]:
            return subprocess.CompletedProcess(args, 0, stdout=f"{valid_digest}|65534:65534\n", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    unpinned_runner = DockerG4SandboxRunner(require_git_scrub_probe=False, subproc_run=_ok_linux_no_digest)
    pf_unpinned = unpinned_runner.verify_environment()
    assert pf_unpinned.verified is False
    assert "digest is required" in (pf_unpinned.reason or "")

    # Loads digest cleanly from provenance_path and verifies match
    prov_path = tmp_path / "g4_image_provenance.json"
    prov_path.write_text(json.dumps({"image_id": valid_digest}), encoding="utf-8")
    pinned_runner = DockerG4SandboxRunner(
        provenance_path=prov_path,
        require_git_scrub_probe=False,
        subproc_run=_ok_linux_no_digest,
    )
    assert pinned_runner.verify_environment().verified is True

    # Mismatched digest fails closed
    wrong_runner = DockerG4SandboxRunner(
        expected_image_digest="sha256:" + "e" * 64,
        require_git_scrub_probe=False,
        subproc_run=_ok_linux_no_digest,
    )
    assert wrong_runner.verify_environment().verified is False

    # 2. Sanitizer strips forward-slash & space-containing Windows paths
    dirty_text = r"Crash at C:\Users\vedra\OneDrive\Documents\My Projects\task\file.py and C:/Users/vedra/My Projects/x.py"
    cleaned = sanitize_public_text(dirty_text, redact_values=[r"C:\Users\vedra\OneDrive\Documents\My Projects\task"])
    assert "vedra" not in cleaned
    assert "My Projects" not in cleaned

    # 3. GeminiBlindSolver hitting max_turns without submit returns TIMEOUT (not SUBMITTED)
    looping_provider = MagicMock()
    looping_provider.generate_chat_response.return_value = ProviderResponse(
        content="still working",
        tool_calls=[ToolCall(call_id="c1", action_name="list_files", arguments={"dir": "src"})],
        usage={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    )
    solver = GeminiBlindSolver(provider=looping_provider)
    req = BlindSolveRequest(
        run_id="r_turn", task_id="t1", task_name="click/t1", repo_id="click",
        base_commit="a" * 40, instruction_text="Fix bug.",
        budget=SolveBudget(max_turns=2),
    )
    router = WorkerRPCRouter(repo_id="click", executor=lambda _: {"ok": True, "files": []})
    art = solver.solve(req, router)
    assert art.status == "TIMEOUT"
    assert art.turns_used == 2

    # 4. SafeArchiveExtractor CandidatePatchSecurityError classifies as INTEGRITY_FAILURE (not INFRASTRUCTURE_ERROR)
    intake_dir, task_dir, base_sha = _make_mini_click_repo_and_task(tmp_path)
    manifest = _dummy_manifest(task_dir, base_sha)
    ctx_sec = TaskValidationContext(
        task_dir=task_dir, task_manifest=manifest, intake_dir=intake_dir,
        workspace_root=tmp_path, python_bin=sys.executable,
        options={
            "enable_blind_solver": True,
            "blind_solver": MockBlindSolver(),
            "blind_sandbox_runner": _FakeDockerSandboxDouble(),
        },
    )
    ctx_sec.previous_results = {"G0": _passing_gate("G0"), "G1": _passing_gate("G1"), "G2": _passing_gate("G2")}
    with patch("task_factory.validation.blind_solver.SafeArchiveExtractor.extract_clean_commit", side_effect=CandidatePatchSecurityError("symlink in archive")):
        res_sec = BlindSolverValidationGate().execute(ctx_sec)
    assert res_sec.state == GateState.FAIL
    assert res_sec.failure_classification == FailureClassification.INTEGRITY_FAILURE
    assert res_sec.details["g4_outcome"] == "SECURITY_VIOLATION"


def test_audit_posix_container_rw_permissions_and_ci_dependencies():
    """Verifies POSIX UID 65534 rw chmod (0o644->0o666) does not trip false security alerts while unsafe modes still fail."""
    from task_factory.validation.blind_patch import ManifestEntry

    pre = {
        "pyproject.toml": ManifestEntry("pyproject.toml", "reg", 42, "abc123", 0o644, 1),
        "src/click/core.py": ManifestEntry("src/click/core.py", "reg", 10, "oldhash", 0o644, 1),
        "tests": ManifestEntry("tests", "dir", 0, "", 0o755, 2),
        "tests/test_base.py": ManifestEntry("tests/test_base.py", "reg", 20, "def456", 0o644, 1),
    }

    # 1. Pure container rw widening (0o644->0o666, 0o755->0o777) + allowlisted source change passes
    post_ok = {
        "pyproject.toml": ManifestEntry("pyproject.toml", "reg", 42, "abc123", 0o666, 1),
        "src/click/core.py": ManifestEntry("src/click/core.py", "reg", 15, "newhash", 0o666, 1),
        "tests": ManifestEntry("tests", "dir", 0, "", 0o777, 2),
        "tests/test_base.py": ManifestEntry("tests/test_base.py", "reg", 20, "def456", 0o666, 1),
    }
    mutated = WorkspaceManifestAuditor.audit_post_apply(
        pre, post_ok, repo_id="click", allow_container_rw_modes=True
    )
    assert mutated == ["src/click/core.py"]

    # Default Phase 2 strict mode still flags mode differences unless allow_container_rw_modes=True
    with pytest.raises(CandidatePatchSecurityError):
        WorkspaceManifestAuditor.audit_post_apply(pre, post_ok, repo_id="click", allow_container_rw_modes=False)

    # 2. Adding +x or setuid or changing 1 byte in pyproject.toml still fails even with allow_container_rw_modes=True
    for bad_entry in (
        ManifestEntry("pyproject.toml", "reg", 42, "abc123", 0o777, 1),   # +x bit added
        ManifestEntry("pyproject.toml", "reg", 42, "abc123", 0o4666, 1),  # setuid bit added
        ManifestEntry("pyproject.toml", "reg", 42, "tamper", 0o666, 1),   # content modified
        ManifestEntry("pyproject.toml", "reg", 42, "abc123", 0o444, 1),   # unrelated mode change
    ):
        post_bad = dict(post_ok, **{"pyproject.toml": bad_entry})
        with pytest.raises(CandidatePatchSecurityError):
            WorkspaceManifestAuditor.audit_post_apply(
                pre, post_bad, repo_id="click", allow_container_rw_modes=True
            )

    # 3. Verify CI test dependencies declare google-genai without making runtime dependencies bloat
    import tomllib

    req_ci = Path("requirements-ci.txt").read_text(encoding="utf-8")
    assert "google-genai" in req_ci
    assert "pytest" in req_ci
    assert "PyYAML" in req_ci

    pyproj = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    runtime_deps = pyproj["project"]["dependencies"]
    dev_deps = pyproj["project"]["optional-dependencies"]["dev"]
    assert all("google-genai" not in d for d in runtime_deps)
    assert any("google-genai" in d for d in dev_deps)
    assert any("PyYAML" in d for d in dev_deps)


def test_g4_temp_cleanup_foreign_uid_and_eperm_pass_and_fail_paths(tmp_path: Path, monkeypatch):
    """Covers host temp cleanup with EPERM fd 8, foreign-UID protection, reclaim bounds, and `-I -B`."""
    import errno
    import shutil as _real_shutil
    import stat as _real_stat
    import task_factory.validation.blind_sandbox as bs

    # 0. Simulated POSIX UID check: foreign-UID entry inside temp root is NOT chmodded by host
    fake_root = tmp_path / "g4_uid_probe"
    fake_root.mkdir()
    foreign_dir = fake_root / "__pycache__"
    foreign_dir.mkdir()
    with monkeypatch.context() as mp:
        mp.setattr(bs.os, "getuid", lambda: 1001, raising=False)
        mp.setattr(bs.os, "lstat", lambda p: type("S", (), {"st_uid": 65534, "st_mode": _real_stat.S_IFDIR | 0o755})())
        assert bs._can_host_chmod(foreign_dir, Path(os.path.abspath(fake_root))) is False
        mp.setattr(bs.os, "lstat", lambda p: type("S", (), {"st_uid": 1001, "st_mode": _real_stat.S_IFDIR | 0o755})())
        assert bs._can_host_chmod(foreign_dir, Path(os.path.abspath(fake_root))) is True
        assert bs._can_host_chmod(tmp_path, Path(os.path.abspath(fake_root))) is False

    # 1. Reclaim helper enforces strict ephemeral g4_* temp bounds
    captured_cmds: List[List[str]] = []

    def _mock_docker(args: List[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        captured_cmds.append(list(args))
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    runner = DockerG4SandboxRunner(
        expected_image_digest="sha256:" + "a" * 64,
        require_git_scrub_probe=False,
        subproc_run=_mock_docker,
    )
    with pytest.raises(ValueError, match="Refusing container reclaim"):
        runner.reclaim_container_owned_temp_dir(tmp_path)

    # 2. Foreign-UID entry never triggers host os.chmod (EPERM) and delegates to unprivileged reclaim on pass & fail
    chmod_calls: List[Path] = []
    reclaimed: List[Path] = []
    orig_chmod = os.chmod
    orig_rmtree = _real_shutil.rmtree

    def _spy_chmod(p, mode, *args, **kwargs):
        chmod_calls.append(Path(p))
        return orig_chmod(p, mode, *args, **kwargs)

    monkeypatch.setattr(bs.os, "chmod", _spy_chmod)

    def _create_nested_and_sim_eperm(sim_fail_exc: bool):
        chmod_calls.clear()
        reclaimed.clear()
        temp_seen: List[Path] = []

        def _fake_rmtree(path, *args, **kwargs):
            tp = Path(path)
            if tp not in reclaimed:
                onexc = kwargs.get("onexc")
                # Also exercise foreign-UID non-chmod guard on POSIX and fd=8 EPERM path
                if onexc is not None:
                    onexc(os.unlink, 8, PermissionError(errno.EPERM, "Operation not permitted", 8))
                    return
            return orig_rmtree(path, *args, **kwargs)

        def _reclaim(p: Path) -> None:
            reclaimed.append(p)
            runner.reclaim_container_owned_temp_dir(p)

        monkeypatch.setattr(bs.shutil, "rmtree", _fake_rmtree)
        if sim_fail_exc:
            with pytest.raises(RuntimeError, match="boom"):
                with bs.managed_g4_temp_dir(prefix="g4_test_fail_", container_reclaim=_reclaim) as td:
                    temp_seen.append(td)
                    (td / "nested").mkdir()
                    (td / "nested" / "x.py").write_text("x=1\n", encoding="utf-8")
                    raise RuntimeError("boom")
        else:
            with bs.managed_g4_temp_dir(prefix="g4_test_pass_", container_reclaim=_reclaim) as td:
                temp_seen.append(td)
                (td / "nested").mkdir()
                (td / "nested" / "x.py").write_text("x=1\n", encoding="utf-8")

        assert len(temp_seen) == 1
        assert reclaimed == [temp_seen[0]]
        assert not temp_seen[0].exists()
        assert chmod_calls == []

    _create_nested_and_sim_eperm(sim_fail_exc=False)
    _create_nested_and_sim_eperm(sim_fail_exc=True)

    run_cmds = [c for c in captured_cmds if c[:2] == ["docker", "run"]]
    rm_cmds = [c for c in captured_cmds if c[:2] == ["docker", "rm"]]
    assert len(run_cmds) == 2
    assert len(rm_cmds) == 2
    for c in run_cmds:
        assert "--user" in c and c[c.index("--user") + 1] == "65534:65534"
        assert "--network=none" in c
        assert "--cap-drop=ALL" in c
        assert "--security-opt=no-new-privileges:true" in c

    # 3. Verify `python -I -B` executing PYTEST_NODE_DRIVER_SCRIPT writes zero __pycache__ inside repo
    monkeypatch.setattr(bs.shutil, "rmtree", orig_rmtree)
    repo_dir = tmp_path / "mini_repo"
    (repo_dir / "src" / "click").mkdir(parents=True)
    (repo_dir / "src" / "click" / "__init__.py").write_text("VAL = 7\n", encoding="utf-8")
    tests_dir = tmp_path / "priv_tests"
    tests_dir.mkdir()
    (tests_dir / "test_sample.py").write_text("import click\ndef test_val(): assert click.VAL == 7\n", encoding="utf-8")
    drv = tmp_path / "pytest_node_driver.py"
    drv.write_text(PYTEST_NODE_DRIVER_SCRIPT, encoding="utf-8")
    out_report = tmp_path / "out" / "node_report.json"

    proc = subprocess.run(
        [
            sys.executable, "-I", "-B", str(drv), str(out_report),
            f"--rootdir={repo_dir}", "-o", f"cache_dir={tmp_path / 'pt_cache'}", "-q", str(tests_dir / "test_sample.py"),
        ],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert out_report.is_file()
    assert not list(repo_dir.rglob("__pycache__"))
    assert not (repo_dir / ".pytest_cache").exists()
