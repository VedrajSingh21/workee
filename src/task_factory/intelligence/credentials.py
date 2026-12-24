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
    try:
        # Service accounts and sanitized Windows environments may have no
        # resolvable home directory. Saved credentials are optional; never
        # fall back to a repository-relative credentials file.
        path = get_credentials_path()
        if not path.is_file():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return {
            str(k): str(v).strip()
            for k, v in data.items()
            if isinstance(k, str) and isinstance(v, str) and v.strip()
        }
    except (OSError, RuntimeError, ValueError):
        return {}


def save_credentials(
    *,
    github_token: Optional[str] = None,
    gemini_api_key: Optional[str] = None,
    openai_api_key: Optional[str] = None,
    openrouter_api_key: Optional[str] = None,
    ollama_model: Optional[str] = None,
) -> Path:
    """Persist provided credentials to the user-level Workee credentials file."""
    path = get_credentials_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    current = load_saved_credentials()
    for key, val in (
        ("github_token", github_token),
        ("gemini_api_key", gemini_api_key),
        ("openai_api_key", openai_api_key),
        ("openrouter_api_key", openrouter_api_key),
        ("ollama_model", ollama_model),
    ):
        if val is not None and val.strip():
            current[key] = val.strip()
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
    for key, env_var in (
        ("github_token", "GITHUB_TOKEN"),
        ("gemini_api_key", "GEMINI_API_KEY"),
        ("openai_api_key", "OPENAI_API_KEY"),
        ("openrouter_api_key", "OPENROUTER_API_KEY"),
        ("ollama_model", "OLLAMA_MODEL"),
    ):
        if creds.get(key) and os.environ.get(env_var) == creds[key]:
            os.environ.pop(env_var, None)
    if path.exists():
        path.unlink()
        return True
    return False


def hydrate_env_from_saved_credentials() -> None:
    """Populate provider env vars in os.environ if unset and saved."""
    creds = load_saved_credentials()
    for key, env_var in (
        ("github_token", "GITHUB_TOKEN"),
        ("gemini_api_key", "GEMINI_API_KEY"),
        ("openai_api_key", "OPENAI_API_KEY"),
        ("openrouter_api_key", "OPENROUTER_API_KEY"),
        ("ollama_model", "OLLAMA_MODEL"),
    ):
        if not os.environ.get(env_var, "").strip() and creds.get(key):
            os.environ[env_var] = creds[key]
