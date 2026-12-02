"""
Offline unit & failure-mode tests for G4 Linux Docker Certification Harness.

Verifies every required fail-closed condition without requiring a live Linux Docker
daemon and strictly enforces that mocked Docker runs NEVER produce authoritative PASS.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import patch

import pytest

from task_factory.cli import main as cli_main
from task_factory.validation.g4_certification import (
    REQUIRED_CERTIFICATION_CHECKS,
    CertificationStatus,
    G4CertificationHarness,
    validate_certification_report_completeness,
    write_certification_reports,
)

VALID_IMG_DIGEST = "sha256:" + "1" * 64
VALID_BASE_DIGEST = "sha256:" + "2" * 64


def _write_approved_dockerfile_and_prov(tmp_path: Path) -> tuple[Path, Path]:
    df_path = tmp_path / "Dockerfile.g4"
    df_bytes = b"FROM python@sha256:dummy\nRUN test ! -e /repo/.git\nUSER 65534:65534\n"
    df_path.write_bytes(df_bytes)
    df_hash = hashlib.sha256(df_bytes).hexdigest()

    prov_path = tmp_path / "g4_image_provenance.json"
    prov_path.write_text(
        json.dumps(
            {
                "image_tag": "coding-task-factory-g4-base:click-934813e4",
                "image_id": VALID_IMG_DIGEST,
                "base_image_digest": VALID_BASE_DIGEST,
                "base_commit": "934813e4d421071a1b3db3973c02fe2721359a6e",
                "dockerfile_sha256": df_hash,
            }
        ),
        encoding="utf-8",
    )
    return df_path, prov_path


def _make_mock_docker_runner(
    *,
    cli_ok: bool = True,
    daemon_ok: bool = True,
    daemon_os: str = "linux",
    inspect_digest: str = VALID_IMG_DIGEST,
    inspect_uid: str = "65534:65534",
    git_scrub_ok: bool = True,
    uid_ok: bool = True,
    mounts_ok: bool = True,
    ro_ok: bool = True,
    net_ok: bool = True,
    timeout_fires: bool = True,
    ps_leftover: str = "",
    phase2a_node_fail: bool = False,
):
    real_run = subprocess.run
    phase1_repos: Dict[str, Path] = {}

    def _mock_run(args: List[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        if args and args[0] == "git":
            return real_run(args, **kw)
        if not args or args[0] != "docker":
            return real_run(args, **kw)

        sub = args[1] if len(args) > 1 else ""
        if sub == "--version":
            return subprocess.CompletedProcess(args, 0 if cli_ok else 1, stdout="Docker version 27.0.0\n", stderr="missing")
        if sub == "info":
            if not daemon_ok:
                return subprocess.CompletedProcess(args, 1, stdout="", stderr="Cannot connect to the Docker daemon")
            fmt = args[-1] if args else ""
            if "ServerVersion" in fmt:
                return subprocess.CompletedProcess(args, 0, stdout=f"{daemon_os}|27.0.0\n", stderr="")
            return subprocess.CompletedProcess(args, 0, stdout=f"{daemon_os}\n", stderr="")
        if sub == "image" and len(args) > 2 and args[2] == "inspect":
            fmt = args[-1] if args else ""
            if "Config.User" in fmt:
                return subprocess.CompletedProcess(args, 0, stdout=f"{inspect_digest}|{inspect_uid}\n", stderr="")
            return subprocess.CompletedProcess(args, 0, stdout=f"{inspect_digest}\n", stderr="")
        if sub == "build":
            return subprocess.CompletedProcess(args, 1, stdout="", stderr="build error")
        if sub == "rm":
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        if sub == "ps":
            return subprocess.CompletedProcess(args, 0, stdout=ps_leftover, stderr="")
        if sub == "exec":
            cname = args[3] if len(args) > 3 else ""
            stdin_data = json.loads(kw.get("input") or "{}")
            m = stdin_data.get("method")
            p = stdin_data.get("params") or {}
            repo_dir = phase1_repos.get(cname)
            if repo_dir is not None and m == "write_file":
                target = repo_dir / p["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(p["content"], encoding="utf-8", newline="\n")
                return subprocess.CompletedProcess(args, 0, stdout=json.dumps({"ok": True, "path": p["path"], "bytes_written": len(p["content"])}), stderr="")
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps({"ok": True, "files": ["src/click/core.py"], "method": m, "params": p}), stderr="")
        if sub == "run":
            cname = args[args.index("--name") + 1] if "--name" in args else " ".join(str(x) for x in args)
            if "_phase1_" in cname:
                repo_mounts = [a for a in args if a.endswith(":/repo:rw")]
                if repo_mounts:
                    phase1_repos[cname] = Path(repo_mounts[0].rsplit(":/repo:rw", 1)[0])
                return subprocess.CompletedProcess(args, 0, stdout=f"{cname}\n", stderr="")
            if "_timeout_" in cname:
                if timeout_fires:
                    raise subprocess.TimeoutExpired(args, kw.get("timeout", 1.5))
                return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
            if "_gitscrub_" in cname:
                return subprocess.CompletedProcess(args, 0 if git_scrub_ok else 1, stdout="", stderr="")
            if "_uid_" in cname:
                return subprocess.CompletedProcess(args, 0 if uid_ok else 1, stdout="65534:65534\n" if uid_ok else "0:0\n", stderr="")
            if "_mounts_" in cname:
                return subprocess.CompletedProcess(args, 0 if mounts_ok else 1, stdout="", stderr="")
            if "_rocheck_" in cname:
                return subprocess.CompletedProcess(args, 0 if ro_ok else 1, stdout="", stderr="")
            if "_netnone_" in cname:
                return subprocess.CompletedProcess(args, 0 if net_ok else 1, stdout="", stderr="")
            if "_phase2a_" in cname:
                # Populate node_report.json on host out_dir
                out_mount = [a for a in args if a.endswith(":/verifier_out:rw")][0]
                out_dir = Path(out_mount.rsplit(":/verifier_out:rw", 1)[0])
                payload = {
                    "schema_version": "1.0",
                    "session_finished": True,
                    "exitstatus": 1 if phase2a_node_fail else 0,
                    "collected_nodeids": ["test_cert_feature.py::test_cert_fn"],
                    "collection_errors": [],
                    "node_outcomes": {
                        "test_cert_feature.py::test_cert_fn": {
                            "setup": "passed",
                            "call": "failed" if phase2a_node_fail else "passed",
                            "teardown": "passed",
                        }
                    },
                }
                (out_dir / "node_report.json").write_text(json.dumps(payload), encoding="utf-8")
                return subprocess.CompletedProcess(args, 1 if phase2a_node_fail else 0, stdout="", stderr="")
            if "_phase2b_" in cname:
                out_mount = [a for a in args if a.endswith(":/verifier_out:rw")][0]
                out_dir = Path(out_mount.rsplit(":/verifier_out:rw", 1)[0])
                payload = {
                    "schema_version": "1.0",
                    "session_finished": True,
                    "exitstatus": 0,
                    "collected_nodeids": ["tests/test_baseline_cert.py::test_base"],
                    "collection_errors": [],
                    "node_outcomes": {
                        "tests/test_baseline_cert.py::test_base": {
                            "setup": "passed",
                            "call": "passed",
                            "teardown": "passed",
                        }
                    },
                }
                (out_dir / "node_report.json").write_text(json.dumps(payload), encoding="utf-8")
                return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
            return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    return _mock_run


def test_cert_docker_cli_unavailable_blocks(tmp_path: Path, monkeypatch):
    df_path, prov_path = _write_approved_dockerfile_and_prov(tmp_path)
    monkeypatch.setattr("shutil.which", lambda name, **kw: None if name == "docker" else name)

    harness = G4CertificationHarness(
        workspace_root=tmp_path,
        dockerfile_path=df_path,
        provenance_path=prov_path,
        subproc_run=_make_mock_docker_runner(cli_ok=False),
    )
    report, _ = harness.run()
    assert report.status == CertificationStatus.BLOCKED
    assert report.live_certification_verified is False
    assert report.checks["docker_cli_available"].status == CertificationStatus.BLOCKED
    assert report.checks["git_scrub"].status == CertificationStatus.NOT_RUN


def test_cert_daemon_unavailable_and_non_linux_blocks(tmp_path: Path):
    df_path, prov_path = _write_approved_dockerfile_and_prov(tmp_path)

    rep_down, _ = G4CertificationHarness(
        workspace_root=tmp_path, dockerfile_path=df_path, provenance_path=prov_path,
        subproc_run=_make_mock_docker_runner(daemon_ok=False),
    ).run()
    assert rep_down.status == CertificationStatus.BLOCKED
    assert rep_down.checks["docker_daemon_linux"].status == CertificationStatus.BLOCKED

    rep_win, _ = G4CertificationHarness(
        workspace_root=tmp_path, dockerfile_path=df_path, provenance_path=prov_path,
        subproc_run=_make_mock_docker_runner(daemon_os="windows"),
    ).run()
    assert rep_win.status == CertificationStatus.BLOCKED
    assert rep_win.checks["docker_daemon_linux"].status == CertificationStatus.BLOCKED


def test_cert_missing_digest_invalid_provenance_and_build_failure(tmp_path: Path):
    df_path, prov_path = _write_approved_dockerfile_and_prov(tmp_path)

    # 1. Missing digest (neither provenance nor expected_image_digest) -> FAIL
    rep_missing, _ = G4CertificationHarness(
        workspace_root=tmp_path,
        dockerfile_path=df_path,
        provenance_path=tmp_path / "nonexistent_prov.json",
        expected_image_digest=None,
        subproc_run=_make_mock_docker_runner(),
    ).run()
    assert rep_missing.status == CertificationStatus.FAIL
    assert rep_missing.checks["image_provenance_and_digest"].status == CertificationStatus.FAIL

    # 2. Corrupt provenance JSON -> FAIL
    bad_prov = tmp_path / "corrupt_prov.json"
    bad_prov.write_text("{corrupt", encoding="utf-8")
    rep_corrupt, _ = G4CertificationHarness(
        workspace_root=tmp_path, dockerfile_path=df_path, provenance_path=bad_prov,
        subproc_run=_make_mock_docker_runner(),
    ).run()
    assert rep_corrupt.status == CertificationStatus.FAIL

    # 3. Mismatched dockerfile hash -> FAIL
    tampered_prov = tmp_path / "tampered_prov.json"
    tampered_prov.write_text(
        json.dumps(
            {
                "image_id": VALID_IMG_DIGEST,
                "base_image_digest": VALID_BASE_DIGEST,
                "dockerfile_sha256": "0" * 64,
            }
        ),
        encoding="utf-8",
    )
    rep_tampered, _ = G4CertificationHarness(
        workspace_root=tmp_path, dockerfile_path=df_path, provenance_path=tampered_prov,
        subproc_run=_make_mock_docker_runner(),
    ).run()
    assert rep_tampered.status == CertificationStatus.FAIL

    # 4. Image build failure -> FAIL
    intake_dir = tmp_path / "intake" / "click"
    intake_dir.mkdir(parents=True)
    rep_build_fail, _ = G4CertificationHarness(
        workspace_root=tmp_path,
        intake_dir=intake_dir,
        dockerfile_path=df_path,
        provenance_path=prov_path,
        build_image=True,
        base_image_digest=VALID_BASE_DIGEST,
        subproc_run=_make_mock_docker_runner(),
    ).run()
    assert rep_build_fail.status == CertificationStatus.FAIL
    assert rep_build_fail.checks["image_provenance_and_digest"].status == CertificationStatus.FAIL


@pytest.mark.parametrize(
    "bad_flag,expected_check",
    [
        ({"git_scrub_ok": False}, "git_scrub"),
        ({"uid_ok": False}, "container_uid_65534"),
        ({"mounts_ok": False}, "mount_permissions"),
        ({"ro_ok": False}, "verifier_tests_readonly"),
        ({"net_ok": False}, "network_isolation"),
        ({"timeout_fires": False}, "timeout_forced_cleanup"),
        ({"ps_leftover": "g4_orphan_container"}, "timeout_forced_cleanup"),
        ({"phase2a_node_fail": True}, "phase2a_phase2b_separation"),
    ],
)
def test_cert_runtime_probe_failures_never_pass(tmp_path: Path, bad_flag: Dict[str, Any], expected_check: str):
    df_path, prov_path = _write_approved_dockerfile_and_prov(tmp_path)
    rep, _ = G4CertificationHarness(
        workspace_root=tmp_path,
        dockerfile_path=df_path,
        provenance_path=prov_path,
        subproc_run=_make_mock_docker_runner(**bad_flag),
    ).run()
    assert rep.status == CertificationStatus.FAIL
    assert rep.live_certification_verified is False
    assert rep.checks[expected_check].status == CertificationStatus.FAIL


def test_cert_phase2a_phase2b_leakage_detected(tmp_path: Path):
    df_path, prov_path = _write_approved_dockerfile_and_prov(tmp_path)

    # Simulate Phase 2A/2B workspace leakage by reusing Phase 2A verify dir in Phase 2B
    with patch(
        "task_factory.validation.g4_certification.HostBlindSolverOrchestrator.evaluate"
    ) as mock_eval:
        from task_factory.validation.models import FailureClassification, GateResult, GateState

        mock_eval.return_value = GateResult(
            gate_id="G4", gate_name="G4", state=GateState.PASS, is_mandatory=False,
            execution_command="blind", start_time_utc="", end_time_utc="", duration_seconds=0.1,
            metrics={"reward": 1.0},
        )
        rep, _ = G4CertificationHarness(
            workspace_root=tmp_path, dockerfile_path=df_path, provenance_path=prov_path,
            subproc_run=_make_mock_docker_runner(),
        ).run()
    # Since runner wrapper recorded 0 Phase 2A/2B invocations, sep_ok MUST be False -> FAIL!
    assert rep.status == CertificationStatus.FAIL
    assert rep.checks["phase2a_phase2b_separation"].status == CertificationStatus.FAIL


def test_cert_mocked_execution_cannot_produce_pass_and_completeness_validator(tmp_path: Path, monkeypatch):
    df_path, prov_path = _write_approved_dockerfile_and_prov(tmp_path)

    # Even when EVERY mocked check passes, mocked Docker CANNOT emit PASS or live_certification_verified=True!
    # Also simulate clean Phase 1 RPC + valid frozen diff via HostBlindSolverOrchestrator patch writing valid candidate
    with patch(
        "task_factory.validation.g4_certification.HostBlindSolverOrchestrator.evaluate"
    ) as mock_eval:
        # Run mocked harness normally without mocking Phase 2 dirs -> check anti-mock guard directly when all 10 pass
        mock_eval.side_effect = None
        harness = G4CertificationHarness(
            workspace_root=tmp_path, dockerfile_path=df_path, provenance_path=prov_path,
            subproc_run=_make_mock_docker_runner(),
        )

    # Build a synthetic report trying to claim PASS under MOCKED_TEST or with a NOT_RUN check
    fake_checks = {
        k: {"name": k, "status": "PASS", "duration_seconds": 0.1, "summary": "ok"}
        for k in REQUIRED_CERTIFICATION_CHECKS
    }
    errors_mocked = validate_certification_report_completeness(
        {
            "status": "PASS",
            "execution_mode": "MOCKED_TEST",
            "live_certification_verified": True,
            "image_digest": VALID_IMG_DIGEST,
            "checks": fake_checks,
        }
    )
    assert any("LIVE_DOCKER" in e for e in errors_mocked)

    # Incomplete checks rejected
    incomplete_checks = dict(fake_checks)
    incomplete_checks["timeout_forced_cleanup"] = {
        "name": "timeout_forced_cleanup", "status": "NOT_RUN", "duration_seconds": 0.0, "summary": "skipped",
    }
    errors_incomplete = validate_certification_report_completeness(
        {
            "status": "PASS",
            "execution_mode": "LIVE_DOCKER",
            "live_certification_verified": True,
            "image_digest": VALID_IMG_DIGEST,
            "checks": incomplete_checks,
        }
    )
    assert any("timeout_forced_cleanup" in e for e in errors_incomplete)

    # Also verify harness.run() with subproc_run never passes even when checks 1..10 succeed
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaFakeSecretKey999")
    rep, priv = G4CertificationHarness(
        workspace_root=tmp_path, dockerfile_path=df_path, provenance_path=prov_path,
        subproc_run=_make_mock_docker_runner(),
    ).run()
    assert rep.checks["phase2a_phase2b_separation"].status == CertificationStatus.PASS
    assert rep.checks["timeout_forced_cleanup"].status == CertificationStatus.PASS
    assert rep.status == CertificationStatus.BLOCKED
    assert rep.live_certification_verified is False
    assert rep.execution_mode == "MOCKED_TEST"
    assert rep.checks["live_execution_authenticity"].status == CertificationStatus.BLOCKED

    # Public JSON & Markdown reports contain zero secrets or private traces
    out_d = tmp_path / "pub_cert"
    priv_d = tmp_path / "priv_cert"
    j_p, md_p, p_p = write_certification_reports(rep, priv, output_dir=out_d, private_dir=priv_d)
    assert j_p.is_file() and md_p.is_file() and p_p.is_file()
    pub_text = j_p.read_text(encoding="utf-8") + md_p.read_text(encoding="utf-8")
    assert "AIzaFakeSecretKey999" not in pub_text
    assert "CERT_REF_CANARY_9911" not in pub_text
    assert "CERT_PRIVATE_TEST_CANARY_8822" not in pub_text


def test_cert_cli_commands_fail_closed_when_docker_absent(tmp_path: Path, capsys, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name, **kw: None if name == "docker" else name)
    out_d = tmp_path / "cli_cert_out"
    priv_d = tmp_path / "cli_cert_priv"

    code = cli_main(
        [
            "certify-g4",
            "--output-dir", str(out_d),
            "--private-dir", str(priv_d),
            "--json",
        ]
    )
    assert code == 2
    out_json = json.loads(capsys.readouterr().out)
    assert out_json["status"] == "BLOCKED"
    assert out_json["live_certification_verified"] is False
    assert (out_d / "g4_certification_report.json").is_file()
    assert (out_d / "g4_certification_summary.md").is_file()


def test_cert_clean_linux_build_image_flow_intake_check_digest_mismatch_and_tmpfs(tmp_path: Path):
    """Verifies clean build_image flow without importing scripts/, missing intake fail, digest mismatch, and /tmp env."""
    from task_factory.git import run_git as _run_git
    from task_factory.validation.blind_sandbox import DockerG4SandboxRunner

    df_path, prov_path = _write_approved_dockerfile_and_prov(tmp_path)
    out_prov = tmp_path / "out_prov.json"

    # 1. Container tmpfs env points HOME and TMPDIR to /tmp (exists inside ephemeral tmpfs)
    runner_args = DockerG4SandboxRunner().build_docker_run_args(
        container_name="tmp_probe", mode="probe", repo_dir=None, command_args=("python", "--version"),
    )
    assert "HOME=/tmp" in runner_args
    assert "TMPDIR=/tmp" in runner_args

    # 2. Missing intake_dir during --build-image fails closed with actionable intake guidance
    rep_no_intake, _ = G4CertificationHarness(
        workspace_root=tmp_path,
        intake_dir=tmp_path / "missing_intake" / "click",
        dockerfile_path=df_path,
        provenance_path=out_prov,
        build_image=True,
        base_image_digest=VALID_BASE_DIGEST,
        subproc_run=_make_mock_docker_runner(),
    ).run()
    assert rep_no_intake.status == CertificationStatus.FAIL
    assert "repomind intake" in rep_no_intake.checks["image_provenance_and_digest"].summary

    # 3. Successful --build-image produces provenance via task_factory.validation.g4_image & verifies built image
    intake_dir = tmp_path / "intake" / "click"
    (intake_dir / "src" / "click").mkdir(parents=True)
    (intake_dir / "src" / "click" / "__init__.py").write_text("x = 1\n", encoding="utf-8")
    _run_git(["init", "-b", "main"], cwd=intake_dir)
    _run_git(["config", "user.email", "c@example.com"], cwd=intake_dir)
    _run_git(["config", "user.name", "C"], cwd=intake_dir)
    _run_git(["add", "."], cwd=intake_dir)
    _run_git(["commit", "-m", "base"], cwd=intake_dir)
    real_sha = _run_git(["rev-parse", "HEAD"], cwd=intake_dir).stdout.strip()

    base_mock = _make_mock_docker_runner()

    def _build_ok_run(args: List[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        if args and args[0] == "docker" and len(args) > 1 and args[1] == "build":
            assert "--build-arg" in args and f"BASE_IMAGE_DIGEST={VALID_BASE_DIGEST}" in args
            return subprocess.CompletedProcess(args, 0, stdout="built ok\n", stderr="")
        return base_mock(args, **kw)

    rep_built, _ = G4CertificationHarness(
        workspace_root=tmp_path,
        intake_dir=intake_dir,
        dockerfile_path=df_path,
        provenance_path=out_prov,
        build_image=True,
        base_commit=real_sha,
        base_image_digest=VALID_BASE_DIGEST,
        expected_image_digest=VALID_IMG_DIGEST,
        subproc_run=_build_ok_run,
    ).run()
    assert rep_built.checks["image_provenance_and_digest"].status == CertificationStatus.PASS
    assert rep_built.checks["phase2a_phase2b_separation"].status == CertificationStatus.PASS
    assert out_prov.is_file()

    # 4. --build-image with mismatched --expected-image-digest must FAIL closed
    rep_mismatch, _ = G4CertificationHarness(
        workspace_root=tmp_path,
        intake_dir=intake_dir,
        dockerfile_path=df_path,
        provenance_path=tmp_path / "out_prov2.json",
        build_image=True,
        base_commit=real_sha,
        base_image_digest=VALID_BASE_DIGEST,
        expected_image_digest="sha256:" + "9" * 64,
        subproc_run=_build_ok_run,
    ).run()
    assert rep_mismatch.status == CertificationStatus.FAIL
    assert rep_mismatch.checks["image_provenance_and_digest"].status == CertificationStatus.FAIL


def test_cert_scripts_executable_from_scripts_cwd_without_repo_root_syspath(tmp_path: Path):
    """Runs scripts/certify_g4_docker.py from cwd=scripts/ with clean env to prove no `scripts` package import error."""
    import os
    import sys

    scripts_dir = Path("scripts").resolve()
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    out_dir = tmp_path / "subproc_pub"
    priv_dir = tmp_path / "subproc_priv"

    proc = subprocess.run(
        [
            sys.executable,
            "certify_g4_docker.py",
            "--workspace", str(tmp_path),
            "--output-dir", str(out_dir),
            "--private-dir", str(priv_dir),
            "--json",
        ],
        cwd=str(scripts_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        shell=False,
    )
    assert proc.returncode in (0, 1, 2), f"Unexpected crash: {proc.stderr}"
    assert "ModuleNotFoundError" not in proc.stderr
    data = json.loads(proc.stdout)
    assert data["status"] in ("BLOCKED", "FAIL")
    assert data["live_certification_verified"] is False


def test_cert_posix_container_chmod_simulation_does_not_fail_phase2a_phase2b(tmp_path: Path, monkeypatch):
    """Simulates Linux UID 65534 host-mount chmod (0o644->0o666) during Phase 1 on any OS."""
    import task_factory.validation.blind_patch as bp
    from task_factory.validation.blind_patch import ManifestEntry

    orig_capture = bp.WorkspaceManifestAuditor.capture_manifest

    def _sim_posix_capture(root: Path) -> Dict[str, ManifestEntry]:
        manifest = orig_capture(root)
        if root.name == "blind_ws":
            return {
                k: ManifestEntry(
                    rel_path=v.rel_path,
                    kind=v.kind,
                    size=v.size,
                    sha256=v.sha256,
                    mode=0o777 if v.kind == "dir" else ((v.mode | 0o666) & 0o777),
                    nlink=v.nlink,
                )
                for k, v in manifest.items()
            }
        if root.name == "clean_base":
            return {
                k: ManifestEntry(
                    rel_path=v.rel_path,
                    kind=v.kind,
                    size=v.size,
                    sha256=v.sha256,
                    mode=0o755 if v.kind == "dir" else 0o644,
                    nlink=v.nlink,
                )
                for k, v in manifest.items()
            }
        return manifest

    monkeypatch.setattr(bp.WorkspaceManifestAuditor, "capture_manifest", staticmethod(_sim_posix_capture))
    df_path, prov_path = _write_approved_dockerfile_and_prov(tmp_path)
    rep, _ = G4CertificationHarness(
        workspace_root=tmp_path,
        dockerfile_path=df_path,
        provenance_path=prov_path,
        subproc_run=_make_mock_docker_runner(),
    ).run()
    assert rep.checks["phase2a_phase2b_separation"].status == CertificationStatus.PASS


def test_cert_phase2a_phase2b_cleanup_handles_eperm_on_pass_and_fail_paths(tmp_path: Path, monkeypatch):
    """Regresses Linux UID 65534 `[Errno 1] Operation not permitted: 8` temp cleanup on pass & fail paths."""
    import errno
    import os as _real_os
    import shutil as _real_shutil
    import tempfile as _real_tempfile

    for fail_phase2a in (False, True):
        created_g4_dirs: List[Path] = []
        cleanup_containers: List[List[str]] = []
        rm_containers: List[str] = []
        driver_cmds: List[List[str]] = []
        reclaimed_paths: set[Path] = set()
        orig_mkdtemp = _real_tempfile.mkdtemp
        orig_rmtree = _real_shutil.rmtree

        def _track_mkdtemp(*args, **kwargs):
            p = Path(orig_mkdtemp(*args, **kwargs))
            if p.name.startswith(("g4_stage_", "g4_cert_e2e_", "g4_phase2a_ctrl_", "g4_phase2b_ctrl_", "g4_rpc_mount_")):
                created_g4_dirs.append(p)
            return str(p)

        def _sim_eperm_rmtree(path, *args, **kwargs):
            target = Path(path)
            if target.name.startswith("g4_stage_") and target.resolve() not in reclaimed_paths:
                onexc = kwargs.get("onexc")
                if onexc is not None:
                    onexc(_real_os.unlink, 8, PermissionError(errno.EPERM, "Operation not permitted", 8))
                    return
                raise PermissionError(errno.EPERM, "Operation not permitted", 8)
            return orig_rmtree(path, *args, **kwargs)

        base_mock = _make_mock_docker_runner(phase2a_node_fail=fail_phase2a)

        def _spy_docker_run(args: List[str], **kw: Any) -> subprocess.CompletedProcess[str]:
            if args[:2] == ["docker", "rm"]:
                rm_containers.append(args[-1])
                return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
            if args[:2] == ["docker", "run"]:
                if any("/cleanup_target:rw" in a for a in args):
                    cleanup_containers.append(list(args))
                    mnt = [a for a in args if a.endswith(":/cleanup_target:rw")][0]
                    reclaimed_paths.add(Path(mnt.rsplit(":/cleanup_target:rw", 1)[0]).resolve())
                    return subprocess.CompletedProcess(args, 0, stdout="", stderr="")
                if "/verifier_driver/pytest_node_driver.py" in args:
                    driver_cmds.append(list(args))
            return base_mock(args, **kw)

        case_ws = tmp_path / f"case_{fail_phase2a}"
        case_ws.mkdir()
        with monkeypatch.context() as mp:
            mp.setattr("task_factory.validation.blind_sandbox.tempfile.mkdtemp", _track_mkdtemp)
            mp.setattr("task_factory.validation.blind_sandbox.shutil.rmtree", _sim_eperm_rmtree)

            df_path, prov_path = _write_approved_dockerfile_and_prov(case_ws)
            rep, _ = G4CertificationHarness(
                workspace_root=case_ws,
                dockerfile_path=df_path,
                provenance_path=prov_path,
                subproc_run=_spy_docker_run,
            ).run()

        expected = CertificationStatus.FAIL if fail_phase2a else CertificationStatus.PASS
        assert rep.checks["phase2a_phase2b_separation"].status == expected, rep.checks["phase2a_phase2b_separation"].summary
        assert "Operation not permitted" not in rep.checks["phase2a_phase2b_separation"].summary
        assert len(cleanup_containers) >= 1
        for ccmd in cleanup_containers:
            assert "--user" in ccmd and ccmd[ccmd.index("--user") + 1] == "65534:65534"
            assert "--network=none" in ccmd
            assert "--cap-drop=ALL" in ccmd
            assert "--security-opt=no-new-privileges:true" in ccmd
            cname = ccmd[ccmd.index("--name") + 1]
            assert cname in rm_containers
        assert len(driver_cmds) == 2
        for dcmd in driver_cmds:
            idx = dcmd.index("/verifier_driver/pytest_node_driver.py")
            assert "-I" in dcmd[:idx] and "-B" in dcmd[:idx]
        assert created_g4_dirs
        assert all(not d.exists() for d in created_g4_dirs)
