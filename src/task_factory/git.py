"""
Safe, isolated Git subprocess operations for Coding Task Factory.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from task_factory.errors import GitOperationError, GitTimeoutError

_CREDENTIAL_PATTERN = re.compile(r"://([^:@\s]+):([^@\s]+)@")


def _sanitize_git_arg(arg: str) -> str:
    """Masks embedded credentials in command arguments."""
    return _CREDENTIAL_PATTERN.sub(r"://\1:***@", arg)


def run_git(
    args: list[str],
    cwd: Path | None = None,
    timeout: float = 120.0,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """
    Executes a Git command as an isolated subprocess.

    Safety invariants:
    - shell=False is strictly enforced.
    - Argument arrays must be non-empty strings.
    - Execution is bounded by an explicit timeout.
    - Credentials are redacted from error reporting.
    """
    cmd = ["git", *args]
    sanitized_cmd = [_sanitize_git_arg(a) for a in cmd]

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise GitTimeoutError(sanitized_cmd, timeout) from exc
    except OSError as exc:
        raise GitOperationError(sanitized_cmd, -1, f"Failed to execute git process: {exc}") from exc

    if check and proc.returncode != 0:
        raise GitOperationError(sanitized_cmd, proc.returncode, proc.stderr, proc.stdout)

    return proc


def get_git_version() -> str:
    """Returns the installed Git version string."""
    proc = run_git(["--version"], timeout=10.0)
    return proc.stdout.strip()


def is_valid_git_repository(directory: Path) -> bool:
    """Checks if a directory is an initialized, valid Git working tree."""
    if not directory.is_dir() or not (directory / ".git").exists():
        return False

    proc = run_git(["rev-parse", "--is-inside-work-tree"], cwd=directory, timeout=10.0, check=False)
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def get_origin_url(directory: Path) -> str:
    """Retrieves the configured remote origin URL for a repository."""
    proc = run_git(["config", "--get", "remote.origin.url"], cwd=directory, timeout=10.0, check=False)
    if proc.returncode != 0 or not proc.stdout.strip():
        # Fallback to git remote get-url
        proc = run_git(["remote", "get-url", "origin"], cwd=directory, timeout=10.0)
    return proc.stdout.strip()


def clone_repository(repo_url: str, target_dir: Path, timeout: float = 300.0) -> None:
    """
    Clones a remote repository without checking out branch HEAD.

    Using --no-checkout prevents touching working tree files before checking out
    the verified immutable commit.
    """
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    run_git(["clone", "--no-checkout", repo_url, str(target_dir)], timeout=timeout)


def fetch_origin(repo_dir: Path, timeout: float = 300.0) -> None:
    """Fetches updates and commits from remote origin."""
    run_git(["fetch", "origin"], cwd=repo_dir, timeout=timeout)


def checkout_commit_detached(repo_dir: Path, commit_sha: str, timeout: float = 60.0) -> None:
    """Checks out an exact immutable commit in detached HEAD mode."""
    run_git(["checkout", "--detach", commit_sha], cwd=repo_dir, timeout=timeout)


def get_head_commit_sha(repo_dir: Path) -> str:
    """Returns the current HEAD commit full 40-character SHA."""
    proc = run_git(["rev-parse", "HEAD"], cwd=repo_dir, timeout=10.0)
    return proc.stdout.strip().lower()


def is_detached_head(repo_dir: Path) -> bool:
    """
    Verifies that the repository is in a detached HEAD state.

    `git symbolic-ref -q HEAD` exits with non-zero status when HEAD is detached.
    """
    proc = run_git(["symbolic-ref", "-q", "HEAD"], cwd=repo_dir, timeout=10.0, check=False)
    return proc.returncode != 0


def is_working_tree_clean(
    repo_dir: Path,
    ignored_files: tuple[str, ...] = ("provenance.json",),
) -> bool:
    """
    Checks if the Git working tree has no uncommitted changes, staged changes,
    or untracked files. Excludes specified files (e.g. provenance.json).
    """
    proc = run_git(["status", "--porcelain", "-uall"], cwd=repo_dir, timeout=10.0)
    lines: list[str] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        # Format is XY PATH (or XY "PATH")
        path_part = line[3:].strip().strip('"')
        if path_part in ignored_files or any(
            path_part.endswith(f"/{f}") or path_part == f for f in ignored_files
        ):
            continue
        lines.append(line)
    return len(lines) == 0
