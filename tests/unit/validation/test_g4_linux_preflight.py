"""Offline unit tests for scripts/preflight_g4_linux.sh."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
PREFLIGHT_SCRIPT = REPO_ROOT / "scripts" / "preflight_g4_linux.sh"
VALID_BASE_DIGEST = "sha256:" + ("a" * 64)
VALID_IMAGE_DIGEST = "sha256:" + ("b" * 64)


def _probe_bash(candidate: Path) -> Path:
    """Verify a discovered bash executable can actually initialize and run a command."""
    try:
        res = subprocess.run(
            [str(candidate), "-c", "true"],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        pytest.skip(f"Bash executable {candidate} failed to start: {exc}")
    if res.returncode != 0:
        detail = (res.stderr or res.stdout or f"exit code {res.returncode}").strip()
        pytest.skip(f"Bash executable {candidate} cannot initialize in this environment: {detail}")
    return candidate


def _find_bash() -> Path:
    """Return a working non-WSL bash executable across Linux and Windows."""
    if os.name == "nt":
        for candidate in (
            Path(r"C:\Program Files\Git\bin\bash.exe"),
            Path(r"C:\Program Files\Git\usr\bin\bash.exe"),
        ):
            if candidate.is_file():
                return _probe_bash(candidate)
        which_bash = shutil.which("bash")
        if which_bash and "system32" not in which_bash.lower():
            return _probe_bash(Path(which_bash))
        pytest.skip("Git Bash not available on Windows")
    which_bash = shutil.which("bash")
    if which_bash:
        return _probe_bash(Path(which_bash))
    pytest.skip("bash not available on host")


def _write_lf_executable(path: Path, content: str) -> None:
    path.write_bytes(content.replace("\r\n", "\n").encode("utf-8"))
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_toolchain(
    tmp_path: Path,
    *,
    os_name: str = "Linux",
    python_version: Optional[str] = "3.12.14",
    include_docker: bool = True,
    docker_daemon_ok: bool = True,
    docker_ostype: str = "linux",
) -> tuple[Path, Path]:
    """Create deterministic fake uname/python3/docker binaries in an isolated dir."""
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir(parents=True, exist_ok=True)

    _write_lf_executable(
        fakebin / "uname",
        f"""#!/usr/bin/env bash
if [[ "${{1:-}}" == "-m" ]]; then
  echo "x86_64"
else
  echo "{os_name}"
fi
""",
    )

    python_bin = fakebin / "python3"
    if python_version is not None:
        parts = python_version.split(".")
        major, minor, micro = int(parts[0]), int(parts[1]), int(parts[2])
        ok = (major, minor) >= (3, 12)
        real_py = Path(os.sys.executable).as_posix()
        _write_lf_executable(
            python_bin,
            f"""#!/usr/bin/env bash
if [[ "${{1:-}}" == "-c" ]]; then
  echo "{python_version}"
  {"exit 0" if ok else "exit 1"}
fi
exec "{real_py}" "$@"
""",
        )

    if include_docker:
        _write_lf_executable(
            fakebin / "docker",
            f"""#!/usr/bin/env bash
if [[ "${{1:-}}" == "--version" ]]; then
  echo "Docker version 27.1.1, build 6312585"
  exit 0
fi
if [[ "${{1:-}}" == "info" ]]; then
  {"exit 1" if not docker_daemon_ok else ""}
  if [[ "${{2:-}}" == "--format" ]]; then
    echo "{docker_ostype}"
  else
    echo "Server Version: 27.1.1"
  fi
  exit 0
fi
exit 0
""",
        )

    # Minimal POSIX fallback bin dir containing coreutils needed by preflight without leaking system docker/python
    bash_path = _find_bash()
    sys_bin = bash_path.parent
    return fakebin, sys_bin


def _create_fake_repo(tmp_path: Path, *, include_intake: bool = True, include_dockerfile: bool = True) -> tuple[Path, Path]:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True, exist_ok=True)
    (repo / "docker" / "g4").mkdir(parents=True, exist_ok=True)
    (repo / "pyproject.toml").write_text('[project]\nname = "coding-task-factory"\n', encoding="utf-8")
    (repo / "scripts" / "build_g4_image.py").write_text("# stub\n", encoding="utf-8")
    (repo / "scripts" / "certify_g4_docker.py").write_text("# stub\n", encoding="utf-8")
    if include_dockerfile:
        (repo / "docker" / "g4" / "Dockerfile.g4").write_text("FROM python@sha256:000\n", encoding="utf-8")
    intake = repo / "workspace" / "intake" / "click"
    if include_intake:
        intake.mkdir(parents=True, exist_ok=True)
        (intake / "pyproject.toml").write_text('[project]\nname = "click"\n', encoding="utf-8")
    return repo, intake


def _run_preflight(
    args: List[str],
    *,
    fakebin: Path,
    sys_bin: Path,
    extra_env: Optional[Dict[str, str]] = None,
) -> subprocess.CompletedProcess[str]:
    bash_path = _find_bash()
    env = os.environ.copy()
    # Put fakebin first, then Git/system usr/bin; avoid picking up real host python/docker
    usr_bin = sys_bin.parent / "usr" / "bin"
    path_parts = [str(fakebin), str(sys_bin)]
    if usr_bin.is_dir():
        path_parts.append(str(usr_bin))
    env["PATH"] = os.pathsep.join(path_parts)
    env.pop("BASE_IMAGE_DIGEST", None)
    env.pop("TASK_FACTORY_G4_IMAGE_DIGEST", None)
    env.pop("PYTHON_BIN", None)
    env.pop("DOCKER_BIN", None)
    env["UNAME_BIN"] = (fakebin / "uname").as_posix()
    if extra_env:
        env.update(extra_env)

    script_arg = PREFLIGHT_SCRIPT.as_posix() if os.name == "nt" else str(PREFLIGHT_SCRIPT)
    return subprocess.run(
        [str(bash_path), script_arg, *args],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def test_preflight_shell_syntax_and_lf_endings() -> None:
    assert PREFLIGHT_SCRIPT.is_file()
    raw = PREFLIGHT_SCRIPT.read_bytes()
    assert b"\r" not in raw, "Shell script must use LF endings only for Linux compatibility"
    assert raw.startswith(b"#!/usr/bin/env bash\n")

    bash_path = _find_bash()
    script_arg = PREFLIGHT_SCRIPT.as_posix() if os.name == "nt" else str(PREFLIGHT_SCRIPT)
    res = subprocess.run([str(bash_path), "-n", script_arg], capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr


def test_preflight_passes_when_all_linux_prerequisites_satisfied(tmp_path: Path) -> None:
    fakebin, sys_bin = _make_fake_toolchain(tmp_path)
    repo, intake = _create_fake_repo(tmp_path)
    prov = tmp_path / "g4_image_provenance.json"
    prov.write_text(
        json.dumps({"base_image_digest": VALID_BASE_DIGEST, "image_id": VALID_IMAGE_DIGEST}),
        encoding="utf-8",
    )

    res = _run_preflight(
        [
            "--repo-root",
            repo.as_posix(),
            "--intake-dir",
            intake.as_posix(),
            "--require-digest",
            "--base-image-digest",
            VALID_BASE_DIGEST,
            "--expected-image-digest",
            VALID_IMAGE_DIGEST,
            "--provenance-path",
            prov.as_posix(),
        ],
        fakebin=fakebin,
        sys_bin=sys_bin,
    )
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"
    assert "G4 LINUX PREFLIGHT PASSED" in res.stdout


@pytest.mark.parametrize(
    "case,expected_fragment",
    [
        ("non_linux_os", "[FAIL] os_linux:"),
        ("python_too_old", "[FAIL] python_version:"),
        ("python_missing", "[FAIL] python_version:"),
        ("docker_cli_missing", "[FAIL] docker_cli:"),
        ("docker_daemon_down", "[FAIL] docker_daemon:"),
        ("docker_windows_ostype", "[FAIL] docker_ostype:"),
        ("missing_dockerfile", "[FAIL] repo_paths:"),
        ("missing_intake", "[FAIL] intake_path:"),
        ("missing_required_digest", "[FAIL] image_digest:"),
        ("mutable_tag_rejected", "Refusing mutable image tag"),
        ("provenance_mismatch", "[FAIL] image_digest (provenance):"),
    ],
)
def test_preflight_missing_or_invalid_prerequisites_fail_closed(
    tmp_path: Path, case: str, expected_fragment: str
) -> None:
    os_name = "Windows_NT" if case == "non_linux_os" else "Linux"
    if case == "python_too_old":
        py_ver: Optional[str] = "3.11.9"
    elif case == "python_missing":
        py_ver = None
    else:
        py_ver = "3.12.14"

    fakebin, sys_bin = _make_fake_toolchain(
        tmp_path,
        os_name=os_name,
        python_version=py_ver,
        include_docker=(case != "docker_cli_missing"),
        docker_daemon_ok=(case != "docker_daemon_down"),
        docker_ostype="windows" if case == "docker_windows_ostype" else "linux",
    )
    repo, intake = _create_fake_repo(
        tmp_path,
        include_intake=(case != "missing_intake"),
        include_dockerfile=(case != "missing_dockerfile"),
    )

    args = ["--repo-root", repo.as_posix(), "--intake-dir", intake.as_posix()]
    if case == "python_missing":
        args.extend(["--python-bin", "nonexistent_python312_bin"])
    elif case == "docker_cli_missing":
        args.extend(["--docker-bin", "nonexistent_docker_cli"])
    elif case == "missing_required_digest":
        args.append("--require-digest")
    elif case == "mutable_tag_rejected":
        args.extend(["--require-digest", "--base-image-digest", "python:3.12-slim"])
    elif case == "provenance_mismatch":
        prov = tmp_path / "g4_image_provenance.json"
        prov.write_text(
            json.dumps({"base_image_digest": VALID_BASE_DIGEST, "image_id": VALID_IMAGE_DIGEST}),
            encoding="utf-8",
        )
        wrong_digest = "sha256:" + ("c" * 64)
        args.extend(
            [
                "--require-digest",
                "--expected-image-digest",
                wrong_digest,
                "--provenance-path",
                prov.as_posix(),
            ]
        )

    res = _run_preflight(args, fakebin=fakebin, sys_bin=sys_bin)
    assert res.returncode != 0
    combined = res.stdout + "\n" + res.stderr
    assert expected_fragment in combined, combined


def test_preflight_skip_intake_check_flag_works(tmp_path: Path) -> None:
    fakebin, sys_bin = _make_fake_toolchain(tmp_path)
    repo, intake = _create_fake_repo(tmp_path, include_intake=False)

    res = _run_preflight(
        ["--repo-root", repo.as_posix(), "--intake-dir", intake.as_posix(), "--skip-intake-check"],
        fakebin=fakebin,
        sys_bin=sys_bin,
    )
    assert res.returncode == 0, res.stderr
    assert "Skipped via --skip-intake-check" in res.stdout
