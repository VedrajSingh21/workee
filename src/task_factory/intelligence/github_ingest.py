"""
Strict GitHub URL validation and ephemeral sandboxed repository ingestion.

Only accepts `https://github.com/<owner>/<repo>` URLs (rejecting `file://`,
`ssh://`, `http://`, `ext::`, and credential-bearing URLs) and strips `.git/hooks`
immediately after shallow cloning.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Tuple

from task_factory.agent.knowledge_models import redact_secrets_in_text

_GITHUB_HTTPS_RE = re.compile(
    r"^https://github\.com/([A-Za-z0-9](?:[A-Za-z0-9._-]{0,98}[A-Za-z0-9])?)/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$"
)


class GitHubIngestError(ValueError):
    """Raised when a GitHub URL is invalid or sandboxed cloning fails."""


def is_github_url(target: str) -> bool:
    """Return True if target looks like a URL scheme (http/https/git/ssh/file/ext)."""
    lower = target.strip().lower()
    return any(
        lower.startswith(prefix)
        for prefix in ("http://", "https://", "git://", "ssh://", "file://", "ext::", "git@")
    )


def validate_github_url(url: str) -> Tuple[str, str, str]:
    """
    Strictly validate a public HTTPS GitHub repository URL.

    Returns (canonical_clone_url, owner, repo).
    Raises GitHubIngestError for any non-HTTPS, non-GitHub, or unsafe URL.
    """
    cleaned = url.strip()
    if not cleaned or "\x00" in cleaned:
        raise GitHubIngestError("GitHub URL is empty or contains invalid characters.")
    if "@" in cleaned:
        raise GitHubIngestError("GitHub URL must not contain embedded credentials or SSH user syntax.")

    match = _GITHUB_HTTPS_RE.match(cleaned)
    if not match:
        raise GitHubIngestError(
            "Only standard 'https://github.com/<owner>/<repo>' URLs are supported."
        )

    owner, repo = match.group(1), match.group(2)
    if ".." in owner or ".." in repo:
        raise GitHubIngestError("GitHub URL contains invalid path traversal sequence.")

    canonical = f"https://github.com/{owner}/{repo}.git"
    return canonical, owner, repo


def _strip_git_hooks(repo_dir: Path) -> None:
    """Remove all git hooks from a cloned repository so none can execute."""
    hooks_dir = repo_dir / ".git" / "hooks"
    if hooks_dir.is_dir():
        shutil.rmtree(hooks_dir, ignore_errors=True)


@contextmanager
def clone_github_sandbox(
    url: str,
    timeout_seconds: float = 180.0,
) -> Iterator[Tuple[Path, str, str]]:
    """
    Shallow-clone a validated GitHub repository into an ephemeral temp directory.

    Yields (repo_path, owner, repo_name) and removes the temp directory on exit.
    """
    canonical_url, owner, repo = validate_github_url(url)
    git_bin = shutil.which("git")
    if not git_bin:
        raise GitHubIngestError("Git executable was not found on PATH.")

    with tempfile.TemporaryDirectory(prefix="workee_quality_") as tmp_dir:
        dest = Path(tmp_dir) / repo
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GIT_ASKPASS"] = "echo"

        try:
            proc = subprocess.run(
                [
                    git_bin,
                    "clone",
                    "--depth",
                    "1",
                    "--no-tags",
                    "--single-branch",
                    canonical_url,
                    str(dest),
                ],
                capture_output=True,
                text=True,
                env=env,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise GitHubIngestError(
                f"Timed out cloning '{owner}/{repo}' after {timeout_seconds}s."
            ) from exc
        except OSError as exc:
            raise GitHubIngestError(
                f"Failed to execute git clone: {redact_secrets_in_text(str(exc))}"
            ) from exc

        if proc.returncode != 0:
            err_msg = redact_secrets_in_text((proc.stderr or proc.stdout or "git clone failed").strip())
            raise GitHubIngestError(f"Failed to clone '{owner}/{repo}': {err_msg}")

        _strip_git_hooks(dest)
        yield dest, owner, repo
