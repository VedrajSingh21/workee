"""
Reproducible, fail-closed Linux Docker certification harness for G4 Blind Solver.

Design invariants:
- Explicitly separates offline mocked unit verification from authoritative LIVE_DOCKER certification.
- Never reports PASS when Docker CLI/daemon is missing, non-Linux, unpinned, or mocked.
- Verifies /repo/.git scrub, UID 65534:65534 execution, host mount permissions,
  kernel EROFS /verifier_tests:ro enforcement, --network=none isolation,
  independent Phase 2A/2B containers, timeout cleanup, and clean public/private reporting.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from task_factory.git import run_git

from .blind_reporting import sanitize_public_text, write_g4_private_evidence_atomic
from .blind_sandbox import (
    DEFAULT_G4_IMAGE_REF,
    ContainerTestExecutionResult,
    DockerG4SandboxRunner,
    DockerPreFlightStatus,
    _ensure_container_tree_permissions,
    managed_g4_temp_dir,
)
from .blind_solver import HostBlindSolverOrchestrator, MockBlindSolver
from .blind_solver_models import BlindSolveRequest
from .gates.base import TaskValidationContext
from .models import GateState, TaskPackageManifest
from .serialization import serialize_json_deterministic

_SHA256_DIGEST_RE = re.compile(r"^sha256:[0-9a-fA-F]{64}$")

REQUIRED_CERTIFICATION_CHECKS: Tuple[str, ...] = (
    "docker_cli_available",
    "docker_daemon_linux",
    "image_provenance_and_digest",
    "git_scrub",
    "container_uid_65534",
    "mount_permissions",
    "verifier_tests_readonly",
    "network_isolation",
    "phase2a_phase2b_separation",
    "timeout_forced_cleanup",
    "live_execution_authenticity",
)


class CertificationStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"
    NOT_RUN = "NOT_RUN"


@dataclass(frozen=True)
class CertificationCheckResult:
    name: str
    status: CertificationStatus
    duration_seconds: float
    summary: str
    command: str = ""
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status.value,
            "duration_seconds": round(self.duration_seconds, 3),
            "summary": self.summary,
            "command": self.command,
            "details": self.details,
        }


@dataclass(frozen=True)
class G4CertificationReport:
    cert_run_id: str
    timestamp_utc: str
    status: CertificationStatus
    live_certification_verified: bool
    execution_mode: str  # "LIVE_DOCKER" or "MOCKED_TEST"
    platform: str
    docker_version: str
    docker_os_type: str
    image_ref: str
    image_digest: Optional[str]
    base_image_digest: Optional[str]
    dockerfile_sha256: Optional[str]
    executed_commands: List[str]
    checks: Dict[str, CertificationCheckResult]
    failure_diagnostics: List[str]
    private_evidence_ref: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cert_run_id": self.cert_run_id,
            "timestamp_utc": self.timestamp_utc,
            "status": self.status.value,
            "live_certification_verified": self.live_certification_verified,
            "execution_mode": self.execution_mode,
            "platform": self.platform,
            "docker_version": self.docker_version,
            "docker_os_type": self.docker_os_type,
            "image_ref": self.image_ref,
            "image_digest": self.image_digest,
            "base_image_digest": self.base_image_digest,
            "dockerfile_sha256": self.dockerfile_sha256,
            "executed_commands": self.executed_commands,
            "checks": {k: v.to_dict() for k, v in self.checks.items()},
            "failure_diagnostics": self.failure_diagnostics,
            "private_evidence_ref": self.private_evidence_ref,
        }


def validate_certification_report_completeness(report_dict: Dict[str, Any]) -> List[str]:
    """
    Independently validates a G4 certification JSON report for completeness & authenticity.
    Returns list of integrity violations (empty iff authoritative PASS is valid).
    """
    errors: List[str] = []
    status = report_dict.get("status")
    exec_mode = report_dict.get("execution_mode")
    live_verified = report_dict.get("live_certification_verified")
    checks = report_dict.get("checks") or {}

    for req_name in REQUIRED_CERTIFICATION_CHECKS:
        rec = checks.get(req_name)
        if not isinstance(rec, dict):
            errors.append(f"Missing required certification check: {req_name}")
            continue
        if rec.get("status") != CertificationStatus.PASS.value:
            errors.append(f"Check '{req_name}' did not pass (status={rec.get('status')}).")

    if exec_mode != "LIVE_DOCKER":
        errors.append(f"execution_mode must be 'LIVE_DOCKER' for certification, got {exec_mode!r}.")
    if live_verified is not True:
        errors.append("live_certification_verified must be True for authoritative PASS.")
    if status != CertificationStatus.PASS.value:
        errors.append(f"Overall status is {status!r}, not 'PASS'.")
    if not report_dict.get("image_digest") or not _SHA256_DIGEST_RE.match(str(report_dict.get("image_digest"))):
        errors.append("Missing or invalid pinned sha256 image_digest.")
    return errors


def _format_cmd_redacted(args: List[str], redact_values: List[str]) -> str:
    joined = " ".join(str(a) for a in args)
    return sanitize_public_text(joined, redact_values=redact_values, max_chars=400)


def _create_mini_click_cert_fixture(root: Path) -> Tuple[Path, Path, str]:
    """Creates a minimal temporary Click repository & task with private canaries for live Phase 1/2A/2B verification."""
    intake_dir = root / "intake" / "click"
    (intake_dir / "src" / "click").mkdir(parents=True)
    (intake_dir / "tests").mkdir(parents=True)
    (intake_dir / "pyproject.toml").write_text("[project]\nname='click'\nversion='0.0.1'\n", encoding="utf-8")
    (intake_dir / "src" / "click" / "__init__.py").write_text("from .core import baseline_fn\n", encoding="utf-8")
    (intake_dir / "src" / "click" / "core.py").write_text(
        "def baseline_fn(x: int) -> int:\n    return x + 1\n", encoding="utf-8"
    )
    (intake_dir / "tests" / "test_baseline_cert.py").write_text(
        "from click.core import baseline_fn\n\ndef test_base():\n    assert baseline_fn(2) == 3\n",
        encoding="utf-8",
    )
    (intake_dir / ".gitignore").write_text("__pycache__/\n*.pyc\n.pytest_cache/\n", encoding="utf-8")

    run_git(["init", "-b", "main"], cwd=intake_dir)
    run_git(["config", "user.email", "cert@example.com"], cwd=intake_dir)
    run_git(["config", "user.name", "G4 Cert"], cwd=intake_dir)
    run_git(["add", "."], cwd=intake_dir)
    run_git(["commit", "-m", "cert baseline"], cwd=intake_dir)
    base_sha = run_git(["rev-parse", "HEAD"], cwd=intake_dir).stdout.strip()

    task_dir = root / "tasks" / "click_cert_probe"
    (task_dir / "solution").mkdir(parents=True)
    (task_dir / "tests").mkdir(parents=True)
    (task_dir / "instruction.md").write_text(
        "Add `cert_fn(v: int) -> int` in `src/click/core.py` returning `v * 3`.\n",
        encoding="utf-8",
    )
    (task_dir / "solution" / "implementation.patch").write_text(
        "# CERT_REF_CANARY_9911\n--- a/src/click/core.py\n+++ b/src/click/core.py\n@@ -1,2 +1,5 @@\n def baseline_fn(x: int) -> int:\n     return x + 1\n+\n+def cert_fn(v: int) -> int:\n+    return v * 3\n",
        encoding="utf-8",
    )
    (task_dir / "tests" / "test_cert_feature.py").write_text(
        "# CERT_PRIVATE_TEST_CANARY_8822\nimport click.core\n\ndef test_cert_fn():\n    assert click.core.cert_fn(4) == 12\n",
        encoding="utf-8",
    )
    return intake_dir, task_dir, base_sha


class _TrackingSandboxWrapper(DockerG4SandboxRunner):
    """Wraps DockerG4SandboxRunner during certification to assert distinct Phase 2A and 2B execution & workspace separation."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.phase2a_dirs: List[Path] = []
        self.phase2b_dirs: List[Path] = []
        self.phase2a_containers: List[str] = []
        self.phase2b_containers: List[str] = []
        self.phase2b_saw_verifier_tests = False

    def build_docker_run_args(self, **kwargs: Any) -> List[str]:
        args = super().build_docker_run_args(**kwargs)
        if kwargs.get("mode") == "phase2b" and any(":/verifier_tests" in a for a in args):
            self.phase2b_saw_verifier_tests = True
        return args

    def run_phase2a_feature_tests(self, **kwargs: Any) -> ContainerTestExecutionResult:
        self.phase2a_dirs.append(Path(kwargs["verify_ws_dir"]))
        res = super().run_phase2a_feature_tests(**kwargs)
        self.phase2a_containers.append(res.container_name)
        return res

    def run_phase2b_regression_tests(self, **kwargs: Any) -> ContainerTestExecutionResult:
        verify_ws = Path(kwargs["verify_ws_dir"])
        self.phase2b_dirs.append(verify_ws)
        # Plant a Phase 2A marker only if dirs collided
        if self.phase2a_dirs and verify_ws.resolve() == self.phase2a_dirs[-1].resolve():
            self.phase2b_saw_verifier_tests = True
        res = super().run_phase2b_regression_tests(**kwargs)
        self.phase2b_containers.append(res.container_name)
        return res


class G4CertificationHarness:
    """Executes all required live Linux Docker runtime certification checks fail-closed."""

    def __init__(
        self,
        *,
        workspace_root: Path = Path("workspace"),
        intake_dir: Optional[Path] = None,
        dockerfile_path: Path = Path("docker/g4/Dockerfile.g4"),
        image_ref: str = DEFAULT_G4_IMAGE_REF,
        expected_image_digest: Optional[str] = None,
        base_image_digest: Optional[str] = None,
        provenance_path: Optional[Path] = None,
        build_image: bool = False,
        base_commit: str = "934813e4d421071a1b3db3973c02fe2721359a6e",
        docker_bin: str = "docker",
        subproc_run: Optional[Callable[..., subprocess.CompletedProcess[str]]] = None,
    ) -> None:
        self.workspace_root = workspace_root.resolve()
        self.intake_dir = (intake_dir or (self.workspace_root / "intake" / "click")).resolve()
        self.dockerfile_path = dockerfile_path.resolve()
        self.image_ref = image_ref
        self.expected_image_digest = expected_image_digest
        self.base_image_digest = base_image_digest
        self.provenance_path = (
            provenance_path.resolve()
            if provenance_path is not None
            else (self.workspace_root / "validation" / "g4_image_provenance.json").resolve()
        )
        self.build_image = build_image
        self.base_commit = base_commit
        self.docker_bin = docker_bin
        self._is_mocked = subproc_run is not None
        self._execution_mode = "MOCKED_TEST" if self._is_mocked else "LIVE_DOCKER"
        self._run = subproc_run or subprocess.run

    def _exec(
        self,
        args: List[str],
        *,
        timeout: float = 30.0,
        executed_commands: List[str],
        redact_values: List[str],
    ) -> subprocess.CompletedProcess[str]:
        executed_commands.append(_format_cmd_redacted(args, redact_values))
        return self._run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )

    def run(self) -> Tuple[G4CertificationReport, Dict[str, Any]]:
        cert_run_id = f"g4cert_{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        ts_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        redact_values = [
            str(self.workspace_root),
            str(self.intake_dir),
            os.environ.get("GEMINI_API_KEY", ""),
            os.environ.get("GOOGLE_API_KEY", ""),
        ]
        executed_commands: List[str] = []
        checks: Dict[str, CertificationCheckResult] = {
            name: CertificationCheckResult(
                name=name,
                status=CertificationStatus.NOT_RUN,
                duration_seconds=0.0,
                summary="Not executed due to prior blocker or failure.",
            )
            for name in REQUIRED_CERTIFICATION_CHECKS
        }
        failure_diagnostics: List[str] = []
        raw_private_traces: Dict[str, Any] = {"cert_run_id": cert_run_id, "traces": {}}

        docker_version = "unavailable"
        docker_os_type = "unavailable"
        image_digest: Optional[str] = self.expected_image_digest
        base_image_digest: Optional[str] = self.base_image_digest
        dockerfile_sha256: Optional[str] = None

        def _finalize(overall_status: CertificationStatus) -> Tuple[G4CertificationReport, Dict[str, Any]]:
            # Structural safeguard: partial execution or mocked execution can NEVER claim PASS
            computed_status = overall_status
            if self._is_mocked and computed_status == CertificationStatus.PASS:
                computed_status = CertificationStatus.BLOCKED
            if computed_status == CertificationStatus.PASS:
                for req_name in REQUIRED_CERTIFICATION_CHECKS:
                    if checks[req_name].status != CertificationStatus.PASS:
                        computed_status = CertificationStatus.FAIL
                        failure_diagnostics.append(f"Incomplete certification: '{req_name}' state is {checks[req_name].status.value}.")
            live_verified = (
                computed_status == CertificationStatus.PASS
                and self._execution_mode == "LIVE_DOCKER"
                and all(checks[k].status == CertificationStatus.PASS for k in REQUIRED_CERTIFICATION_CHECKS)
            )
            sanitized_diags = [
                sanitize_public_text(d, redact_values=redact_values, max_chars=400)
                for d in failure_diagnostics
            ]
            report = G4CertificationReport(
                cert_run_id=cert_run_id,
                timestamp_utc=ts_utc,
                status=computed_status,
                live_certification_verified=live_verified,
                execution_mode=self._execution_mode,
                platform=platform.platform(),
                docker_version=docker_version,
                docker_os_type=docker_os_type,
                image_ref=self.image_ref,
                image_digest=image_digest,
                base_image_digest=base_image_digest,
                dockerfile_sha256=dockerfile_sha256,
                executed_commands=executed_commands,
                checks=checks,
                failure_diagnostics=sanitized_diags,
            )
            return report, raw_private_traces

        # 1. docker_cli_available
        t0 = time.monotonic()
        if not self._is_mocked and not shutil.which(self.docker_bin):
            msg = f"Docker CLI binary '{self.docker_bin}' not found on host PATH."
            checks["docker_cli_available"] = CertificationCheckResult(
                name="docker_cli_available", status=CertificationStatus.BLOCKED,
                duration_seconds=time.monotonic() - t0, summary=msg,
            )
            failure_diagnostics.append(msg)
            return _finalize(CertificationStatus.BLOCKED)

        try:
            ver_proc = self._exec([self.docker_bin, "--version"], executed_commands=executed_commands, redact_values=redact_values)
            if ver_proc.returncode != 0:
                raise RuntimeError((ver_proc.stderr or ver_proc.stdout).strip() or "non-zero exit")
            docker_version = (ver_proc.stdout or "").strip() or "unknown"
            checks["docker_cli_available"] = CertificationCheckResult(
                name="docker_cli_available", status=CertificationStatus.PASS,
                duration_seconds=time.monotonic() - t0, summary=f"Docker CLI detected: {docker_version}",
                command=f"{self.docker_bin} --version",
            )
        except Exception as exc:
            msg = f"Docker CLI check failed: {exc}"
            checks["docker_cli_available"] = CertificationCheckResult(
                name="docker_cli_available", status=CertificationStatus.BLOCKED,
                duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values),
            )
            failure_diagnostics.append(msg)
            return _finalize(CertificationStatus.BLOCKED)

        # 2. docker_daemon_linux
        t0 = time.monotonic()
        try:
            info_proc = self._exec(
                [self.docker_bin, "info", "--format", "{{.OSType}}|{{.ServerVersion}}"],
                executed_commands=executed_commands,
                redact_values=redact_values,
            )
            if info_proc.returncode != 0:
                msg = f"Docker daemon unreachable: {(info_proc.stderr or info_proc.stdout).strip()}"
                checks["docker_daemon_linux"] = CertificationCheckResult(
                    name="docker_daemon_linux", status=CertificationStatus.BLOCKED,
                    duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values),
                    command=f"{self.docker_bin} info --format {{{{.OSType}}}}|{{{{.ServerVersion}}}}",
                )
                failure_diagnostics.append(msg)
                return _finalize(CertificationStatus.BLOCKED)
            raw_info = (info_proc.stdout or "").strip()
            os_part, _, ver_part = raw_info.partition("|")
            docker_os_type = os_part.strip().lower() or "unknown"
            if docker_os_type != "linux":
                msg = f"Linux Docker containers required; daemon reports OSType={docker_os_type!r}."
                checks["docker_daemon_linux"] = CertificationCheckResult(
                    name="docker_daemon_linux", status=CertificationStatus.BLOCKED,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
                return _finalize(CertificationStatus.BLOCKED)
            checks["docker_daemon_linux"] = CertificationCheckResult(
                name="docker_daemon_linux", status=CertificationStatus.PASS,
                duration_seconds=time.monotonic() - t0,
                summary=f"Linux Docker daemon healthy (server={ver_part.strip() or 'unknown'}).",
                command=f"{self.docker_bin} info --format {{{{.OSType}}}}|{{{{.ServerVersion}}}}",
            )
        except Exception as exc:
            msg = f"Docker daemon probe crashed: {exc}"
            checks["docker_daemon_linux"] = CertificationCheckResult(
                name="docker_daemon_linux", status=CertificationStatus.BLOCKED,
                duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values),
            )
            failure_diagnostics.append(msg)
            return _finalize(CertificationStatus.BLOCKED)

        # 3. image_provenance_and_digest
        t0 = time.monotonic()
        if not self.dockerfile_path.is_file():
            msg = f"Approved G4 Dockerfile missing: {self.dockerfile_path.name}"
            checks["image_provenance_and_digest"] = CertificationCheckResult(
                name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                duration_seconds=time.monotonic() - t0, summary=msg,
            )
            failure_diagnostics.append(msg)
            return _finalize(CertificationStatus.FAIL)

        dockerfile_sha256 = hashlib.sha256(self.dockerfile_path.read_bytes()).hexdigest()

        if self.build_image:
            if not base_image_digest or not _SHA256_DIGEST_RE.match(base_image_digest.strip()):
                msg = "Building G4 image requires explicit pinned --base-image-digest sha256:<64hex>."
                checks["image_provenance_and_digest"] = CertificationCheckResult(
                    name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
                return _finalize(CertificationStatus.FAIL)
            if not self.intake_dir.is_dir():
                msg = (
                    f"Intake repository directory not found at '{self.intake_dir.name}'. "
                    "Run 'repomind intake --repo click' before --build-image."
                )
                checks["image_provenance_and_digest"] = CertificationCheckResult(
                    name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
                return _finalize(CertificationStatus.FAIL)
            try:
                from .g4_image import build_g4_image

                manifest = build_g4_image(
                    intake_dir=self.intake_dir,
                    base_commit=self.base_commit,
                    base_image_digest=base_image_digest.strip(),
                    image_tag=self.image_ref,
                    dockerfile_path=self.dockerfile_path,
                    provenance_output=self.provenance_path,
                    subproc_run=self._run,
                )
                built_digest = str(manifest["image_id"])
                if self.expected_image_digest and built_digest != self.expected_image_digest:
                    raise ValueError(
                        f"Built image digest '{built_digest}' mismatches --expected-image-digest '{self.expected_image_digest}'."
                    )
                image_digest = built_digest
                executed_commands.append(f"build_g4_image --tag {self.image_ref} --base-image-digest {base_image_digest.strip()}")
            except Exception as exc:
                msg = f"Dedicated G4 image build failed: {exc}"
                checks["image_provenance_and_digest"] = CertificationCheckResult(
                    name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values),
                )
                failure_diagnostics.append(msg)
                return _finalize(CertificationStatus.FAIL)

        # Verify provenance JSON when present or inspect explicit digest
        if self.provenance_path.is_file():
            try:
                prov_data = json.loads(self.provenance_path.read_text(encoding="utf-8"))
            except Exception as exc:
                msg = f"Corrupt G4 image provenance JSON: {exc}"
                checks["image_provenance_and_digest"] = CertificationCheckResult(
                    name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
                return _finalize(CertificationStatus.FAIL)

            prov_df_hash = prov_data.get("dockerfile_sha256")
            if prov_df_hash != dockerfile_sha256:
                msg = "G4 provenance dockerfile_sha256 does not match approved docker/g4/Dockerfile.g4."
                checks["image_provenance_and_digest"] = CertificationCheckResult(
                    name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
                return _finalize(CertificationStatus.FAIL)

            prov_base_digest = prov_data.get("base_image_digest")
            if not isinstance(prov_base_digest, str) or not _SHA256_DIGEST_RE.match(prov_base_digest):
                msg = "G4 provenance base_image_digest is missing or invalid."
                checks["image_provenance_and_digest"] = CertificationCheckResult(
                    name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
                return _finalize(CertificationStatus.FAIL)
            base_image_digest = prov_base_digest

            prov_img_id = prov_data.get("image_id")
            if not isinstance(prov_img_id, str) or not _SHA256_DIGEST_RE.match(prov_img_id):
                msg = "G4 provenance image_id is missing or invalid."
                checks["image_provenance_and_digest"] = CertificationCheckResult(
                    name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
                return _finalize(CertificationStatus.FAIL)
            if image_digest and image_digest != prov_img_id:
                msg = "Expected image digest mismatches provenance manifest image_id."
                checks["image_provenance_and_digest"] = CertificationCheckResult(
                    name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
                return _finalize(CertificationStatus.FAIL)
            image_digest = prov_img_id

        if not image_digest or not _SHA256_DIGEST_RE.match(image_digest):
            msg = "Missing or unpinned G4 sha256 image digest; pass --expected-image-digest or provenance JSON."
            checks["image_provenance_and_digest"] = CertificationCheckResult(
                name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                duration_seconds=time.monotonic() - t0, summary=msg,
            )
            failure_diagnostics.append(msg)
            return _finalize(CertificationStatus.FAIL)

        runner = _TrackingSandboxWrapper(
            image_ref=self.image_ref,
            expected_image_digest=image_digest,
            provenance_path=self.provenance_path if self.provenance_path.is_file() else None,
            require_image_digest=True,
            docker_bin=self.docker_bin,
            require_git_scrub_probe=False,
            subproc_run=self._run,
        )
        preflight: DockerPreFlightStatus = runner.verify_environment()
        if not preflight.verified:
            msg = preflight.reason or "G4 image inspect / digest verification failed."
            checks["image_provenance_and_digest"] = CertificationCheckResult(
                name="image_provenance_and_digest", status=CertificationStatus.FAIL,
                duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values),
            )
            failure_diagnostics.append(msg)
            return _finalize(CertificationStatus.FAIL)

        checks["image_provenance_and_digest"] = CertificationCheckResult(
            name="image_provenance_and_digest", status=CertificationStatus.PASS,
            duration_seconds=time.monotonic() - t0,
            summary=f"Verified pinned G4 image digest ({image_digest[:23]}...) and UID {preflight.container_user}.",
        )

        # Helper to run isolated one-shot probe containers with unconditional rm -f cleanup
        def _run_probe(probe_tag: str, mode: str, *, cmd_args: Tuple[str, ...], repo_dir: Optional[Path] = None, private_tests_dir: Optional[Path] = None, driver_dir: Optional[Path] = None, out_dir: Optional[Path] = None, timeout: float = 20.0) -> subprocess.CompletedProcess[str]:
            cname = f"g4_{cert_run_id}_{probe_tag}_{uuid.uuid4().hex[:6]}"
            docker_cmd = runner.build_docker_run_args(
                container_name=cname,
                mode=mode,
                repo_dir=repo_dir,
                private_tests_dir=private_tests_dir,
                driver_dir=driver_dir,
                out_dir=out_dir,
                detached=False,
                command_args=cmd_args,
            )
            try:
                return self._exec(docker_cmd, timeout=timeout, executed_commands=executed_commands, redact_values=redact_values)
            finally:
                runner.cleanup_container(cname)

        # 4. git_scrub
        t0 = time.monotonic()
        try:
            git_proc = _run_probe(
                "gitscrub", "probe",
                cmd_args=("python", "-I", "-c", "import pathlib, sys; sys.exit(1 if pathlib.Path('/repo/.git').exists() else 0)"),
            )
            if git_proc.returncode != 0:
                msg = "/repo/.git metadata detected inside G4 container image."
                checks["git_scrub"] = CertificationCheckResult(
                    name="git_scrub", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
            else:
                checks["git_scrub"] = CertificationCheckResult(
                    name="git_scrub", status=CertificationStatus.PASS,
                    duration_seconds=time.monotonic() - t0, summary="Confirmed /repo/.git is absent in G4 image.",
                )
        except Exception as exc:
            msg = f"git_scrub check failed: {exc}"
            checks["git_scrub"] = CertificationCheckResult(name="git_scrub", status=CertificationStatus.FAIL, duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values))
            failure_diagnostics.append(msg)

        # 5. container_uid_65534
        t0 = time.monotonic()
        try:
            uid_proc = _run_probe(
                "uid", "probe",
                cmd_args=("python", "-I", "-c", "import os, sys; uid, gid = os.getuid(), os.getgid(); print(f'{uid}:{gid}'); sys.exit(0 if (uid == 65534 and gid == 65534) else 1)"),
            )
            if uid_proc.returncode != 0 or "65534:65534" not in (uid_proc.stdout or ""):
                msg = f"Container executed with unexpected UID/GID (code={uid_proc.returncode}, out={(uid_proc.stdout or '').strip()!r})."
                checks["container_uid_65534"] = CertificationCheckResult(
                    name="container_uid_65534", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values),
                )
                failure_diagnostics.append(msg)
            else:
                checks["container_uid_65534"] = CertificationCheckResult(
                    name="container_uid_65534", status=CertificationStatus.PASS,
                    duration_seconds=time.monotonic() - t0, summary="Verified runtime UID:GID is unprivileged 65534:65534.",
                )
        except Exception as exc:
            msg = f"container_uid_65534 check failed: {exc}"
            checks["container_uid_65534"] = CertificationCheckResult(name="container_uid_65534", status=CertificationStatus.FAIL, duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values))
            failure_diagnostics.append(msg)

        # 6. mount_permissions & 7. verifier_tests_readonly
        with managed_g4_temp_dir(
            prefix="g4_cert_mounts_",
            container_reclaim=runner.reclaim_container_owned_temp_dir,
        ) as mt_root:
            repo_d = mt_root / "repo"
            tests_d = mt_root / "tests"
            drv_d = mt_root / "drv"
            out_d = mt_root / "out"
            for d in (repo_d, tests_d, drv_d, out_d):
                d.mkdir()
            (repo_d / "probe_repo.py").write_text("VAL = 1\n", encoding="utf-8")
            (tests_d / "probe_ro.py").write_text("assert True\n", encoding="utf-8")
            (drv_d / "drv.py").write_text("OK = True\n", encoding="utf-8")
            _ensure_container_tree_permissions(mt_root, writable=False)
            _ensure_container_tree_permissions(repo_d, writable=True)
            _ensure_container_tree_permissions(tests_d, writable=False)
            _ensure_container_tree_permissions(drv_d, writable=False)
            _ensure_container_tree_permissions(out_d, writable=True)

            # 6. mount_permissions
            t0 = time.monotonic()
            try:
                m_proc = _run_probe(
                    "mounts", "phase2a",
                    repo_dir=repo_d, private_tests_dir=tests_d, driver_dir=drv_d, out_dir=out_d,
                    cmd_args=(
                        "python", "-I", "-c",
                        (
                            "import json, pathlib; "
                            "assert pathlib.Path('/repo/probe_repo.py').read_text(); "
                            "assert pathlib.Path('/verifier_tests/probe_ro.py').read_text(); "
                            "assert pathlib.Path('/verifier_driver/drv.py').read_text(); "
                            "pathlib.Path('/verifier_out/mount_probe.json').write_text(json.dumps({'ok': True}))"
                        ),
                    ),
                )
                probe_out_exists = (out_d / "mount_probe.json").is_file()
                if m_proc.returncode != 0 or (not self._is_mocked and not probe_out_exists):
                    msg = f"Mount permissions probe failed (code={m_proc.returncode}, out_written={probe_out_exists})."
                    checks["mount_permissions"] = CertificationCheckResult(
                        name="mount_permissions", status=CertificationStatus.FAIL,
                        duration_seconds=time.monotonic() - t0, summary=msg,
                    )
                    failure_diagnostics.append(msg)
                else:
                    checks["mount_permissions"] = CertificationCheckResult(
                        name="mount_permissions", status=CertificationStatus.PASS,
                        duration_seconds=time.monotonic() - t0, summary="UID 65534 read /repo, /verifier_tests, /verifier_driver and wrote /verifier_out cleanly.",
                    )
            except Exception as exc:
                msg = f"mount_permissions check failed: {exc}"
                checks["mount_permissions"] = CertificationCheckResult(name="mount_permissions", status=CertificationStatus.FAIL, duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values))
                failure_diagnostics.append(msg)

            # 7. verifier_tests_readonly
            t0 = time.monotonic()
            try:
                ro_proc = _run_probe(
                    "rocheck", "phase2a",
                    repo_dir=repo_d, private_tests_dir=tests_d, driver_dir=drv_d, out_dir=out_d,
                    cmd_args=(
                        "python", "-I", "-c",
                        (
                            "import os, sys; "
                            "blocked = 0\n"
                            "for fn in ("
                            "lambda: open('/verifier_tests/probe_ro.py', 'w'), "
                            "lambda: os.unlink('/verifier_tests/probe_ro.py'), "
                            "lambda: open('/verifier_tests/new_ro.py', 'w')"
                            "):\n"
                            "    try:\n        fn()\n    except OSError:\n        blocked += 1\n"
                            "sys.exit(0 if blocked == 3 else 1)"
                        ),
                    ),
                )
                if ro_proc.returncode != 0:
                    msg = "/verifier_tests mount was writable or allowed unlink/creation inside container!"
                    checks["verifier_tests_readonly"] = CertificationCheckResult(
                        name="verifier_tests_readonly", status=CertificationStatus.FAIL,
                        duration_seconds=time.monotonic() - t0, summary=msg,
                    )
                    failure_diagnostics.append(msg)
                else:
                    checks["verifier_tests_readonly"] = CertificationCheckResult(
                        name="verifier_tests_readonly", status=CertificationStatus.PASS,
                        duration_seconds=time.monotonic() - t0, summary="Kernel/container enforced read-only EROFS on /verifier_tests (write, unlink, create blocked).",
                    )
            except Exception as exc:
                msg = f"verifier_tests_readonly check failed: {exc}"
                checks["verifier_tests_readonly"] = CertificationCheckResult(name="verifier_tests_readonly", status=CertificationStatus.FAIL, duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values))
                failure_diagnostics.append(msg)

        # 8. network_isolation
        t0 = time.monotonic()
        try:
            net_proc = _run_probe(
                "netnone", "probe",
                cmd_args=(
                    "python", "-I", "-c",
                    (
                        "import socket, sys\n"
                        "try:\n"
                        "    s = socket.create_connection(('1.1.1.1', 53), timeout=2.0)\n"
                        "    s.close()\n"
                        "    sys.exit(1)\n"
                        "except OSError:\n"
                        "    sys.exit(0)"
                    ),
                ),
            )
            if net_proc.returncode != 0:
                msg = "Network isolation failed inside --network=none container (outbound TCP succeeded)."
                checks["network_isolation"] = CertificationCheckResult(
                    name="network_isolation", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
            else:
                checks["network_isolation"] = CertificationCheckResult(
                    name="network_isolation", status=CertificationStatus.PASS,
                    duration_seconds=time.monotonic() - t0, summary="Confirmed outbound network egress blocked under --network=none.",
                )
        except Exception as exc:
            msg = f"network_isolation check failed: {exc}"
            checks["network_isolation"] = CertificationCheckResult(name="network_isolation", status=CertificationStatus.FAIL, duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values))
            failure_diagnostics.append(msg)

        # 9. phase2a_phase2b_separation
        t0 = time.monotonic()
        try:
            with managed_g4_temp_dir(
                prefix="g4_cert_e2e_",
                container_reclaim=runner.reclaim_container_owned_temp_dir,
            ) as e2e_root:
                mini_intake, mini_task, mini_sha = _create_mini_click_cert_fixture(e2e_root)
                manifest = TaskPackageManifest(
                    task_id=mini_task.name,
                    task_dir=str(mini_task),
                    task_name="click/cert-probe",
                    schema_version="1.4",
                    base_commit=mini_sha,
                    package_hash="cert_pkg",
                    patch_hash="cert_patch",
                    test_hash="cert_test",
                    instruction_word_count=12,
                    test_count=1,
                    per_file_test_counts={"test_cert_feature.py": 1},
                )

                def _cert_solver(req: BlindSolveRequest, rpc: Any) -> str:
                    files = rpc.call("list_files", {"dir": "."})
                    assert "test_cert_feature" not in json.dumps(files)
                    rpc.call(
                        "write_file",
                        {
                            "path": "src/click/core.py",
                            "content": "def baseline_fn(x: int) -> int:\n    return x + 1\n\ndef cert_fn(v: int) -> int:\n    return v * 3\n",
                        },
                    )
                    rpc.call("submit", {"summary": "cert solved"})
                    return "ok"

                ctx = TaskValidationContext(
                    task_dir=mini_task,
                    task_manifest=manifest,
                    intake_dir=mini_intake,
                    workspace_root=e2e_root,
                    python_bin="python",
                    options={
                        "enable_blind_solver": True,
                        "g4_run_id": cert_run_id,
                        "g4_forbidden_canaries": ["CERT_REF_CANARY_9911", "CERT_PRIVATE_TEST_CANARY_8822"],
                    },
                )
                orch = HostBlindSolverOrchestrator(
                    solver_backend=MockBlindSolver(_cert_solver),
                    sandbox_runner=runner,
                )
                gate_res = orch.evaluate(ctx)
                raw_private_traces["traces"]["phase2a_phase2b_gate"] = gate_res.to_dict()
                sep_ok = (
                    gate_res.state == GateState.PASS
                    and gate_res.metrics.get("reward") == 1.0
                    and len(runner.phase2a_dirs) == 1
                    and len(runner.phase2b_dirs) == 1
                    and runner.phase2a_dirs[0] != runner.phase2b_dirs[0]
                    and not runner.phase2b_saw_verifier_tests
                    and len(runner.phase2a_containers) == 1
                    and len(runner.phase2b_containers) == 1
                    and runner.phase2a_containers[0] != runner.phase2b_containers[0]
                )
                if not sep_ok:
                    msg = (
                        f"Phase 2A/2B verification or container/workspace separation failed "
                        f"(gate_state={gate_res.state.value}, err={gate_res.failure_message})."
                    )
                    checks["phase2a_phase2b_separation"] = CertificationCheckResult(
                        name="phase2a_phase2b_separation", status=CertificationStatus.FAIL,
                        duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values),
                    )
                    failure_diagnostics.append(msg)
                else:
                    checks["phase2a_phase2b_separation"] = CertificationCheckResult(
                        name="phase2a_phase2b_separation", status=CertificationStatus.PASS,
                        duration_seconds=time.monotonic() - t0,
                        summary="Verified independent Phase 1 -> Phase 2A (/verifier_tests:ro) -> clean Phase 2B containers.",
                    )
        except Exception as exc:
            msg = f"phase2a_phase2b_separation crashed: {exc}"
            checks["phase2a_phase2b_separation"] = CertificationCheckResult(name="phase2a_phase2b_separation", status=CertificationStatus.FAIL, duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values))
            failure_diagnostics.append(msg)

        # 10. timeout_forced_cleanup
        t0 = time.monotonic()
        timeout_cname = f"g4_{cert_run_id}_timeout_{uuid.uuid4().hex[:6]}"
        timed_out_seen = False
        try:
            hang_cmd = runner.build_docker_run_args(
                container_name=timeout_cname,
                mode="probe",
                repo_dir=None,
                command_args=("python", "-I", "-c", "import time; time.sleep(120)"),
            )
            try:
                self._exec(hang_cmd, timeout=2.0, executed_commands=executed_commands, redact_values=redact_values)
            except subprocess.TimeoutExpired:
                timed_out_seen = True
            finally:
                runner.cleanup_container(timeout_cname)

            ps_proc = self._exec(
                [self.docker_bin, "ps", "-a", "--filter", f"name=^/{timeout_cname}$", "--format", "{{.Names}}"],
                executed_commands=executed_commands,
                redact_values=redact_values,
            )
            leftovers = (ps_proc.stdout or "").strip()
            if not timed_out_seen or ps_proc.returncode != 0 or leftovers:
                msg = f"Timeout/cleanup check failed (timed_out={timed_out_seen}, lingering_containers={leftovers!r})."
                checks["timeout_forced_cleanup"] = CertificationCheckResult(
                    name="timeout_forced_cleanup", status=CertificationStatus.FAIL,
                    duration_seconds=time.monotonic() - t0, summary=msg,
                )
                failure_diagnostics.append(msg)
            else:
                checks["timeout_forced_cleanup"] = CertificationCheckResult(
                    name="timeout_forced_cleanup", status=CertificationStatus.PASS,
                    duration_seconds=time.monotonic() - t0, summary="Verified hung container timeout triggers forced docker rm -f with zero orphans.",
                )
        except Exception as exc:
            msg = f"timeout_forced_cleanup check crashed: {exc}"
            checks["timeout_forced_cleanup"] = CertificationCheckResult(name="timeout_forced_cleanup", status=CertificationStatus.FAIL, duration_seconds=time.monotonic() - t0, summary=sanitize_public_text(msg, redact_values=redact_values))
            failure_diagnostics.append(msg)

        # 11. live_execution_authenticity
        t0 = time.monotonic()
        if self._is_mocked:
            msg = "Mocked Docker subprocess runner detected; offline tests cannot produce authoritative live certification."
            checks["live_execution_authenticity"] = CertificationCheckResult(
                name="live_execution_authenticity", status=CertificationStatus.BLOCKED,
                duration_seconds=time.monotonic() - t0, summary=msg,
            )
            failure_diagnostics.append(msg)
        else:
            checks["live_execution_authenticity"] = CertificationCheckResult(
                name="live_execution_authenticity", status=CertificationStatus.PASS,
                duration_seconds=time.monotonic() - t0, summary="Verified direct LIVE_DOCKER execution (no mocked subprocess runner).",
            )

        any_fail = any(c.status == CertificationStatus.FAIL for c in checks.values())
        any_blocked = any(c.status == CertificationStatus.BLOCKED for c in checks.values())
        if any_fail:
            return _finalize(CertificationStatus.FAIL)
        if any_blocked:
            return _finalize(CertificationStatus.BLOCKED)
        return _finalize(CertificationStatus.PASS)


def render_certification_markdown(report: G4CertificationReport) -> str:
    """Renders concise sanitized human-readable Markdown certification summary."""
    lines = [
        "# G4 Linux Docker Certification Report",
        "",
        f"- **Certification Run ID:** `{report.cert_run_id}`",
        f"- **Timestamp (UTC):** `{report.timestamp_utc}`",
        f"- **Status:** `{report.status.value}`",
        f"- **Live Certification Verified:** `{report.live_certification_verified}` (`execution_mode={report.execution_mode}`)",
        f"- **Platform:** `{report.platform}`",
        f"- **Docker CLI / OS Type:** `{report.docker_version}` / `{report.docker_os_type}`",
        f"- **Image Ref:** `{report.image_ref}`",
        f"- **Image Digest:** `{report.image_digest or 'UNSET'}`",
        f"- **Base Image Digest:** `{report.base_image_digest or 'UNSET'}`",
        f"- **Dockerfile SHA-256:** `{report.dockerfile_sha256 or 'UNSET'}`",
        "",
        "## Individual Check Results",
        "",
        "| Check | Status | Duration (s) | Summary |",
        "|---|---|---|---|",
    ]
    for name in REQUIRED_CERTIFICATION_CHECKS:
        rec = report.checks[name]
        lines.append(f"| `{rec.name}` | `{rec.status.value}` | {rec.duration_seconds:.3f} | {rec.summary} |")

    if report.failure_diagnostics:
        lines.extend(["", "## Sanitized Failure Diagnostics", ""])
        for diag in report.failure_diagnostics:
            lines.append(f"- {diag}")

    if report.private_evidence_ref:
        lines.extend(["", f"- **Private Evidence Reference:** `{report.private_evidence_ref}`"])
    return "\n".join(lines) + "\n"


def write_certification_reports(
    report: G4CertificationReport,
    private_traces: Dict[str, Any],
    *,
    output_dir: Path,
    private_dir: Path,
) -> Tuple[Path, Path, Path]:
    """
    Persists public JSON + Markdown reports under `output_dir` and raw private diagnostics
    exclusively under `private_dir` cleanly separated from historical validation reports.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    priv_task_dir = (private_dir / report.cert_run_id).resolve()
    priv_path = write_g4_private_evidence_atomic(priv_task_dir, private_traces)

    report_with_ref = G4CertificationReport(
        **{
            **asdict(report),
            "checks": report.checks,
            "status": report.status,
            "private_evidence_ref": priv_path.name,
        }
    )

    json_path = output_dir / "g4_certification_report.json"
    md_path = output_dir / "g4_certification_summary.md"
    json_path.write_text(serialize_json_deterministic(report_with_ref.to_dict()), encoding="utf-8")
    md_path.write_text(render_certification_markdown(report_with_ref), encoding="utf-8")
    return json_path, md_path, priv_path
