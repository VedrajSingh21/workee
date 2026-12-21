"""
User-level credential storage for Workee AI CTO (`~/.workee/credentials.json`).

Allows developers to run `workee setup` once instead of exporting environment
variables in every terminal session.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Optional


def get_credentials_path() -> Path:
    """Return path to user-level Workee credentials file."""
    override = os.environ.get("WORKEE_CREDENTIALS_FILE", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return (Path.home() / ".workee" / "credentials.json").resolve()


def load_saved_credentials() -> Dict[str, str]:
    """Load saved credentials safely without raising on missing or malformed files."""
    path = get_credentials_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return {
            str(k): str(v).strip()
            for k, v in data.items()
            if isinstance(k, str) and isinstance(v, str) and v.strip()
        }
    except (OSError, json.JSONDecodeError):
        return {}


def save_credentials(
    *,
    github_token: Optional[str] = None,
    gemini_api_key: Optional[str] = None,
) -> Path:
    """Persist provided credentials to the user-level Workee credentials file."""
    path = get_credentials_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    current = load_saved_credentials()
    if github_token is not None and github_token.strip():
        current["github_token"] = github_token.strip()
    if gemini_api_key is not None and gemini_api_key.strip():
        current["gemini_api_key"] = gemini_api_key.strip()
    path.write_text(json.dumps(current, indent=2) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def clear_saved_credentials() -> bool:
    """Remove saved user-level Workee credentials file and matching hydrated env vars."""
    path = get_credentials_path()
    creds = load_saved_credentials()
    if creds.get("github_token") and os.environ.get("GITHUB_TOKEN") == creds["github_token"]:
        os.environ.pop("GITHUB_TOKEN", None)
    if creds.get("gemini_api_key") and os.environ.get("GEMINI_API_KEY") == creds["gemini_api_key"]:
        os.environ.pop("GEMINI_API_KEY", None)
    if path.exists():
        path.unlink()
        return True
    return False


def hydrate_env_from_saved_credentials() -> None:
    """Populate GITHUB_TOKEN / GEMINI_API_KEY in os.environ if unset and saved."""
    creds = load_saved_credentials()
    if not os.environ.get("GITHUB_TOKEN", "").strip() and creds.get("github_token"):
        os.environ["GITHUB_TOKEN"] = creds["github_token"]
    if not os.environ.get("GEMINI_API_KEY", "").strip() and creds.get("gemini_api_key"):
        os.environ["GEMINI_API_KEY"] = creds["gemini_api_key"]
