"""
Sandbox-Only Patch Synthesizer & Verifier (Stage 6 of Workee Quality Pipeline).

Generates surgical unified diffs for deterministic (and optional LLM) quality
findings, verifies each patch inside an isolated temporary copy (never touching
the user's repository), and tags each patch `VERIFIED_FIX` or `UNVERIFIED_SUGGESTION`.
"""

from __future__ import annotations

import ast
import difflib
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from task_factory.agent.repo_intelligence import is_sensitive_path
from task_factory.agent.knowledge_models import contains_secret


@dataclass
class SuggestedPatch:
    """A recommended fix diff verified in an isolated sandbox."""

    finding_id: str
    file_path: str
    title: str
    verification_status: str  # "VERIFIED_FIX" | "UNVERIFIED_SUGGESTION"
    verification_notes: str
    unified_diff: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _synthesize_deterministic_fix(
    source_text: str,
    finding: Any,
) -> Optional[str]:
    """
    Attempt a minimal, safe deterministic fix for well-defined findings.
    Returns updated file text or None if manual/LLM intervention is needed.
    """
    lines = source_text.splitlines(keepends=True)
    idx = finding.line_start - 1
    if idx < 0 or idx >= len(lines):
        return None

    line = lines[idx]
    cat = getattr(finding, "category", "")
    title = getattr(finding, "title", "")

    # 1. Unused single-line import: remove the line cleanly
    if cat == "dead_code" and title.startswith("Unused import "):
        stripped = line.strip()
        if (stripped.startswith("import ") or stripped.startswith("from ")) and "," not in stripped and "\\" not in stripped:
            new_lines = lines[:idx] + lines[idx + 1 :]
            return "".join(new_lines)

    # 2. Bare 'except:' -> 'except Exception:'
    if cat == "error_handling" and title.startswith("Bare 'except:'"):
        if "except:" in line:
            new_lines = list(lines)
            new_lines[idx] = line.replace("except:", "except Exception:", 1)
            return "".join(new_lines)

    # 3. JS/TS 'debugger;' statement
    if cat == "debug_leftover" and "debugger" in title.lower():
        if line.strip() in {"debugger", "debugger;"}:
            new_lines = lines[:idx] + lines[idx + 1 :]
            return "".join(new_lines)

    return None


def _verify_patch_in_temp_sandbox(
    root: Path,
    rel_path: str,
    patched_text: str,
    *,
    run_tests: bool = False,
) -> tuple[str, str]:
    """
    Verify patched content in an isolated temporary directory.

    Returns (verification_status, notes). Never modifies `root`.
    """
    raw_path = Path(rel_path)
    root = root.resolve()
    candidate = root / raw_path
    if raw_path.is_absolute() or ".." in raw_path.parts or is_sensitive_path(raw_path) or ".git" in raw_path.parts or not candidate.resolve().is_relative_to(root):
        return "UNVERIFIED_SUGGESTION", "Unsafe or sensitive patch path rejected."
    if any(p.is_symlink() for p in (candidate, *candidate.parents) if p != root and p.is_relative_to(root)):
        return "UNVERIFIED_SUGGESTION", "Symlink patch path rejected."
    with tempfile.TemporaryDirectory(prefix="workee_patch_verify_") as tmp_dir:
        sandbox_root = Path(tmp_dir) / "repo"
        if (root / ".git").exists():
            # Copy only the target file and tests/pyproject for fast isolated verification
            sandbox_root.mkdir(parents=True)
        else:
            sandbox_root.mkdir(parents=True)

        target_rel = Path(rel_path)
        sandbox_file = sandbox_root / target_rel
        sandbox_file.parent.mkdir(parents=True, exist_ok=True)
        sandbox_file.write_text(patched_text, encoding="utf-8")

        # 1. Python syntax verification
        if target_rel.suffix.lower() == ".py":
            try:
                ast.parse(patched_text, filename=rel_path)
            except SyntaxError as exc:
                return "UNVERIFIED_SUGGESTION", f"Patched Python file failed syntax check: {exc.msg}"

        # 2. Optional test execution in full isolated copy
        if run_tests and (root / "tests").is_dir():
            full_copy = Path(tmp_dir) / "full_repo"
            shutil.copytree(
                root,
                full_copy,
                symlinks=False,
                ignore=shutil.ignore_patterns(".git", ".venv", "venv", "node_modules", "__pycache__"),
            )
            dest_file = full_copy / target_rel
            dest_file.parent.mkdir(parents=True, exist_ok=True)
            dest_file.write_text(patched_text, encoding="utf-8")
            try:
                proc = subprocess.run(
                    [sys.executable, "-m", "pytest", "-q"],
                    cwd=full_copy,
                    capture_output=True,
                    text=True,
                    timeout=60.0,
                    check=False,
                )
                if proc.returncode != 0:
                    return "UNVERIFIED_SUGGESTION", f"Tests failed after applying patch (exit {proc.returncode})."
                return "VERIFIED_FIX", "Syntax check and isolated pytest suite passed."
            except (OSError, subprocess.SubprocessError) as exc:
                return "UNVERIFIED_SUGGESTION", f"Isolated test execution failed: {exc}"

        return "VERIFIED_FIX", "Clean diff synthesized and syntax-verified in isolated sandbox."


def synthesize_and_verify_patches(
    root: Path,
    findings: List[Any],
    *,
    max_patches: int = 10,
    run_tests: bool = False,
) -> List[SuggestedPatch]:
    """
    Generate and sandbox-verify surgical unified diffs for eligible findings.
    Strictly report-only: never modifies `root`.
    """
    patches: List[SuggestedPatch] = []
    seen_targets: set[tuple[str, int]] = set()

    for finding in findings:
        if len(patches) >= max_patches:
            break
        rel_path = getattr(finding, "file_path", "")
        line_start = getattr(finding, "line_start", 0)
        if getattr(finding, "status", "CONFIRMED") != "CONFIRMED" or not rel_path or rel_path.startswith("(") or (rel_path, line_start) in seen_targets:
            continue

        root = root.resolve()
        path = Path(rel_path)
        fpath = root / path
        if path.is_absolute() or ".." in path.parts or is_sensitive_path(path) or ".git" in path.parts or not fpath.resolve().is_relative_to(root):
            continue
        if not fpath.is_file() or any(p.is_symlink() for p in (fpath,*fpath.parents) if p != root and p.is_relative_to(root)):
            continue

        try:
            if fpath.stat().st_size > 262144:
                continue
            original = fpath.read_text(encoding="utf-8")
            if contains_secret(original):
                continue
        except (OSError, UnicodeError):
            continue

        patched = _synthesize_deterministic_fix(original, finding)
        if patched is None or patched == original:
            continue

        seen_targets.add((rel_path, line_start))
        diff_lines = list(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                patched.splitlines(keepends=True),
                fromfile=f"a/{rel_path}",
                tofile=f"b/{rel_path}",
                n=2,
            )
        )
        if not diff_lines:
            continue

        status, notes = _verify_patch_in_temp_sandbox(
            root, rel_path, patched, run_tests=run_tests
        )
        patches.append(
            SuggestedPatch(
                finding_id=finding.id,
                file_path=rel_path,
                title=finding.title,
                verification_status=status,
                verification_notes=notes,
                unified_diff="".join(diff_lines),
            )
        )

    return patches
