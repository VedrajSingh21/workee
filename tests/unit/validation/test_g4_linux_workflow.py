"""Structural, security, and fail-closed validation tests for .github/workflows/g4-linux-certification.yml."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "g4-linux-certification.yml"
DOCKERFILE_PATH = REPO_ROOT / "docker" / "g4" / "Dockerfile.g4"

SHA_PIN_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}$")
VALID_BASE_DIGEST = "sha256:" + ("1" * 64)
VALID_IMAGE_DIGEST = "sha256:" + ("2" * 64)


def _load_workflow() -> Dict[str, Any]:
    assert WORKFLOW_PATH.is_file(), f"Missing workflow file: {WORKFLOW_PATH}"
    data = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _extract_validation_script(wf: Dict[str, Any]) -> str:
    steps = wf["jobs"]["g4-linux-certification"]["steps"]
    step = next(s for s in steps if s.get("name") == "Fail-closed validation of G4 certification result and provenance")
    run_cmd = step["run"]
    start_marker = "<< 'EOF'\n"
    end_marker = "\nEOF"
    start_idx = run_cmd.find(start_marker)
    end_idx = run_cmd.rfind(end_marker)
    assert start_idx != -1 and end_idx != -1, "Missing EOF markers in validation step"
    raw = run_cmd[start_idx + len(start_marker) : end_idx]
    # Strip YAML block indentation (10 spaces inside step run block)
    lines = raw.splitlines()
    non_empty = [line for line in lines if line.strip()]
    indent = min(len(line) - len(line.lstrip(" ")) for line in non_empty)
    return "\n".join(line[indent:] if len(line) >= indent else "" for line in lines)


def test_g4_workflow_yaml_and_security_invariants() -> None:
    raw_text = WORKFLOW_PATH.read_text(encoding="utf-8")
    wf = _load_workflow()

    # 1. Manual workflow_dispatch trigger ONLY
    triggers = wf.get("on")
    assert isinstance(triggers, dict)
    assert set(triggers.keys()) == {"workflow_dispatch"}

    # 2. Least-privilege workflow permissions
    assert wf.get("permissions") == {"contents": "read"}

    # 3. Job runner, timeout, and no privilege escalation
    jobs = wf.get("jobs") or {}
    assert set(jobs.keys()) == {"g4-linux-certification"}
    job = jobs["g4-linux-certification"]
    assert job.get("runs-on") == "ubuntu-latest"
    timeout_minutes = job.get("timeout-minutes")
    assert isinstance(timeout_minutes, int) and 5 <= timeout_minutes <= 60

    steps = job.get("steps") or []
    assert len(steps) >= 9

    # 4. Every third-party action pinned to full 40-char commit SHA
    uses_steps = [s for s in steps if "uses" in s]
    assert len(uses_steps) == 3
    for s in uses_steps:
        assert SHA_PIN_RE.match(s["uses"]), f"Action not pinned to full 40-char commit SHA: {s['uses']!r}"

    # Checkout must not persist credentials
    checkout_step = uses_steps[0]
    assert checkout_step["uses"].startswith("actions/checkout@")
    assert checkout_step.get("with", {}).get("persist-credentials") is False

    # Setup Python must be >= 3.12
    py_step = uses_steps[1]
    assert py_step["uses"].startswith("actions/setup-python@")
    assert str(py_step.get("with", {}).get("python-version")) == "3.12"

    # 5. Artifact upload allowlist contains ONLY the two sanitized public files
    upload_step = next(s for s in steps if s.get("name") == "Upload sanitized public G4 certification artifacts")
    assert upload_step.get("if") == "always()"
    upload_paths = [p.strip() for p in str(upload_step["with"]["path"]).splitlines() if p.strip()]
    assert upload_paths == [
        "workspace/validation/g4_certification_public/g4_certification_report.json",
        "workspace/validation/g4_certification_public/g4_certification_summary.md",
    ]
    joined_paths = "\n".join(upload_paths)
    assert "private" not in joined_paths
    assert "g4_private.json" not in joined_paths

    # 6. No privileged container flags or env dumps in workflow source
    assert "--privileged" not in raw_text
    assert "/var/run/docker.sock" not in raw_text
    assert "printenv" not in raw_text
    assert "934813e4d421071a1b3db3973c02fe2721359a6e" in raw_text


def _write_valid_cert_outputs(work_dir: Path) -> Path:
    from task_factory.validation.g4_certification import REQUIRED_CERTIFICATION_CHECKS

    pub_dir = work_dir / "workspace" / "validation" / "g4_certification_public"
    pub_dir.mkdir(parents=True, exist_ok=True)
    df_hash = hashlib.sha256(DOCKERFILE_PATH.read_bytes()).hexdigest()

    report = {
        "cert_run_id": "g4cert_20261202_abc123",
        "timestamp_utc": "2026-12-02T00:00:00Z",
        "status": "PASS",
        "live_certification_verified": True,
        "execution_mode": "LIVE_DOCKER",
        "platform": "Linux-x86_64",
        "docker_version": "27.1.1",
        "docker_os_type": "linux",
        "image_ref": "coding-task-factory-g4-base:click-934813e4",
        "image_digest": VALID_IMAGE_DIGEST,
        "base_image_digest": VALID_BASE_DIGEST,
        "dockerfile_sha256": df_hash,
        "executed_commands": [],
        "checks": {
            name: {
                "name": name,
                "status": "PASS",
                "duration_seconds": 0.1,
                "summary": "ok",
                "command": "",
                "details": {},
            }
            for name in REQUIRED_CERTIFICATION_CHECKS
        },
        "failure_diagnostics": [],
        "private_evidence_ref": "g4_private.json",
    }
    report_path = pub_dir / "g4_certification_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    (pub_dir / "g4_certification_summary.md").write_text("# Summary\nPASS\n", encoding="utf-8")
    (work_dir / "workspace" / "validation" / "g4_image_provenance.json").write_text(
        json.dumps(
            {
                "base_image_digest": VALID_BASE_DIGEST,
                "image_id": VALID_IMAGE_DIGEST,
                "dockerfile_sha256": df_hash,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return report_path


def _run_embedded_validator(script_code: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    import os

    env = {
        "PATH": os.environ.get("PATH", "") if os.name != "nt" else "",
        "PYTHONPATH": str((REPO_ROOT / "src").resolve()),
        "EXPECTED_BASE_DIGEST": VALID_BASE_DIGEST,
        "EXPECTED_IMAGE_DIGEST": VALID_IMAGE_DIGEST,
    }
    if os.name == "nt" and "SYSTEMROOT" in os.environ:
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    return subprocess.run(
        [sys.executable, "-c", script_code],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_g4_workflow_fail_closed_validation_script_positive(tmp_path: Path) -> None:
    wf = _load_workflow()
    script_code = _extract_validation_script(wf)
    _write_valid_cert_outputs(tmp_path)

    res = _run_embedded_validator(script_code, tmp_path)
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"
    assert "SUCCESS: Verified LIVE_DOCKER G4 certification" in res.stdout


@pytest.mark.parametrize(
    "mutation",
    [
        "mocked_mode",
        "live_verified_false",
        "status_blocked",
        "missing_check",
        "digest_mismatch",
        "provenance_mismatch",
        "missing_summary",
    ],
)
def test_g4_workflow_fail_closed_validation_script_rejects_invalid(tmp_path: Path, mutation: str) -> None:
    wf = _load_workflow()
    script_code = _extract_validation_script(wf)
    report_path = _write_valid_cert_outputs(tmp_path)
    report = json.loads(report_path.read_text(encoding="utf-8"))

    if mutation == "mocked_mode":
        report["execution_mode"] = "MOCKED_TEST"
    elif mutation == "live_verified_false":
        report["live_certification_verified"] = False
    elif mutation == "status_blocked":
        report["status"] = "BLOCKED"
    elif mutation == "missing_check":
        del report["checks"]["timeout_forced_cleanup"]
    elif mutation == "digest_mismatch":
        report["image_digest"] = "sha256:" + ("f" * 64)
    elif mutation == "provenance_mismatch":
        prov_path = tmp_path / "workspace" / "validation" / "g4_image_provenance.json"
        prov = json.loads(prov_path.read_text(encoding="utf-8"))
        prov["image_id"] = "sha256:" + ("9" * 64)
        prov_path.write_text(json.dumps(prov), encoding="utf-8")
    elif mutation == "missing_summary":
        (report_path.parent / "g4_certification_summary.md").unlink()

    report_path.write_text(json.dumps(report), encoding="utf-8")

    res = _run_embedded_validator(script_code, tmp_path)
    assert res.returncode != 0, f"Expected non-zero exit for mutation={mutation}, got 0"
