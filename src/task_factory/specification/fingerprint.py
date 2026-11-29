"""
Deterministic fingerprint and stable task ID computation.
"""

from __future__ import annotations

import hashlib
import re


def normalize_scope_string(text: str) -> str:
    """Normalizes arbitrary text into a canonical lowercase whitespace-collapsed string."""
    cleaned = re.sub(r"\s+", " ", text.strip().lower())
    return cleaned


def compute_task_id(
    repository_id: str,
    base_commit: str,
    source_opportunity_id: str,
    target_api: str,
    behavioral_scope: str,
) -> str:
    """
    Computes a deterministic, reproducible task ID from immutable attributes.
    Zero randomness, zero timestamp dependency.
    """
    norm_repo = repository_id.strip().lower()
    norm_commit = base_commit.strip().lower()
    norm_opp = source_opportunity_id.strip()
    norm_target = target_api.strip().lower()
    norm_scope = normalize_scope_string(behavioral_scope)

    payload = f"{norm_repo}:{norm_commit}:{norm_opp}:{norm_target}:{norm_scope}".encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()
    short_hash = digest[:12]

    # Clean short opportunity slug for human readability
    opp_slug = norm_opp.lower().replace("hyp_", "").replace("_", "-")
    return f"task-{norm_repo}-{opp_slug}-{short_hash}"
