"""
Public/private evidence separation and redaction helpers for G4 Blind Solver (P2-2, P2-3).

Public reports (`validation_report.json`) receive strictly sanitized summaries,
classifications, counts, and a pointer reference.
Private artifacts (`candidate_patch`, solver transcripts, Phase 2A node failure tracebacks)
are written atomically to the isolated private G4 evidence directory only.
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, Optional

from .models import FailureClassification, GateResult, GateState
from .serialization import serialize_json_deterministic

_SENSITIVE_ASSIGNMENT_RE = re.compile(
    r"(?i)(api[_-]?key|token|secret|password|authorization)\s*[:=]\s*['\"]?([A-Za-z0-9_\-\.]{6,})['\"]?"
)


def sanitize_public_text(
    text: Optional[str],
    *,
    redact_values: Iterable[str] = (),
    max_chars: int = 500,
) -> str:
    """Scrubs secrets, host workspace paths, and overly verbose diagnostic details from public text."""
    if not text:
        return ""
    cleaned = str(text)
    # Replace longest literals first so full workspace paths containing spaces are scrubbed before subpaths
    sorted_redacts = sorted(
        {v for v in redact_values if v and isinstance(v, str)},
        key=len,
        reverse=True,
    )
    for val in sorted_redacts:
        cleaned = cleaned.replace(val, "***REDACTED***")
        cleaned = cleaned.replace(val.replace("\\", "/"), "***REDACTED***")
        cleaned = cleaned.replace(val.replace("/", "\\"), "***REDACTED***")
    cleaned = _SENSITIVE_ASSIGNMENT_RE.sub(lambda m: f"{m.group(1)}=***REDACTED***", cleaned)
    # Strip Windows (both \\ and /) and POSIX host directory roots that could reveal local layout
    cleaned = re.sub(r"[A-Za-z]:[/\\][^\r\n'\";]+?(?=(?:\s+[a-z_]+=|['\";\r\n]|$))", "***HOST_PATH***", cleaned)
    cleaned = re.sub(r"/(?:Users|home|var/folders|tmp|mnt/[a-z])/[^\s'\";]+", "***HOST_PATH***", cleaned)
    cleaned = " ".join(cleaned.splitlines()).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 3] + "..."
    return cleaned


def resolve_g4_private_task_dir(
    workspace_root: Path,
    *,
    run_id: str,
    task_id: str,
    custom_private_dir: Optional[Path] = None,
) -> Path:
    """Resolves isolated private artifact directory for a single task's G4 evidence."""
    base = custom_private_dir.resolve() if custom_private_dir else (workspace_root / "validation" / "private" / "g4").resolve()
    safe_task = re.sub(r"[^A-Za-z0-9_.-]", "_", task_id)
    safe_run = re.sub(r"[^A-Za-z0-9_.-]", "_", run_id)
    return base / safe_run / safe_task


def write_g4_private_evidence_atomic(
    private_task_dir: Path,
    payload: Dict[str, Any],
) -> Path:
    """Writes raw G4 evidence payload atomically to g4_private.json inside private_task_dir."""
    private_task_dir.mkdir(parents=True, exist_ok=True)
    target_path = private_task_dir / "g4_private.json"
    serialized = serialize_json_deterministic(payload)

    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_g4_priv_", suffix=".json", dir=str(private_task_dir))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
    return target_path


def build_public_g4_gate_result(
    *,
    state: GateState,
    failure_classification: FailureClassification,
    failure_message: Optional[str],
    start_time_utc: str,
    end_time_utc: str,
    duration_seconds: float,
    g4_outcome: str,
    isolation_tier: str,
    certification_eligible: bool,
    reward: Optional[float],
    turns_used: int = 0,
    prompt_tokens: int = 0,
    output_tokens: int = 0,
    total_tokens: int = 0,
    feature_expected_count: int = 0,
    feature_passed_count: int = 0,
    regression_passed: bool = False,
    image_digest: Optional[str] = None,
    private_evidence_ref: Optional[str] = None,
    redact_values: Iterable[str] = (),
) -> GateResult:
    """
    Constructs a strictly sanitized GateResult safe for public ValidationReport persistence.
    Raw patches, full LLM transcripts, and Phase 2A assertion details are NEVER included here.
    """
    sanitized_msg = (
        sanitize_public_text(failure_message, redact_values=redact_values)
        if failure_message
        else None
    )
    metrics: Dict[str, Any] = {
        "reward": reward,
        "pass_at_1": state == GateState.PASS and reward == 1.0,
        "attempts": 1,
        "turns_used": turns_used,
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "feature_nodeids_expected": feature_expected_count,
        "feature_nodeids_passed": feature_passed_count,
        "regression_passed": regression_passed,
    }
    details: Dict[str, Any] = {
        "g4_outcome": g4_outcome,
        "isolation_tier": isolation_tier,
        "certification_eligible": bool(certification_eligible),
    }
    if image_digest:
        details["image_digest"] = image_digest
    if private_evidence_ref:
        details["private_evidence_ref"] = private_evidence_ref

    summary = (
        f"G4 Blind Solver Validation: {g4_outcome} "
        f"(state={state.value}, tier={isolation_tier}, reward={reward})."
    )
    return GateResult(
        gate_id="G4",
        gate_name="Blind Solver Validation",
        state=state,
        is_mandatory=False,
        execution_command="blind_solver.solve(BlindSolveRequest)",
        start_time_utc=start_time_utc,
        end_time_utc=end_time_utc,
        duration_seconds=duration_seconds,
        exit_code=0 if state == GateState.PASS else 1,
        failure_classification=failure_classification,
        failure_message=sanitized_msg,
        metrics=metrics,
        stdout_summary=sanitize_public_text(summary, redact_values=redact_values),
        stderr_summary="",
        details=details,
    )
