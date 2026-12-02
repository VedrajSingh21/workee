"""
Dedicated Linux Docker sandbox runner and image provenance verifier for G4 Blind Solver
(P1-2, P1-3, P1-4, P2-1).

Design invariants:
- NEVER reuses Harbor task Dockerfiles (requires dedicated scrubbed G4 base image with zero /repo/.git).
- Runs Phase 1, Phase 2A (feature tests + /verifier_tests:ro), and Phase 2B (clean separate regression
  container with zero /verifier_tests) under strict container isolation flags.
- Windows Tier 2 local execution is OMITTED by owner decision: if Linux Docker or image provenance
  verification fails, G4 fails closed with GateState.BLOCKED (DOCKER_ERROR) and never claims PASS.
"""

from __future__ import annotations

import errno
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Protocol

from .blind_rpc import WORKERS_RPC_SCRIPT
from .blind_verifier import PYTEST_NODE_DRIVER_SCRIPT

DEFAULT_G4_IMAGE_REF = "coding-task-factory-g4-base:click-934813e4"
G4_IMAGE_DIGEST_ENV_VAR = "TASK_FACTORY_G4_IMAGE_DIGEST"
_SHA256_DIGEST_RE = re.compile(r"^sha256:[0-9a-fA-F]{64}$")


def _ensure_container_tree_permissions(path: Path, *, writable: bool) -> None:
    """Grants POSIX traversal/read (and write when requested) so container UID 65534 can access host mounts."""
    if os.name == "nt" or not path.exists():
        return
    dir_mode = 0o777 if writable else 0o755
    file_mode = 0o666 if writable else 0o644
    if not path.is_symlink():
        os.chmod(path, dir_mode)
    for dp, dirnames, filenames in os.walk(path, followlinks=False):
        dp_path = Path(dp)
        if not dp_path.is_symlink():
            os.chmod(dp_path, dir_mode)
        for dn in dirnames:
            sub_dir = dp_path / dn
            if not sub_dir.is_symlink():
                os.chmod(sub_dir, dir_mode)
        for fn in filenames:
            fp = dp_path / fn
            if fp.is_symlink():
                continue
            cur = os.lstat(fp).st_mode
            exec_bits = cur & 0o111
            os.chmod(fp, file_mode | (exec_bits if writable else (exec_bits & 0o555)))


def _is_within_tree(candidate: Path, root_abs: Path) -> bool:
    cand_abs = Path(os.path.abspath(candidate))
    return cand_abs == root_abs or root_abs in cand_abs.parents


def _can_host_chmod(target: Path, root_abs: Path) -> bool:
    """Returns True when `target` is non-symlink, strictly inside `root_abs`, and owned by the host user."""
    if os.path.islink(target) or not _is_within_tree(target, root_abs):
        return False
    if not hasattr(os, "getuid"):
        return True
    try:
        return os.lstat(target).st_uid == os.getuid()
    except OSError:
        return False


def _host_rmtree_pass(
    target_dir: Path,
    root_abs: Path,
    permission_failures: List[PermissionError],
    *,
    depth: int = 0,
) -> None:
    """Deletes host-removable entries safely without triggering EPERM chmod on foreign-UID entries."""

    def _on_exc(_func: Any, err_path: Any, exc: BaseException) -> None:
        if isinstance(exc, FileNotFoundError):
            return
        if isinstance(exc, PermissionError):
            if not isinstance(err_path, (str, bytes, os.PathLike)):
                permission_failures.append(exc)
                return
            err_p = Path(os.fsdecode(err_path))
            if depth >= 2 or not _can_host_chmod(err_p, root_abs):
                permission_failures.append(exc)
                return
            parent_p = err_p.parent
            if _is_within_tree(parent_p, root_abs) and not _can_host_chmod(parent_p, root_abs):
                permission_failures.append(exc)
                return
            try:
                if _is_within_tree(parent_p, root_abs):
                    os.chmod(parent_p, 0o700)
                st = os.lstat(err_p)
                if stat.S_ISDIR(st.st_mode):
                    os.chmod(err_p, 0o700)
                    _host_rmtree_pass(err_p, root_abs, permission_failures, depth=depth + 1)
                else:
                    os.chmod(err_p, 0o600)
                    os.unlink(err_p)
            except FileNotFoundError:
                return
            except PermissionError as retry_exc:
                permission_failures.append(retry_exc)
            return
        if (
            isinstance(exc, OSError)
            and permission_failures
            and getattr(exc, "errno", None) in (errno.ENOTEMPTY, errno.EEXIST, errno.EACCES, errno.EPERM)
        ):
            return
        raise exc

    try:
        try:
            shutil.rmtree(target_dir, onexc=_on_exc)
        except TypeError:  # pragma: no cover - Python < 3.12 compatibility
            def _on_err(func: Any, err_path: Any, exc_info: Any) -> None:
                _on_exc(func, err_path, exc_info[1])
            shutil.rmtree(target_dir, onerror=_on_err)
    except PermissionError as top_exc:
        permission_failures.append(top_exc)


def safe_rmtree_g4_temp_dir(
    temp_root: Path,
    *,
    container_reclaim: Optional[Callable[[Path], None]] = None,
) -> None:
    """
    Safely removes an ephemeral G4 host temporary directory on pass or fail paths.

    Avoids CPython `TemporaryDirectory._rmtree` calling `chmod` on UID 65534-owned entries
    (which raises `[Errno 1] Operation not permitted` on Linux). If container-owned directories
    remain after host removal, delegates ONLY that temp dir to an unprivileged 65534:65534
    cleanup pass when available, then finishes host removal.
    """
    if not temp_root.exists() and not temp_root.is_symlink():
        return
    root_abs = Path(os.path.abspath(temp_root))
    first_failures: List[PermissionError] = []
    _host_rmtree_pass(temp_root, root_abs, first_failures)
    if not temp_root.exists() and not temp_root.is_symlink():
        return

    if first_failures and container_reclaim is not None:
        container_reclaim(temp_root)
        second_failures: List[PermissionError] = []
        if temp_root.exists() or temp_root.is_symlink():
            _host_rmtree_pass(temp_root, root_abs, second_failures)
        if temp_root.exists() or temp_root.is_symlink():
            if second_failures:
                raise second_failures[-1]
            raise first_failures[-1]
        return

    if first_failures and (temp_root.exists() or temp_root.is_symlink()):
        raise first_failures[-1]


@contextmanager
def managed_g4_temp_dir(
    *,
    prefix: str,
    container_reclaim: Optional[Callable[[Path], None]] = None,
) -> Iterator[Path]:
    """Context manager for ephemeral G4 directories with container-safe teardown on pass/fail."""
    root = Path(tempfile.mkdtemp(prefix=prefix))
    try:
        yield root
    finally:
        safe_rmtree_g4_temp_dir(root, container_reclaim=container_reclaim)


@dataclass(frozen=True)
class DockerPreFlightStatus:
    """Result of Docker daemon, OS-type, non-root user, .git-scrub, and image digest checks."""

    verified: bool
    os_type: str
    image_ref: str
    image_id: Optional[str] = None
    container_user: Optional[str] = None
    reason: Optional[str] = None


@dataclass(frozen=True)
class ContainerTestExecutionResult:
    """Result returned by a Phase 2A or Phase 2B verification container run."""

    report_data: Optional[Dict[str, Any]]
    exit_code: Optional[int]
    timed_out: bool
    stdout: str
    stderr: str
    container_name: str


class BlindSandboxRunnerProtocol(Protocol):
    """Protocol implemented by DockerG4SandboxRunner and test sandbox doubles."""

    isolation_tier: str

    def verify_environment(self) -> DockerPreFlightStatus:
        ...

    @contextmanager
    def phase1_worker_session(
        self,
        *,
        run_id: str,
        task_id: str,
        blind_ws_dir: Path,
        timeout_seconds: float,
    ) -> Iterator[Callable[[Dict[str, Any]], Dict[str, Any]]]:
        ...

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
        ...

    def run_phase2b_regression_tests(
        self,
        *,
        run_id: str,
        task_id: str,
        verify_ws_dir: Path,
        timeout_seconds: float,
    ) -> ContainerTestExecutionResult:
        ...


def _sanitize_container_component(raw: str) -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in ("_", "-", ".")) else "_" for ch in raw)
    return (cleaned[:40] or "task").strip("._-") or "task"


class DockerG4SandboxRunner(BlindSandboxRunnerProtocol):
    """
    Production Tier 1 Linux Docker runner enforcing hardened container boundaries,
    image provenance checks, separate Phase 2A/2B containers, and guaranteed `docker rm -f` cleanup.
    """

    isolation_tier = "docker_isolated"

    def __init__(
        self,
        *,
        image_ref: str = DEFAULT_G4_IMAGE_REF,
        expected_image_digest: Optional[str] = None,
        provenance_path: Optional[Path] = None,
        require_image_digest: bool = True,
        docker_bin: str = "docker",
        require_git_scrub_probe: bool = True,
        subproc_run: Optional[Callable[..., subprocess.CompletedProcess[str]]] = None,
    ) -> None:
        self.image_ref = image_ref
        self.expected_image_digest = expected_image_digest
        self.provenance_path = provenance_path
        self.require_image_digest = require_image_digest
        self.docker_bin = docker_bin
        self.require_git_scrub_probe = require_git_scrub_probe
        self._run = subproc_run or subprocess.run

    def _resolve_expected_digest(self) -> Optional[str]:
        if self.expected_image_digest:
            return self.expected_image_digest.strip()
        if self.provenance_path is not None and self.provenance_path.is_file():
            try:
                data = json.loads(self.provenance_path.read_text(encoding="utf-8"))
                img_id = data.get("image_id")
                if isinstance(img_id, str) and img_id.strip():
                    return img_id.strip()
            except Exception:
                return None
        return None

    def _exec_host_cmd(self, args: List[str], *, timeout: float = 30.0, stdin_text: Optional[str] = None) -> subprocess.CompletedProcess[str]:
        return self._run(
            args,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )

    def cleanup_container(self, container_name: str) -> None:
        """Unconditionally force-removes a G4 container on timeout, crash, or completion (P1-3)."""
        try:
            self._exec_host_cmd([self.docker_bin, "rm", "-f", container_name], timeout=15.0)
        except Exception:
            pass

    def reclaim_container_owned_temp_dir(self, temp_dir: Path) -> None:
        """
        Reclaims container-owned (`65534:65534`) entries inside an ephemeral `g4_*` temp dir
        using an unprivileged `--user 65534:65534 --network=none --cap-drop=ALL` container.
        """
        if temp_dir.is_symlink() or not temp_dir.is_dir():
            return
        tmp_base = Path(tempfile.gettempdir()).resolve()
        resolved_target = temp_dir.resolve()
        if tmp_base not in resolved_target.parents or not resolved_target.name.startswith("g4_"):
            raise ValueError(f"Refusing container reclaim outside ephemeral g4_* temp tree: {temp_dir}")
        if self._run is subprocess.run and not shutil.which(self.docker_bin):
            return

        cleanup_cname = f"g4_cleanup_{uuid.uuid4().hex[:10]}"
        cleanup_cmd = [
            self.docker_bin,
            "run",
            "--rm",
            "--name", cleanup_cname,
            "--network=none",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges:true",
            "--user", "65534:65534",
            "--pids-limit=64",
            "--memory=256m",
            "--cpus=1",
            "--ulimit", "nofile=256:256",
            "-v", f"{resolved_target}:/cleanup_target:rw",
            self.image_ref,
            "python", "-I", "-B", "-c",
            (
                "import os, shutil; root='/cleanup_target'\n"
                "for n in os.listdir(root):\n"
                "    p = os.path.join(root, n)\n"
                "    try:\n"
                "        if os.path.isdir(p) and not os.path.islink(p):\n"
                "            shutil.rmtree(p, ignore_errors=True)\n"
                "        else:\n"
                "            os.unlink(p)\n"
                "    except OSError:\n"
                "        pass"
            ),
        ]
        try:
            self._exec_host_cmd(cleanup_cmd, timeout=20.0)
        finally:
            self.cleanup_container(cleanup_cname)

    def verify_environment(self) -> DockerPreFlightStatus:
        """Verifies Linux Docker daemon availability, image existence, UID 65534, digest, and zero .git."""
        if not shutil.which(self.docker_bin) and self._run is subprocess.run:
            return DockerPreFlightStatus(
                verified=False,
                os_type="unavailable",
                image_ref=self.image_ref,
                reason="Docker CLI binary not found on host PATH.",
            )

        try:
            info_proc = self._exec_host_cmd(
                [self.docker_bin, "info", "--format", "{{.OSType}}"],
                timeout=15.0,
            )
        except Exception as exc:
            return DockerPreFlightStatus(
                verified=False,
                os_type="unavailable",
                image_ref=self.image_ref,
                reason=f"Docker daemon check failed: {exc}",
            )

        if info_proc.returncode != 0:
            return DockerPreFlightStatus(
                verified=False,
                os_type="unavailable",
                image_ref=self.image_ref,
                reason=f"Docker daemon is not reachable: {(info_proc.stderr or info_proc.stdout).strip()}",
            )

        os_type = (info_proc.stdout or "").strip().lower()
        if os_type != "linux":
            return DockerPreFlightStatus(
                verified=False,
                os_type=os_type or "unknown",
                image_ref=self.image_ref,
                reason=f"Verified Linux Docker containers required; daemon reports OSType={os_type!r}.",
            )

        try:
            insp = self._exec_host_cmd(
                [
                    self.docker_bin,
                    "image",
                    "inspect",
                    self.image_ref,
                    "--format",
                    "{{.Id}}|{{.Config.User}}",
                ],
                timeout=15.0,
            )
        except Exception as exc:
            return DockerPreFlightStatus(
                verified=False,
                os_type=os_type,
                image_ref=self.image_ref,
                reason=f"Failed to inspect G4 image '{self.image_ref}': {exc}",
            )

        if insp.returncode != 0:
            return DockerPreFlightStatus(
                verified=False,
                os_type=os_type,
                image_ref=self.image_ref,
                reason=f"Dedicated G4 image '{self.image_ref}' is missing; build via scripts/build_g4_image.py.",
            )

        raw = (insp.stdout or "").strip()
        image_id, _, user_cfg = raw.partition("|")
        image_id = image_id.strip()
        user_cfg = user_cfg.strip()

        expected_digest = self._resolve_expected_digest()
        if self.require_image_digest:
            if not expected_digest or not _SHA256_DIGEST_RE.match(expected_digest):
                return DockerPreFlightStatus(
                    verified=False,
                    os_type=os_type,
                    image_ref=self.image_ref,
                    image_id=image_id,
                    container_user=user_cfg,
                    reason=(
                        "Pinned G4 Docker image sha256 digest is required for provenance verification "
                        "(set --g4-image-digest, TASK_FACTORY_G4_IMAGE_DIGEST, or g4_image_provenance.json)."
                    ),
                )
        if expected_digest and image_id != expected_digest:
            return DockerPreFlightStatus(
                verified=False,
                os_type=os_type,
                image_ref=self.image_ref,
                image_id=image_id,
                container_user=user_cfg,
                reason=(
                    f"G4 image digest mismatch: expected '{expected_digest}', got '{image_id}'."
                ),
            )

        if not user_cfg.startswith("65534"):
            return DockerPreFlightStatus(
                verified=False,
                os_type=os_type,
                image_ref=self.image_ref,
                image_id=image_id,
                container_user=user_cfg,
                reason=f"G4 image must default to unprivileged user 65534:65534, got {user_cfg!r}.",
            )

        if self.require_git_scrub_probe:
            probe_name = f"g4_probe_{uuid.uuid4().hex[:12]}"
            try:
                probe = self._exec_host_cmd(
                    self.build_docker_run_args(
                        container_name=probe_name,
                        mode="probe",
                        repo_dir=None,
                        command_args=("python", "-c", "import pathlib, sys; sys.exit(1 if pathlib.Path('/repo/.git').exists() else 0)"),
                    ),
                    timeout=20.0,
                )
                if probe.returncode != 0:
                    return DockerPreFlightStatus(
                        verified=False,
                        os_type=os_type,
                        image_ref=self.image_ref,
                        image_id=image_id,
                        container_user=user_cfg,
                        reason="G4 image provenance failure: /repo/.git exists inside image.",
                    )
            finally:
                self.cleanup_container(probe_name)

        return DockerPreFlightStatus(
            verified=True,
            os_type=os_type,
            image_ref=self.image_ref,
            image_id=image_id,
            container_user=user_cfg,
        )

    def build_docker_run_args(
        self,
        *,
        container_name: str,
        mode: str,  # "phase1", "phase2a", "phase2b", "probe"
        repo_dir: Optional[Path],
        private_tests_dir: Optional[Path] = None,
        driver_dir: Optional[Path] = None,
        out_dir: Optional[Path] = None,
        rpc_dir: Optional[Path] = None,
        detached: bool = False,
        command_args: tuple[str, ...] = (),
    ) -> List[str]:
        """Constructs strict hardened `docker run` arguments for Phase 1, 2A, and 2B."""
        if mode not in ("phase1", "phase2a", "phase2b", "probe"):
            raise ValueError(f"Unsupported G4 container mode: {mode!r}")
        if mode == "phase2b" and private_tests_dir is not None:
            raise ValueError("Security violation: Phase 2B MUST NOT mount private_tests_dir.")

        from .gates.base import build_g4_allowlisted_env

        allow_env = build_g4_allowlisted_env(home_dir="/tmp", tmp_dir="/tmp")
        args: List[str] = [self.docker_bin, "run"]
        if detached:
            args.append("-d")
        else:
            args.append("--rm")

        args.extend(
            [
                "--name", container_name,
                "--network=none",
                "--cap-drop=ALL",
                "--security-opt=no-new-privileges:true",
                "--user", "65534:65534",
                "--pids-limit=128",
                "--memory=2g",
                "--memory-swap=2g",
                "--cpus=2",
                "--ulimit", "fsize=67108864",
                "--ulimit", "nofile=1024:1024",
                "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=256m",
            ]
        )

        for k, v in allow_env.items():
            args.extend(["-e", f"{k}={v}"])

        if repo_dir is not None:
            args.extend(["-v", f"{repo_dir.resolve()}:/repo:rw"])

        if mode == "phase1" and rpc_dir is not None:
            args.extend(["-v", f"{rpc_dir.resolve()}:/verifier_rpc:ro"])

        if mode == "phase2a":
            if private_tests_dir is None or driver_dir is None or out_dir is None:
                raise ValueError("Phase 2A requires private_tests_dir, driver_dir, and out_dir.")
            args.extend(["-v", f"{private_tests_dir.resolve()}:/verifier_tests:ro"])
            args.extend(["-v", f"{driver_dir.resolve()}:/verifier_driver:ro"])
            args.extend(["-v", f"{out_dir.resolve()}:/verifier_out:rw"])

        if mode == "phase2b":
            if driver_dir is None or out_dir is None:
                raise ValueError("Phase 2B requires driver_dir and out_dir.")
            args.extend(["-v", f"{driver_dir.resolve()}:/verifier_driver:ro"])
            args.extend(["-v", f"{out_dir.resolve()}:/verifier_out:rw"])

        args.append(self.image_ref)
        args.extend(command_args)
        return args

    @contextmanager
    def phase1_worker_session(
        self,
        *,
        run_id: str,
        task_id: str,
        blind_ws_dir: Path,
        timeout_seconds: float,
    ) -> Iterator[Callable[[Dict[str, Any]], Dict[str, Any]]]:
        """Spawns one named `--network=none` Phase 1 worker container and destroys it in `finally`."""
        slug = _sanitize_container_component(task_id)
        container_name = f"g4_{_sanitize_container_component(run_id)}_{slug}_phase1_{uuid.uuid4().hex[:8]}"

        with managed_g4_temp_dir(
            prefix="g4_rpc_mount_",
            container_reclaim=self.reclaim_container_owned_temp_dir,
        ) as rpc_dir:
            (rpc_dir / "worker_rpc.py").write_text(WORKERS_RPC_SCRIPT, encoding="utf-8", newline="\n")
            _ensure_container_tree_permissions(rpc_dir, writable=False)
            _ensure_container_tree_permissions(blind_ws_dir, writable=True)

            start_args = self.build_docker_run_args(
                container_name=container_name,
                mode="phase1",
                repo_dir=blind_ws_dir,
                rpc_dir=rpc_dir,
                detached=True,
                command_args=(
                    "python",
                    "-I",
                    "-B",
                    "-c",
                    "import time; time.sleep(int(3600))",
                ),
            )
            try:
                boot = self._exec_host_cmd(start_args, timeout=30.0)
                if boot.returncode != 0:
                    raise RuntimeError(
                        f"Failed to launch Phase 1 Docker container '{container_name}': {(boot.stderr or boot.stdout).strip()}"
                    )

                def _rpc_exec(payload: Dict[str, Any]) -> Dict[str, Any]:
                    exec_cmd = [
                        self.docker_bin,
                        "exec",
                        "-i",
                        container_name,
                        "python",
                        "-I",
                        "-B",
                        "/verifier_rpc/worker_rpc.py",
                    ]
                    try:
                        proc = self._exec_host_cmd(
                            exec_cmd,
                            timeout=min(60.0, timeout_seconds),
                            stdin_text=json.dumps(payload),
                        )
                    except subprocess.TimeoutExpired:
                        self.cleanup_container(container_name)
                        return {"ok": False, "error": "Zone 1 worker RPC command timed out."}
                    if proc.returncode != 0:
                        return {
                            "ok": False,
                            "error": f"Zone 1 worker RPC failed (code={proc.returncode}): {(proc.stderr or proc.stdout).strip()[:500]}",
                        }
                    try:
                        return json.loads(proc.stdout)
                    except json.JSONDecodeError:
                        return {"ok": False, "error": "Zone 1 worker RPC emitted invalid JSON."}

                yield _rpc_exec
            finally:
                self.cleanup_container(container_name)

    def _run_verification_container(
        self,
        *,
        container_name: str,
        mode: str,
        verify_ws_dir: Path,
        private_tests_dir: Optional[Path],
        pytest_targets: List[str],
        timeout_seconds: float,
    ) -> ContainerTestExecutionResult:
        with managed_g4_temp_dir(
            prefix=f"g4_{mode}_ctrl_",
            container_reclaim=self.reclaim_container_owned_temp_dir,
        ) as ctrl_root:
            driver_dir = ctrl_root / "driver"
            out_dir = ctrl_root / "out"
            driver_dir.mkdir(parents=True, exist_ok=True)
            out_dir.mkdir(parents=True, exist_ok=True)
            (driver_dir / "pytest_node_driver.py").write_text(
                PYTEST_NODE_DRIVER_SCRIPT,
                encoding="utf-8",
                newline="\n",
            )
            _ensure_container_tree_permissions(ctrl_root, writable=False)
            _ensure_container_tree_permissions(driver_dir, writable=False)
            _ensure_container_tree_permissions(out_dir, writable=True)
            _ensure_container_tree_permissions(verify_ws_dir, writable=True)
            if private_tests_dir is not None:
                _ensure_container_tree_permissions(private_tests_dir, writable=False)

            cmd = self.build_docker_run_args(
                container_name=container_name,
                mode=mode,
                repo_dir=verify_ws_dir,
                private_tests_dir=private_tests_dir,
                driver_dir=driver_dir,
                out_dir=out_dir,
                detached=False,
                command_args=(
                    "python",
                    "-I",
                    "-B",
                    "/verifier_driver/pytest_node_driver.py",
                    "/verifier_out/node_report.json",
                    "--rootdir=/repo",
                    "-o",
                    "cache_dir=/tmp/pytest_cache",
                    "-q",
                    *pytest_targets,
                ),
            )
            timed_out = False
            exit_code: Optional[int] = None
            stdout = ""
            stderr = ""
            try:
                proc = self._exec_host_cmd(cmd, timeout=timeout_seconds)
                exit_code = proc.returncode
                stdout = proc.stdout or ""
                stderr = proc.stderr or ""
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                stdout = exc.stdout if isinstance(exc.stdout, str) else ""
                stderr = exc.stderr if isinstance(exc.stderr, str) else ""
            finally:
                self.cleanup_container(container_name)

            report_file = out_dir / "node_report.json"
            report_data: Optional[Dict[str, Any]] = None
            if report_file.is_file() and not timed_out:
                try:
                    report_data = json.loads(report_file.read_text(encoding="utf-8"))
                except Exception:
                    report_data = None

            return ContainerTestExecutionResult(
                report_data=report_data,
                exit_code=exit_code,
                timed_out=timed_out,
                stdout=stdout,
                stderr=stderr,
                container_name=container_name,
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
        slug = _sanitize_container_component(task_id)
        name = f"g4_{_sanitize_container_component(run_id)}_{slug}_phase2a_{uuid.uuid4().hex[:8]}"
        targets = [f"/verifier_tests/{Path(tf).name}" for tf in test_files]
        return self._run_verification_container(
            container_name=name,
            mode="phase2a",
            verify_ws_dir=verify_ws_dir,
            private_tests_dir=private_tests_dir,
            pytest_targets=targets,
            timeout_seconds=timeout_seconds,
        )

    def run_phase2b_regression_tests(
        self,
        *,
        run_id: str,
        task_id: str,
        verify_ws_dir: Path,
        timeout_seconds: float,
    ) -> ContainerTestExecutionResult:
        slug = _sanitize_container_component(task_id)
        name = f"g4_{_sanitize_container_component(run_id)}_{slug}_phase2b_{uuid.uuid4().hex[:8]}"
        return self._run_verification_container(
            container_name=name,
            mode="phase2b",
            verify_ws_dir=verify_ws_dir,
            private_tests_dir=None,  # Explicitly NEVER mounted in Phase 2B (P1-4)
            pytest_targets=["/repo/tests"],
            timeout_seconds=timeout_seconds,
        )
