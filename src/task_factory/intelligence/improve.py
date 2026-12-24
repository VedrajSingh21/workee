"""AI CTO: audit -> evidence-based plan -> exact approval -> bounded local edits.

The specialist agents stay read-only. The CTO proposes deterministic patches and
small missing-project scaffolds; a provider may also stage explicit proposed code
changes (including new files), labeled inferred, for exact user review.
"""
from __future__ import annotations

import ast
import difflib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from task_factory.agent.knowledge_models import contains_secret, sanitize_untrusted_text
from task_factory.agent.repo_intelligence import is_sensitive_path
from .fixer import _apply_unified_diff_to_text
from .github_ingest import is_github_url
from .team import AgentTeamOrchestrator, TeamReport

MAX_BYTES = 262_144


def safe_path(root: Path, rel: str) -> Path:
    path = Path(rel)
    if not rel or path.is_absolute() or ".." in path.parts or is_sensitive_path(path) or ".git" in path.parts:
        raise ValueError("Unsafe or sensitive change path.")
    target = root / path
    if not target.resolve().is_relative_to(root):
        raise ValueError("Change path escapes selected project.")
    for current in (target, *target.parents):
        if current == root:
            break
        if current.is_symlink():
            raise ValueError("Symlink change path rejected.")
    if target.exists() and not target.is_file():
        raise ValueError("Change target is not an ordinary file.")
    return target


def _read(path: Path) -> bytes | None:
    if not path.exists():
        return None
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("File exceeds bounded change size.")
    data = path.read_bytes()
    if contains_secret(data.decode("utf-8")):
        raise ValueError("Refusing to expose or edit a recognized secret.")
    return data


def _sha(data: bytes | None) -> str | None:
    return hashlib.sha256(data).hexdigest() if data is not None else None


@dataclass(frozen=True)
class PlannedChange:
    path: str
    agent: str
    reason: str
    evidence_id: str
    before: bytes | None
    after: bytes

    def diff(self) -> str:
        return "".join(difflib.unified_diff(
            (self.before or b"").decode("utf-8").splitlines(keepends=True),
            self.after.decode("utf-8").splitlines(keepends=True),
            fromfile=f"a/{self.path}" if self.before is not None else "/dev/null",
            tofile=f"b/{self.path}",
        ))

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path, "agent": self.agent, "reason": self.reason,
            "evidence_id": self.evidence_id, "before_sha256": _sha(self.before),
            "after_sha256": _sha(self.after), "diff": self.diff(),
            "validation": "SYNTAX_CHECKED" if self.path.endswith(".py") else "SCAFFOLD_REVIEW_REQUIRED",
        }


@dataclass
class ImprovementReport:
    team: TeamReport
    plan_id: str
    changes: list[PlannedChange]
    status: str = "PLAN_READY"
    applied: bool = False
    tests: str = "NOT_RUN"
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0", "status": self.status, "applied": self.applied,
            "tests": self.tests, "notes": self.notes, "plan_id": self.plan_id,
            "changes": [change.to_dict() for change in self.changes], "team": self.team.to_dict(),
        }


def _validated_change(root: Path, path: str, agent: str, reason: str, evidence: str,
                      before: bytes | None, text: str) -> PlannedChange:
    target = safe_path(root, path)
    if _read(target) != before:
        raise ValueError("File changed while planning.")
    encoded = text.encode("utf-8")
    if not encoded or len(encoded) > MAX_BYTES or contains_secret(text):
        raise ValueError("Change contains recognized secret or exceeds size limit.")
    if target.suffix == ".py":
        ast.parse(text, filename=path)
    if encoded == before:
        raise ValueError("No change.")
    change = PlannedChange(path, agent, reason, evidence, before, encoded)
    if len(change.diff().encode("utf-8")) > 16_384:
        raise ValueError("Proposed diff exceeds the review limit; use a smaller focused change.")
    return change


def _build_changes(root: Path, team: TeamReport, max_changes: int) -> list[PlannedChange]:
    evidence = team.evidence
    quality = evidence["quality_check"]
    scan = evidence["scan_project"]
    structure = scan["structure"]
    gaps = evidence["gap_and_feature_analysis"]["technical_gaps"]
    confirmed = {f["id"]: f for f in quality["findings"] if f["status"] == "CONFIRMED"}
    changes: list[PlannedChange] = []
    paths: set[str] = set()

    def add(change: PlannedChange) -> None:
        if change.path not in paths and len(changes) < max_changes:
            changes.append(change)
            paths.add(change.path)

    for patch in quality["recommended_patches"]:
        if len(changes) >= max_changes:
            break
        finding = confirmed.get(patch["finding_id"])
        path = patch["file_path"]
        # Inferred patches and unverified/non-Python patches require human review.
        if not finding or finding["file_path"] != path or not path.endswith(".py") or patch["verification_status"] != "VERIFIED_FIX":
            continue
        try:
            original = _read(safe_path(root, path))
            if original is None:
                continue
            updated = _apply_unified_diff_to_text(original.decode("utf-8"), patch["unified_diff"])
            if updated is not None:
                add(_validated_change(root, path, "Security & Quality Agent", finding["title"],
                                      finding["id"], original, updated))
        except (ValueError, OSError, UnicodeError, SyntaxError):
            continue

    if structure.get("truncated"):
        return changes  # absence is not proved by an incomplete scan

    # Missing testing: use the Test Engineer's deterministic Python scaffolds.
    missing_tests = next((g for g in gaps if g["category"] == "testing" and g["status"] == "CONFIRMED"
                          and g["title"] == "Missing automated test suite"), None)
    if missing_tests and not structure.get("test_files"):
        for candidate in evidence["generate_local_tests"]["generated_files"]:
            if len(changes) >= max_changes:
                break
            name = candidate["test_file_name"]
            if Path(name).name != name or not name.endswith(".py"):
                continue
            path = "tests/generated/" + name
            try:
                if _read(safe_path(root, path)) is None:
                    add(_validated_change(root, path, "Test Engineer Agent",
                                          "Generated regression-test scaffold; review behavior before use",
                                          missing_tests["id"], None, candidate["content"]))
            except (ValueError, OSError, UnicodeError, SyntaxError):
                continue

    # Missing documentation: only a factual starter, never fabricated install commands.
    if len(changes) < max_changes and not any(p.name.lower().startswith("readme") for p in root.iterdir()):
        languages = ", ".join(str(x["language"]) for x in scan["technologies"]["languages"]) or "Not detected"
        name = sanitize_untrusted_text(str(scan["repo_name"]), 80).replace("\n", " ")
        readme = (f"# {name}\n\n## Project overview\n\n"
                  f"Languages detected by a static Workee scan: {languages}.\n\n"
                  "## Getting started\n\nDocument the verified setup, run and test commands here.\n\n"
                  "## Contributing\n\nDescribe expected checks and the review process before merging changes.\n")
        try:
            add(_validated_change(root, "README.md", "Product & Gap Agent",
                                  "Missing root README; create a factual documentation scaffold",
                                  "CONFIRMED: absent root README", None, readme))
        except (ValueError, OSError, UnicodeError, SyntaxError):
            pass
    return changes


def _plan_id(target: str, changes: list[PlannedChange]) -> str:
    value = [target, [[c.path, _sha(c.before), _sha(c.after)] for c in changes]]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _write(path: Path, data: bytes) -> None:
    """Atomic replacement; exclusive creation for missing files is handled separately."""
    fd, temp = tempfile.mkstemp(prefix=".workee-edit-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(temp, path.stat().st_mode & 0o777)
        os.replace(temp, path)
    finally:
        Path(temp).unlink(missing_ok=True)


class CTOImprovementEngine:
    def plan(self, target: str | Path, *, max_changes: int = 3, provider_name: str = "mock",
             api_key: str | None = None, model_name: str | None = None,
             max_files: int = 2000, max_depth: int = 12) -> ImprovementReport:
        if not 1 <= max_changes <= 10:
            raise ValueError("--max-changes must be between 1 and 10.")
        team = AgentTeamOrchestrator().run(target, provider_name=provider_name, api_key=api_key,
                                           model_name=model_name, max_files=max_files, max_depth=max_depth,
                                           include_patches=True)
        remote = team.source_type == "github"
        changes = [] if remote else _build_changes(Path(target).expanduser().resolve(), team, max_changes)
        report = ImprovementReport(team, _plan_id(str(target) if remote else str(Path(target).expanduser().resolve()), changes), changes)
        if remote:
            report.status = "REMOTE_READ_ONLY"
            report.notes = "Clone the repository into a trusted local checkout to preview and apply concrete files. No remote changes."
        elif not changes:
            report.status = "NO_SAFE_AUTOMATED_CHANGES"
            report.notes = "Review specialist findings and inferred feature recommendations manually."
        return report

    def stage(self, target: str | Path, report: ImprovementReport, *, path: str,
              replacement: str, original: str | None = None) -> ImprovementReport:
        """Stage a model-proposed edit/new file in memory, never write it.
        Appends to a prior exact plan; all files require one new exact review.
        """
        if report.team.source_type != "local":
            raise ValueError("Model-proposed changes require a trusted local project.")
        root = Path(target).expanduser().resolve()
        if report.plan_id != _plan_id(str(root), report.changes):
            raise ValueError("Plan does not match this project.")
        if len(report.changes) >= 10 or any(c.path == path for c in report.changes):
            raise ValueError("Use a new plan for conflicting or more than ten changes.")
        file = safe_path(root, path)
        before = _read(file)
        if original is None:
            if before is not None:
                raise ValueError("New-file proposal must not overwrite an existing file.")
            updated = replacement
        else:
            if before is None or not original or before.decode("utf-8").count(original) != 1:
                raise ValueError("Exact original snippet must occur exactly once in an existing file.")
            updated = before.decode("utf-8").replace(original, replacement, 1)
        change = _validated_change(root, path, "AI CTO (inferred proposal)",
                                   "Model-suggested implementation; user review and tests required",
                                   "INFERRED: proposed change, not a verified requirement", before, updated)
        changes = [*report.changes, change]
        return ImprovementReport(report.team, _plan_id(str(root), changes), changes,
                                 notes="Staged in memory only. Inspect each exact diff and confirm before applying.")

    def apply(self, target: str | Path, report: ImprovementReport, *,
              confirm: Callable[[str], bool], run_tests: bool = False) -> ImprovementReport:
        if is_github_url(str(target)) or report.team.source_type != "local":
            raise ValueError("Improvement application requires an explicitly selected trusted local directory.")
        root = Path(target).expanduser().resolve()
        if report.plan_id != _plan_id(str(root), report.changes):
            raise ValueError("Plan does not match this project.")
        if not report.changes:
            return report
        if not confirm(format_improvement_report(report) + "\nApply this exact plan" +
                       (" and execute trusted local pytest" if run_tests else " (static checks only)") + "? [y/N]: "):
            report.status = "DECLINED"
            return report

        # Revalidate every path and its original bytes after review, before touching anything.
        try:
            for c in report.changes:
                if _read(safe_path(root, c.path)) != c.before:
                    raise ValueError("Plan became stale; re-run the audit.")
        except (ValueError, OSError, UnicodeError) as exc:
            report.status = "STALE_PLAN"
            report.notes = str(exc)
            return report

        applied: list[PlannedChange] = []
        made_dirs: list[Path] = []
        failure: str | None = None
        try:
            for c in report.changes:
                file = safe_path(root, c.path)
                if _read(file) != c.before:
                    raise ValueError("A file changed during application.")
                for parent in reversed(file.parents):
                    if parent.is_relative_to(root) and not parent.exists():
                        parent.mkdir()
                        made_dirs.append(parent)
                if c.before is None:
                    with file.open("xb") as handle:
                        applied.append(c)
                        handle.write(c.after)
                else:
                    _write(file, c.after)
                    applied.append(c)
                if file.suffix == ".py":
                    ast.parse(file.read_text(encoding="utf-8"), filename=c.path)
            if run_tests:
                env = {k: v for k, v in os.environ.items()
                       if not any(x in k.upper() for x in ("TOKEN", "API_KEY", "PASSWORD", "SECRET"))}
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                proc = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                                      cwd=root, env=env, capture_output=True, text=True, timeout=90, check=False)
                report.tests = "PASSED" if proc.returncode == 0 else "FAILED"
                report.notes = sanitize_untrusted_text((proc.stdout + "\n" + proc.stderr)[-1500:], 1500)
                if proc.returncode != 0:
                    failure = f"pytest exited {proc.returncode}"
        except (ValueError, OSError, UnicodeError, SyntaxError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
            failure = type(exc).__name__
            if run_tests and report.tests == "NOT_RUN":
                report.tests = "ERROR"

        if failure:
            conflicts = []
            for c in reversed(applied):
                try:
                    file = safe_path(root, c.path)
                    # Never overwrite intervening modifications: surface a conflict instead.
                    if file.read_bytes() != c.after:
                        conflicts.append(c.path)
                        continue
                    if c.before is None:
                        file.unlink()
                    else:
                        _write(file, c.before)
                except (ValueError, OSError):
                    conflicts.append(c.path)
            for directory in reversed(made_dirs):
                try:
                    directory.rmdir()
                except OSError:
                    pass
            report.status = "ROLLBACK_CONFLICT" if conflicts else "ROLLED_BACK"
            report.applied = bool(conflicts)
            report.notes = f"{failure}; " + ("manual recovery required for " + ", ".join(conflicts) if conflicts else "planned edits reverted") + (": " + report.notes if report.notes else "")
            return report
        report.applied = True
        report.status = "APPLIED_AND_TESTED" if run_tests else "APPLIED_STATIC_ONLY"
        if not run_tests:
            report.notes = "Python syntax checked; behavioral tests were not run."
        return report


def format_improvement_report(report: ImprovementReport) -> str:
    lines = [f"Workee AI CTO Improvement [{report.status}]", f"Plan: {report.plan_id}",
             f"Target: {report.team.target}", f"Specialists: {len(report.team.agent_reports)}",
             f"Changes: {len(report.changes)} | Tests: {report.tests}"]
    for change in report.changes:
        lines.extend([f"\n[{change.agent}] {change.path} — {change.reason} ({change.evidence_id})", change.diff()])
    if report.notes:
        lines.append(report.notes)
    lines.append("Remaining specialist recommendations:\n" + "\n".join(report.team.prioritized_action_plan))
    return "\n".join(lines)
