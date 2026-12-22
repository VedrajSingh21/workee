"""
Deterministic diff-hunk-scoped AST mutation testing engine for G3.

Generates reproducible mutants strictly within executable Python AST nodes on
added/modified lines of a task's reference patch, evaluates each mutant in an
isolated temporary workspace against feature and regression tests, and classifies
behavioral kills separately from survivors, timeouts, invalid mutants, and
infrastructure errors.
"""

from __future__ import annotations

import ast
import datetime
import difflib
import hashlib
import importlib.metadata
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from task_factory.git import run_git

from .models import FailureClassification
from .serialization import compute_file_sha256, serialize_json_deterministic
from .taxonomy import classify_test_failure

MUTATION_REPORT_SCHEMA_VERSION = "1.1.0"
MUTATION_ENGINE_VERSION = "1.1.0"

_SENSITIVE_ENV_KEY_RE = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)", re.IGNORECASE)
_INLINE_SECRET_RE = re.compile(r"(?:AIza[0-9A-Za-z\-_]{20,}|gh[pousr]_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z]{16,})")


def _sanitize_report_text(text: str, extra_redact_paths: Sequence[Path] = ()) -> str:
    """Redacts known environment secret values and private host paths from diagnostic strings."""
    if not text:
        return ""
    sanitized = text
    for env_key, env_val in os.environ.items():
        if env_val and len(env_val) >= 6 and _SENSITIVE_ENV_KEY_RE.search(env_key):
            sanitized = sanitized.replace(env_val, "<REDACTED_SECRET>")
    sanitized = _INLINE_SECRET_RE.sub("<REDACTED_SECRET>", sanitized)
    for p in extra_redact_paths:
        try:
            resolved = str(p.resolve())
            sanitized = sanitized.replace(resolved, "<WORKSPACE>")
            sanitized = sanitized.replace(resolved.replace("\\", "/"), "<WORKSPACE>")
        except Exception:
            pass
    try:
        home_str = str(Path.home())
        if len(home_str) > 3:
            sanitized = sanitized.replace(home_str, "<HOME>")
            sanitized = sanitized.replace(home_str.replace("\\", "/"), "<HOME>")
    except Exception:
        pass
    return sanitized


def _format_bounded_subprocess_detail(stdout: str, stderr: str, stream_limit: int = 1600) -> str:
    """Preserves bounded tails of both stderr and stdout independently so neither shadows the other."""
    out_s = (stdout or "").strip()
    err_s = (stderr or "").strip()
    parts: List[str] = []
    if err_s:
        err_tail = err_s[-stream_limit:] if len(err_s) > stream_limit else err_s
        if len(err_s) > stream_limit:
            err_tail = "...[truncated]\n" + err_tail
        parts.append(f"[stderr]\n{err_tail}")
    if out_s:
        out_tail = out_s[-stream_limit:] if len(out_s) > stream_limit else out_s
        if len(out_s) > stream_limit:
            out_tail = "...[truncated]\n" + out_tail
        parts.append(f"[stdout]\n{out_tail}")
    return "\n".join(parts)


class MutantStatus(str, Enum):
    """Explicit outcome classification for an evaluated mutant."""

    KILLED = "KILLED"
    SURVIVED = "SURVIVED"
    TIMED_OUT = "TIMED_OUT"
    INVALID_MUTANT = "INVALID_MUTANT"
    TARGET_IMPORT_CRASH = "TARGET_IMPORT_CRASH"
    INFRASTRUCTURE_ERROR = "INFRASTRUCTURE_ERROR"


@dataclass(frozen=True)
class MutantCandidate:
    """Single deterministic mutant specification tied to a patched AST node."""

    mutant_id: str
    file_path: str
    line_number: int
    col_offset: int
    end_line_number: int
    end_col_offset: int
    operator: str
    original_code: str
    mutated_code: str
    mutated_file_source: str
    unified_diff: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MutantEvaluationResult:
    """Recorded evaluation outcome for one mutant candidate."""

    mutant_id: str
    file_path: str
    line_number: int
    operator: str
    unified_diff: str
    status: MutantStatus
    feature_test_exit_code: Optional[int]
    feature_failure_classification: FailureClassification
    regression_test_exit_code: Optional[int]
    regression_failure_classification: FailureClassification
    regression_safe: bool
    duration_seconds: float
    reason: str
    source_location: Optional[Dict[str, int]] = None
    feature_command: List[str] = field(default_factory=list)
    regression_command: List[str] = field(default_factory=list)
    timed_out: bool = False
    failure_origin: str = "none"

    def to_dict(self) -> Dict[str, Any]:
        loc = self.source_location or {"line": self.line_number}
        feat_outcome = (
            "NONE"
            if self.feature_test_exit_code is None
            else ("PASS" if self.feature_test_exit_code == 0 else "FAIL")
        )
        reg_outcome = (
            "NONE"
            if self.regression_test_exit_code is None
            else ("PASS" if self.regression_test_exit_code == 0 else "FAIL")
        )
        record: Dict[str, Any] = {
            "mutant_id": self.mutant_id,
            "file_path": self.file_path,
            "line_number": self.line_number,
            "source_location": loc,
            "operator": self.operator,
            "unified_diff": self.unified_diff,
            "status": self.status.value,
            "feature_command": list(self.feature_command),
            "regression_command": list(self.regression_command),
            "feature_test_outcome": feat_outcome,
            "feature_test_exit_code": self.feature_test_exit_code,
            "feature_failure_classification": self.feature_failure_classification.value,
            "regression_test_outcome": reg_outcome,
            "regression_test_exit_code": self.regression_test_exit_code,
            "regression_failure_classification": self.regression_failure_classification.value,
            "regression_safe": self.regression_safe,
            "timed_out": self.timed_out or (self.status == MutantStatus.TIMED_OUT),
            "failure_origin": self.failure_origin,
            "duration_seconds": round(self.duration_seconds, 3),
            "reason": self.reason,
        }
        record["record_sha256"] = hashlib.sha256(
            serialize_json_deterministic(record).encode("utf-8")
        ).hexdigest()
        return record


def parse_patch_added_lines(patch_text: str) -> Dict[str, Set[int]]:
    """
    Parses a unified diff and returns 1-based new-file line numbers for '+' lines
    inside modified/added Python files. Context and deleted lines are excluded.
    """
    changed: Dict[str, Set[int]] = {}
    current_file: Optional[str] = None
    new_line_no: Optional[int] = None

    for raw_line in patch_text.splitlines():
        if raw_line.startswith("+++ "):
            target = raw_line[4:].strip()
            if target == "/dev/null":
                current_file = None
            else:
                if target.startswith("b/"):
                    target = target[2:]
                current_file = target if target.endswith(".py") else None
            new_line_no = None
            continue

        if raw_line.startswith("--- "):
            continue

        if raw_line.startswith("@@ "):
            match = re.search(r"\+(\d+)(?:,(\d+))?", raw_line)
            if match and current_file is not None:
                new_line_no = int(match.group(1))
            else:
                new_line_no = None
            continue

        if current_file is None or new_line_no is None:
            continue

        if raw_line.startswith("+"):
            changed.setdefault(current_file, set()).add(new_line_no)
            new_line_no += 1
        elif raw_line.startswith("-"):
            continue
        elif raw_line.startswith("\\ No newline"):
            continue
        else:
            new_line_no += 1

    return changed


def _collect_annotation_node_ids(tree: ast.AST) -> Set[int]:
    """Collects AST node ids belonging to type annotations or docstrings (non-executable)."""
    skip_ids: Set[int] = set()

    def _mark_subtree(node: Optional[ast.AST]) -> None:
        if node is None:
            return
        for child in ast.walk(node):
            skip_ids.add(id(child))

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) or isinstance(node, ast.AsyncFunctionDef):
            _mark_subtree(node.returns)
            for arg in (
                list(node.args.posonlyargs)
                + list(node.args.args)
                + list(node.args.kwonlyargs)
                + ([node.args.vararg] if node.args.vararg else [])
                + ([node.args.kwarg] if node.args.kwarg else [])
            ):
                _mark_subtree(arg.annotation)
        elif isinstance(node, ast.AnnAssign):
            _mark_subtree(node.annotation)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
                if isinstance(node.body[0].value.value, str):
                    _mark_subtree(node.body[0])

    return skip_ids


def _byte_offsets_by_line(source_bytes: bytes) -> List[int]:
    """Maps 1-based line numbers to byte offsets in UTF-8 source."""
    offsets = [0]
    for line in source_bytes.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def _node_byte_span(node: ast.AST, line_offsets: List[int]) -> Optional[Tuple[int, int]]:
    lineno = getattr(node, "lineno", None)
    col = getattr(node, "col_offset", None)
    end_lineno = getattr(node, "end_lineno", None)
    end_col = getattr(node, "end_col_offset", None)
    if lineno is None or col is None or end_lineno is None or end_col is None:
        return None
    if lineno < 1 or end_lineno < 1 or lineno > len(line_offsets) or end_lineno > len(line_offsets):
        return None
    start = line_offsets[lineno - 1] + col
    end = line_offsets[end_lineno - 1] + end_col
    if start < 0 or end <= start:
        return None
    return start, end


_CMP_INVERT_SYMBOLS: Sequence[Tuple[type[ast.cmpop], str, str]] = (
    (ast.Eq, "==", "!="),
    (ast.NotEq, "!=", "=="),
    (ast.Lt, "<", ">="),
    (ast.LtE, "<=", ">"),
    (ast.Gt, ">", "<="),
    (ast.GtE, ">=", "<"),
    (ast.Is, "is", "is not"),
    (ast.IsNot, "is not", "is"),
    (ast.In, "in", "not in"),
    (ast.NotIn, "not in", "in"),
)


def _node_mutations(
    node: ast.AST,
    orig_code: str,
) -> List[Tuple[str, str]]:
    """Returns deterministic `(operator_name, mutated_code)` replacements for one AST node."""
    specs: List[Tuple[str, str]] = []

    if isinstance(node, ast.Compare) and len(node.ops) == 1 and len(node.comparators) == 1:
        op = node.ops[0]
        for op_cls, src_tok, dst_tok in _CMP_INVERT_SYMBOLS:
            if isinstance(op, op_cls):
                pat = re.compile(rf"(?<!\w){re.escape(src_tok)}(?!\w)" if src_tok.isalpha() or " " in src_tok else re.escape(src_tok))
                mutated, count = pat.subn(dst_tok, orig_code, count=1)
                if count == 1 and mutated != orig_code:
                    specs.append(("compare_op_invert", mutated))
                break

    elif isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            mutated, count = re.subn(r"\band\b", "or", orig_code, count=1)
            if count == 1:
                specs.append(("bool_op_invert", mutated))
        elif isinstance(node.op, ast.Or):
            mutated, count = re.subn(r"\bor\b", "and", orig_code, count=1)
            if count == 1:
                specs.append(("bool_op_invert", mutated))

    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        mutated = re.sub(r"^not\s+", "", orig_code, count=1)
        if mutated != orig_code:
            specs.append(("unary_not_remove", f"({mutated})" if " " in mutated else mutated))

    elif isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            flipped = "False" if node.value else "True"
            if orig_code in ("True", "False"):
                specs.append(("bool_const_flip", flipped))
        elif isinstance(node.value, (int, float)):
            if orig_code in ("0", "0.0"):
                specs.append(("number_const_perturb", "1" if isinstance(node.value, int) else "1.0"))
            elif orig_code in ("1", "1.0"):
                specs.append(("number_const_perturb", "0" if isinstance(node.value, int) else "0.0"))
            elif isinstance(node.value, int) and node.value > 1:
                specs.append(("number_const_perturb", str(node.value + 1)))

    elif isinstance(node, ast.Return) and node.value is not None:
        if not (isinstance(node.value, ast.Constant) and node.value.value is None):
            specs.append(("return_none", "return None"))

    elif isinstance(node, ast.Raise):
        specs.append(("statement_drop_raise", "pass"))

    elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        func = node.value.func
        if isinstance(func, ast.Attribute) and func.attr == "fail":
            specs.append(("statement_drop_fail", "pass"))

    return specs


def generate_mutants_for_file(
    rel_path: str,
    source_text: str,
    changed_lines: Set[int],
    max_mutants: Optional[int] = None,
) -> List[MutantCandidate]:
    """
    Deterministically generates AST-scoped mutant candidates restricted strictly
    to nodes starting on lines in `changed_lines`.
    """
    if not changed_lines or not source_text.strip():
        return []

    try:
        tree = ast.parse(source_text, filename=rel_path)
    except SyntaxError:
        return []

    skip_ids = _collect_annotation_node_ids(tree)
    source_bytes = source_text.encode("utf-8")
    line_offsets = _byte_offsets_by_line(source_bytes)

    nodes: List[ast.AST] = []
    for node in ast.walk(tree):
        if id(node) in skip_ids:
            continue
        lineno = getattr(node, "lineno", None)
        if lineno is None or lineno not in changed_lines:
            continue
        nodes.append(node)

    # Sort deterministically by source coordinates
    nodes.sort(
        key=lambda n: (
            getattr(n, "lineno", 0),
            getattr(n, "col_offset", 0),
            getattr(n, "end_lineno", 0),
            getattr(n, "end_col_offset", 0),
            type(n).__name__,
        )
    )

    candidates: List[MutantCandidate] = []
    seen_sources: Set[str] = set()

    for node in nodes:
        span = _node_byte_span(node, line_offsets)
        if span is None:
            continue
        start, end = span
        orig_snippet = source_bytes[start:end].decode("utf-8", errors="replace")
        for operator, mut_snippet in _node_mutations(node, orig_snippet):
            mut_bytes = source_bytes[:start] + mut_snippet.encode("utf-8") + source_bytes[end:]
            mut_source = mut_bytes.decode("utf-8", errors="replace")
            if mut_source == source_text or mut_source in seen_sources:
                continue
            seen_sources.add(mut_source)

            lineno = getattr(node, "lineno", 0)
            col = getattr(node, "col_offset", 0)
            end_lineno = getattr(node, "end_lineno", lineno)
            end_col = getattr(node, "end_col_offset", col)

            digest = hashlib.sha256(
                f"{rel_path}:{lineno}:{col}:{operator}:{orig_snippet}->{mut_snippet}".encode("utf-8")
            ).hexdigest()[:12]
            mutant_id = f"mut_{len(candidates) + 1:03d}_{digest}"

            diff_text = "".join(
                difflib.unified_diff(
                    source_text.splitlines(keepends=True),
                    mut_source.splitlines(keepends=True),
                    fromfile=f"a/{rel_path}",
                    tofile=f"b/{rel_path}",
                    n=2,
                )
            )
            candidates.append(
                MutantCandidate(
                    mutant_id=mutant_id,
                    file_path=rel_path,
                    line_number=lineno,
                    col_offset=col,
                    end_line_number=end_lineno,
                    end_col_offset=end_col,
                    operator=operator,
                    original_code=orig_snippet,
                    mutated_code=mut_snippet,
                    mutated_file_source=mut_source,
                    unified_diff=diff_text,
                )
            )
            if max_mutants is not None and len(candidates) >= max_mutants:
                return candidates

    return candidates


def generate_mutants_from_patch(
    patched_repo_dir: Path,
    patch_text: str,
    max_mutants_per_file: Optional[int] = None,
    max_total_mutants: Optional[int] = None,
) -> List[MutantCandidate]:
    """Generates deterministic mutants across all Python files touched by `patch_text`."""
    changed_by_file = parse_patch_added_lines(patch_text)
    all_mutants: List[MutantCandidate] = []

    for rel_path in sorted(changed_by_file.keys()):
        target_file = patched_repo_dir / rel_path
        if not target_file.is_file():
            continue
        source_text = target_file.read_text(encoding="utf-8")
        file_mutants = generate_mutants_for_file(
            rel_path=rel_path,
            source_text=source_text,
            changed_lines=changed_by_file[rel_path],
            max_mutants=max_mutants_per_file,
        )
        for m in file_mutants:
            digest = m.mutant_id.rsplit("_", 1)[-1]
            global_id = f"mut_{len(all_mutants) + 1:03d}_{digest}"
            all_mutants.append(
                MutantCandidate(
                    mutant_id=global_id,
                    file_path=m.file_path,
                    line_number=m.line_number,
                    col_offset=m.col_offset,
                    end_line_number=m.end_line_number,
                    end_col_offset=m.end_col_offset,
                    operator=m.operator,
                    original_code=m.original_code,
                    mutated_code=m.mutated_code,
                    mutated_file_source=m.mutated_file_source,
                    unified_diff=m.unified_diff,
                )
            )
            if max_total_mutants is not None and len(all_mutants) >= max_total_mutants:
                return all_mutants

    return all_mutants


def compute_mutation_score_metrics(results: Sequence[MutantEvaluationResult]) -> Dict[str, Any]:
    """
    Computes mutation score over evaluated mutants.

    - INVALID_MUTANT and INFRASTRUCTURE_ERROR never count as killed and are excluded
      from the denominator.
    - TIMED_OUT is non-killed and remains in the denominator.
    - TARGET_IMPORT_CRASH is kept distinct from INFRASTRUCTURE_ERROR, is NOT automatically
      counted as KILLED, and remains in the denominator so import-time target crashes
      cannot silently inflate the mutation score.
    """
    killed = sum(1 for r in results if r.status == MutantStatus.KILLED)
    survived = sum(1 for r in results if r.status == MutantStatus.SURVIVED)
    timed_out = sum(1 for r in results if r.status == MutantStatus.TIMED_OUT)
    target_import_crash = sum(1 for r in results if r.status == MutantStatus.TARGET_IMPORT_CRASH)
    invalid = sum(1 for r in results if r.status == MutantStatus.INVALID_MUTANT)
    infra_err = sum(1 for r in results if r.status == MutantStatus.INFRASTRUCTURE_ERROR)

    denominator = killed + survived + timed_out + target_import_crash
    score = round((killed / denominator), 4) if denominator > 0 else 0.0

    return {
        "mutants_total": len(results),
        "mutants_valid_evaluated": denominator,
        "mutants_killed": killed,
        "mutants_survived": survived,
        "mutants_timed_out": timed_out,
        "mutants_target_import_crash": target_import_crash,
        "mutants_invalid": invalid,
        "mutants_infrastructure_error": infra_err,
        "score_denominator": denominator,
        "score_formula": "killed / (killed + survived + timed_out + target_import_crash)",
        "mutation_score": score,
    }


def _build_isolated_subprocess_env() -> Dict[str, str]:
    from .gates.base import build_gate_subprocess_environment

    return build_gate_subprocess_environment()


_GENUINE_INFRA_ERRORS = frozenset({
    FailureClassification.IMPORT_ERROR,
    FailureClassification.COLLECTION_ERROR,
    FailureClassification.DEPENDENCY_ERROR,
    FailureClassification.SYNTAX_ERROR,
    FailureClassification.DOCKER_ERROR,
})

_TARGET_IMPORT_CRASH_EXCEPTIONS = (
    "TypeError:",
    "ValueError:",
    "RuntimeError:",
    "AttributeError:",
    "KeyError:",
    "ZeroDivisionError:",
    "NameError:",
    "LookupError:",
    "ArithmeticError:",
    "AssertionError:",
)


def _is_target_import_crash(
    rc: Optional[int],
    fc: FailureClassification,
    detail: str,
    target_file_path: str,
) -> bool:
    """
    Return True ONLY when evidence proves an import/startup crash originated in `target_file_path`.

    Never classifies genuine harness, missing-dependency, or external import failures as a
    target import crash.
    """
    if rc is None or rc not in (1, 2, 4):
        return False
    if fc not in (FailureClassification.INFRASTRUCTURE_ERROR, FailureClassification.COLLECTION_ERROR):
        return False
    lowered = detail.lower()
    if (
        "modulenotfounderror:" in lowered
        or "importerror:" in lowered
        or "distributionnotfound" in lowered
        or "versionconflict" in lowered
        or "internalerror>" in lowered
        or "no module named pytest" in lowered
        or "unrecognized arguments" in lowered
        or "usageerror:" in lowered
        or "command not found" in lowered
    ):
        return False
    norm_target = target_file_path.replace("\\", "/").strip("/")
    norm_detail = detail.replace("\\", "/")
    if not norm_target or norm_target not in norm_detail:
        return False
    return any(exc_tok in detail for exc_tok in _TARGET_IMPORT_CRASH_EXCEPTIONS)


def _collect_environment_metadata(python_bin: str) -> Dict[str, Any]:
    """Collects non-sensitive Python, pytest, and installed package versions without installing anything."""
    packages: Dict[str, str] = {}
    for pkg_name in ("pytest", "pluggy", "coding-task-factory", "click"):
        try:
            packages[pkg_name] = importlib.metadata.version(pkg_name)
        except importlib.metadata.PackageNotFoundError:
            pass

    py_ver = platform.python_version()
    pytest_ver = packages.get("pytest", "unknown")

    try:
        if Path(python_bin).resolve() != Path(sys.executable).resolve():
            probe = subprocess.run(
                [
                    python_bin,
                    "-c",
                    "import json, platform, importlib.metadata as m; "
                    "print(json.dumps({'python': platform.python_version(), "
                    "'pytest': m.version('pytest') if 'pytest' in {d.metadata['Name'].lower() for d in m.distributions()} else 'unknown'}))",
                ],
                capture_output=True,
                text=True,
                timeout=5.0,
            )
            if probe.returncode == 0 and probe.stdout.strip():
                import json as _json

                parsed = _json.loads(probe.stdout.strip())
                py_ver = str(parsed.get("python", py_ver))
                pytest_ver = str(parsed.get("pytest", pytest_ver))
    except Exception:
        pass

    return {
        "python_version": py_ver,
        "pytest_version": pytest_ver,
        "platform": f"{platform.system()}-{platform.release()}",
        "packages": packages,
    }


def _resolve_base_tree_hash(intake_dir: Path, base_commit: str) -> Optional[str]:
    """Resolves the immutable Git tree SHA-1 for `base_commit` when available."""
    try:
        proc = run_git(["rev-parse", f"{base_commit}^{{tree}}"], cwd=intake_dir, timeout=15.0, check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip().lower()
    except Exception:
        pass
    return None


def _is_regression_runtime_crash(
    reg_rc: Optional[int],
    reg_fc: FailureClassification,
    reg_detail: str,
) -> bool:
    """Return True when a regression failure reflects a mutant-caused runtime error rather than external infra."""
    if reg_rc is None or reg_rc <= 0 or reg_fc != FailureClassification.INFRASTRUCTURE_ERROR:
        return False
    lowered = reg_detail.lower()
    if (
        reg_rc in (3, 5, 126, 127)
        or "internalerror>" in lowered
        or "no module named pytest" in lowered
        or "command not found" in lowered
        or "unrecognized arguments" in lowered
    ):
        return False
    if reg_rc == 1:
        return True
    return any(token in reg_detail for token in ("Traceback", "Error:", "Exception:"))


class DiffScopedMutationEngine:
    """
    Deterministic G3 Mutation Testing engine implementing `evaluate(context)`.

    Mutates only executable AST nodes on lines added/modified by the task's
    reference implementation patch, inside isolated temporary copies derived from
    an ephemeral detached Git worktree (never modifying `workspace/intake/*` or `tasks/*`).
    """

    DEFAULT_PASS_THRESHOLD: float = 0.8
    DEFAULT_PER_MUTANT_TIMEOUT: float = 30.0
    DEFAULT_MAX_MUTANTS: Optional[int] = None

    def __init__(
        self,
        pass_threshold: float = DEFAULT_PASS_THRESHOLD,
        per_mutant_timeout_seconds: float = DEFAULT_PER_MUTANT_TIMEOUT,
        max_mutants: Optional[int] = DEFAULT_MAX_MUTANTS,
        regression_targets: Optional[Sequence[str]] = None,
    ):
        self.pass_threshold = float(pass_threshold)
        self.per_mutant_timeout_seconds = float(per_mutant_timeout_seconds)
        self.max_mutants = max_mutants
        self.regression_targets = list(regression_targets) if regression_targets is not None else [
            "tests/test_basic.py",
            "tests/test_imports.py",
        ]

    def _build_pytest_cmd(
        self,
        python_bin: str,
        targets: Sequence[str],
        is_regression: bool = False,
        sanitize_executable: bool = False,
    ) -> List[str]:
        extra_flags = [] if is_regression else ["-x"]
        py_entry = Path(python_bin).name if sanitize_executable else python_bin
        return [py_entry, "-m", "pytest", *targets, *extra_flags, "-q", "-W", "ignore::DeprecationWarning"]

    def _run_pytest(
        self,
        python_bin: str,
        cwd: Path,
        targets: Sequence[str],
        env: Dict[str, str],
        timeout_seconds: float,
        is_regression: bool = False,
    ) -> Tuple[Optional[int], FailureClassification, str]:
        cmd = self._build_pytest_cmd(python_bin=python_bin, targets=targets, is_regression=is_regression)
        try:
            proc = subprocess.run(
                cmd,
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                env=env,
                timeout=timeout_seconds,
            )
            fc = classify_test_failure(proc.stdout, proc.stderr, proc.returncode, is_nop_context=False)
            if proc.returncode != 0 and is_regression and fc == FailureClassification.ASSERTION_FAILURE:
                fc = FailureClassification.REGRESSION_FAILURE
            detail = _format_bounded_subprocess_detail(proc.stdout or "", proc.stderr or "")
            return proc.returncode, fc, detail
        except subprocess.TimeoutExpired as exc:
            out_s = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err_s = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            streams = _format_bounded_subprocess_detail(out_s, err_s, stream_limit=400)
            msg = f"Pytest exceeded {timeout_seconds}s timeout."
            return None, FailureClassification.TIMEOUT, f"{msg}\n{streams}".strip()
        except Exception as exc:
            return None, FailureClassification.INFRASTRUCTURE_ERROR, str(exc)

    def evaluate_mutant_in_copy(
        self,
        patched_base_dir: Path,
        mutant_work_dir: Path,
        candidate: MutantCandidate,
        feature_test_targets: Sequence[str],
        python_bin: str,
        timeout_seconds: float,
        env: Dict[str, str],
        regression_targets: Optional[Sequence[str]] = None,
    ) -> MutantEvaluationResult:
        """Copies `patched_base_dir` to an isolated `mutant_work_dir`, applies 1 mutant, and runs tests."""
        start_ts = time.monotonic()
        loc = {
            "line": candidate.line_number,
            "col_offset": candidate.col_offset,
            "end_line": candidate.end_line_number,
            "end_col_offset": candidate.end_col_offset,
        }
        feat_cmd = self._build_pytest_cmd(
            python_bin=python_bin,
            targets=feature_test_targets,
            is_regression=False,
            sanitize_executable=True,
        )

        def _make_result(
            *,
            status: MutantStatus,
            feat_rc: Optional[int],
            feat_fc: FailureClassification,
            reg_rc: Optional[int],
            reg_fc: FailureClassification,
            reg_safe: bool,
            reason: str,
            reg_cmd: Optional[List[str]] = None,
            timed_out: bool = False,
            failure_origin: str = "none",
        ) -> MutantEvaluationResult:
            return MutantEvaluationResult(
                mutant_id=candidate.mutant_id,
                file_path=candidate.file_path,
                line_number=candidate.line_number,
                operator=candidate.operator,
                unified_diff=candidate.unified_diff,
                status=status,
                feature_test_exit_code=feat_rc,
                feature_failure_classification=feat_fc,
                regression_test_exit_code=reg_rc,
                regression_failure_classification=reg_fc,
                regression_safe=reg_safe,
                duration_seconds=time.monotonic() - start_ts,
                reason=_sanitize_report_text(reason, (patched_base_dir, mutant_work_dir)),
                source_location=loc,
                feature_command=feat_cmd,
                regression_command=list(reg_cmd or []),
                timed_out=timed_out,
                failure_origin=failure_origin,
            )

        # Validate syntax before touching disk so invalid syntax becomes INVALID_MUTANT cleanly
        try:
            ast.parse(candidate.mutated_file_source, filename=candidate.file_path)
        except SyntaxError as exc:
            return _make_result(
                status=MutantStatus.INVALID_MUTANT,
                feat_rc=None,
                feat_fc=FailureClassification.SYNTAX_ERROR,
                reg_rc=None,
                reg_fc=FailureClassification.NONE,
                reg_safe=False,
                reason=f"Mutated AST failed syntax validation: {exc}",
                failure_origin="syntax_validation",
            )

        shutil.copytree(
            patched_base_dir,
            mutant_work_dir,
            ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"),
        )
        try:
            mut_file = mutant_work_dir / candidate.file_path
            if not mut_file.is_file():
                return _make_result(
                    status=MutantStatus.INVALID_MUTANT,
                    feat_rc=None,
                    feat_fc=FailureClassification.INFRASTRUCTURE_ERROR,
                    reg_rc=None,
                    reg_fc=FailureClassification.NONE,
                    reg_safe=False,
                    reason=f"Mutant target file missing in isolated copy: {candidate.file_path}",
                    failure_origin="infrastructure",
                )

            mut_file.write_text(candidate.mutated_file_source, encoding="utf-8")

            # 1. Run task's feature tests first
            feat_rc, feat_fc, feat_detail = self._run_pytest(
                python_bin=python_bin,
                cwd=mutant_work_dir,
                targets=feature_test_targets,
                env=env,
                timeout_seconds=timeout_seconds,
                is_regression=False,
            )

            # 2. Classify non-behavioral feature test anomalies explicitly before regression check
            if feat_fc == FailureClassification.TIMEOUT:
                return _make_result(
                    status=MutantStatus.TIMED_OUT,
                    feat_rc=feat_rc,
                    feat_fc=feat_fc,
                    reg_rc=None,
                    reg_fc=FailureClassification.NONE,
                    reg_safe=False,
                    reason=f"Feature tests timed out: {feat_detail}",
                    timed_out=True,
                    failure_origin="feature_timeout",
                )

            if feat_fc == FailureClassification.SYNTAX_ERROR:
                return _make_result(
                    status=MutantStatus.INVALID_MUTANT,
                    feat_rc=feat_rc,
                    feat_fc=feat_fc,
                    reg_rc=None,
                    reg_fc=FailureClassification.NONE,
                    reg_safe=False,
                    reason=f"Mutant produced runtime SyntaxError: {feat_detail}",
                    failure_origin="syntax_validation",
                )

            if feat_fc in (
                FailureClassification.IMPORT_ERROR,
                FailureClassification.COLLECTION_ERROR,
                FailureClassification.DEPENDENCY_ERROR,
                FailureClassification.DOCKER_ERROR,
                FailureClassification.INFRASTRUCTURE_ERROR,
            ):
                if _is_target_import_crash(feat_rc, feat_fc, feat_detail, candidate.file_path):
                    return _make_result(
                        status=MutantStatus.TARGET_IMPORT_CRASH,
                        feat_rc=feat_rc,
                        feat_fc=feat_fc,
                        reg_rc=None,
                        reg_fc=FailureClassification.NONE,
                        reg_safe=False,
                        reason=(
                            f"Target-code import/startup crash before test execution (pytest exit code {feat_rc}, "
                            f"origin={candidate.file_path}; NOT counted as KILLED or excluded to inflate score): "
                            f"{feat_detail}"
                        ),
                        failure_origin="target_import",
                    )
                infra_reason = f"Infrastructure/import/collection failure ({feat_fc.value}): {feat_detail}"
                if feat_fc == FailureClassification.INFRASTRUCTURE_ERROR and feat_rc == 4:
                    infra_reason = (
                        "Startup failure before feature tests executed without confirmed target-file traceback "
                        f"(pytest exit code 4; classified as INFRASTRUCTURE_ERROR): {feat_detail}"
                    )
                return _make_result(
                    status=MutantStatus.INFRASTRUCTURE_ERROR,
                    feat_rc=feat_rc,
                    feat_fc=feat_fc,
                    reg_rc=None,
                    reg_fc=FailureClassification.NONE,
                    reg_safe=False,
                    reason=infra_reason,
                    failure_origin="infrastructure",
                )

            # 3. Run baseline regression suite inside the same isolated copy
            effective_reg_targets = list(self.regression_targets if regression_targets is None else regression_targets)
            reg_targets = [t for t in effective_reg_targets if (mutant_work_dir / t).exists()]
            reg_cmd: List[str] = []
            if reg_targets:
                reg_cmd = self._build_pytest_cmd(
                    python_bin=python_bin,
                    targets=reg_targets,
                    is_regression=True,
                    sanitize_executable=True,
                )
                reg_rc, reg_fc, reg_detail = self._run_pytest(
                    python_bin=python_bin,
                    cwd=mutant_work_dir,
                    targets=reg_targets,
                    env=env,
                    timeout_seconds=timeout_seconds,
                    is_regression=True,
                )
            else:
                reg_rc, reg_fc, reg_detail = 0, FailureClassification.NONE, ""

            reg_safe = (reg_rc == 0)

            # Case A: If feature tests already produced a valid behavioral kill, preserve KILLED
            # even if the regression suite subsequently timed out or failed (record regression info separately).
            if feat_rc != 0 and feat_fc == FailureClassification.ASSERTION_FAILURE:
                kill_reason = "Mutant killed by feature behavioral assertion failure."
                if reg_fc == FailureClassification.TIMEOUT:
                    kill_reason = (
                        "Mutant killed by feature behavioral assertion failure "
                        "(regression suite subsequently timed out)."
                    )
                return _make_result(
                    status=MutantStatus.KILLED,
                    feat_rc=feat_rc,
                    feat_fc=feat_fc,
                    reg_rc=reg_rc,
                    reg_fc=reg_fc,
                    reg_safe=reg_safe,
                    reason=kill_reason,
                    reg_cmd=reg_cmd,
                    timed_out=(reg_fc == FailureClassification.TIMEOUT),
                    failure_origin="feature_assertion",
                )

            if reg_fc == FailureClassification.TIMEOUT:
                return _make_result(
                    status=MutantStatus.TIMED_OUT,
                    feat_rc=feat_rc,
                    feat_fc=feat_fc,
                    reg_rc=reg_rc,
                    reg_fc=reg_fc,
                    reg_safe=False,
                    reason=f"Regression tests timed out: {reg_detail}",
                    reg_cmd=reg_cmd,
                    timed_out=True,
                    failure_origin="regression_timeout",
                )

            # Case B: Feature tests passed; only genuine external infra/import/collection/dep errors
            # leave regression status as INFRASTRUCTURE_ERROR. Mutant-caused runtime failures in
            # regression remain SURVIVED with regression_safe=False (never excluded or counted as KILLED).
            is_reg_runtime_crash = _is_regression_runtime_crash(reg_rc, reg_fc, reg_detail)
            if reg_fc in _GENUINE_INFRA_ERRORS or (
                reg_fc == FailureClassification.INFRASTRUCTURE_ERROR and not is_reg_runtime_crash
            ):
                return _make_result(
                    status=MutantStatus.INFRASTRUCTURE_ERROR,
                    feat_rc=feat_rc,
                    feat_fc=feat_fc,
                    reg_rc=reg_rc,
                    reg_fc=reg_fc,
                    reg_safe=False,
                    reason=f"Regression suite hit infrastructure failure ({reg_fc.value}): {reg_detail}",
                    reg_cmd=reg_cmd,
                    failure_origin="infrastructure",
                )

            surv_reason = "Mutant survived all feature tests."
            fail_origin = "none"
            if not reg_safe:
                fail_origin = "regression_runtime" if is_reg_runtime_crash else "regression_assertion"
                if is_reg_runtime_crash:
                    surv_reason = (
                        "Mutant survived feature tests; baseline regression suite hit runtime failure "
                        f"(not counted as killed): {reg_detail}"
                    )
                else:
                    surv_reason = (
                        "Mutant survived feature tests; baseline regression suite failed independently "
                        "(not counted as killed)."
                    )
            return _make_result(
                status=MutantStatus.SURVIVED,
                feat_rc=feat_rc,
                feat_fc=feat_fc,
                reg_rc=reg_rc,
                reg_fc=reg_fc,
                reg_safe=reg_safe,
                reason=surv_reason,
                reg_cmd=reg_cmd,
                failure_origin=fail_origin,
            )
        finally:
            shutil.rmtree(mutant_work_dir, ignore_errors=True)

    def _build_and_persist_report(
        self,
        *,
        context: Any,
        framework_status: str,
        patch_hash: str,
        base_tree_hash: Optional[str],
        feature_test_targets: List[str],
        regression_targets: List[str],
        baseline_reg_ok: Optional[bool],
        timeout_seconds: float,
        max_mutants: Optional[int],
        env_metadata: Dict[str, Any],
        results: List[MutantEvaluationResult],
        error_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Constructs a reproducible canonical mutation report, hashes it, and persists atomically."""
        manifest = context.task_manifest
        summary = compute_mutation_score_metrics(results)
        canonical_payload: Dict[str, Any] = {
            "report_schema_version": MUTATION_REPORT_SCHEMA_VERSION,
            "engine": "DiffScopedMutationEngine",
            "engine_version": MUTATION_ENGINE_VERSION,
            "framework_status": framework_status,
            "task_id": manifest.task_id,
            "task_name": manifest.task_name,
            "base_commit": manifest.base_commit,
            "base_tree_hash": base_tree_hash,
            "patch_hash": patch_hash,
            "test_hash": manifest.test_hash,
            "feature_test_targets": list(feature_test_targets),
            "regression_targets": list(regression_targets),
            "baseline_regression_verified": baseline_reg_ok,
            "timeout_seconds": float(timeout_seconds),
            "max_mutants": max_mutants,
            "pass_threshold": self.pass_threshold,
            "environment": env_metadata,
            "generated_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            **summary,
            "mutants": [r.to_dict() for r in results],
        }
        if error_reason is not None:
            canonical_payload["error_reason"] = _sanitize_report_text(
                error_reason, (context.workspace_root, context.task_dir, context.intake_dir)
            )

        # Compute deterministic hash over canonical payload excluding report_sha256 itself
        report_sha256 = hashlib.sha256(
            serialize_json_deterministic(canonical_payload).encode("utf-8")
        ).hexdigest()
        persisted_payload = dict(canonical_payload)
        persisted_payload["report_sha256"] = report_sha256

        custom_reports_dir = context.options.get("mutation_reports_dir")
        if custom_reports_dir:
            report_path = (
                Path(custom_reports_dir) / manifest.task_id / "mutation_report.json"
            ).resolve()
        else:
            repo_id = manifest.task_name.split("/")[0] if "/" in manifest.task_name else "click"
            report_path = (
                context.workspace_root
                / "validation"
                / repo_id
                / manifest.base_commit
                / "mutation"
                / manifest.task_id
                / "mutation_report.json"
            ).resolve()

        report_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_file = report_path.with_suffix(".tmp")
        tmp_file.write_text(serialize_json_deterministic(persisted_payload), encoding="utf-8")
        tmp_file.replace(report_path)

        returned_payload = dict(persisted_payload)
        returned_payload["blocked"] = False
        returned_payload["mutation_report_sha256"] = report_sha256
        returned_payload["mutation_report_path"] = report_path.as_posix()
        return returned_payload

    def evaluate(self, context: Any) -> Dict[str, Any]:
        """
        Executes deterministic diff-scoped mutation testing against `context`
        and persists per-task evidence under workspace/validation/<repo>/<sha>/mutation/.
        """
        task_dir: Path = context.task_dir
        manifest = context.task_manifest
        patch_path = task_dir / "solution" / "implementation.patch"
        if not patch_path.is_file():
            return {
                "framework_status": "PATCH_MISSING",
                "blocked": True,
                "error_reason": f"Reference patch not found: {patch_path}",
            }

        timeout_per_mutant = float(context.options.get("mutation_timeout_seconds", self.per_mutant_timeout_seconds))
        max_mutants_opt = context.options.get("max_mutants", self.max_mutants)
        reg_override = context.options.get("mutation_regression_targets")
        effective_regression_targets = (
            list(reg_override) if reg_override is not None else list(self.regression_targets)
        )
        patch_hash = compute_file_sha256(patch_path)
        env_metadata = _collect_environment_metadata(context.python_bin)
        base_tree_hash = _resolve_base_tree_hash(context.intake_dir, manifest.base_commit)

        tests_dir = task_dir / "tests"
        test_files = sorted(tests_dir.glob("test_*.py")) if tests_dir.is_dir() else []
        feature_targets = [f"tests/{tf.name}" for tf in test_files]

        patch_text = patch_path.read_text(encoding="utf-8")
        if not patch_text.strip():
            return self._build_and_persist_report(
                context=context,
                framework_status="EMPTY_PATCH",
                patch_hash=patch_hash,
                base_tree_hash=base_tree_hash,
                feature_test_targets=feature_targets,
                regression_targets=effective_regression_targets,
                baseline_reg_ok=None,
                timeout_seconds=timeout_per_mutant,
                max_mutants=max_mutants_opt,
                env_metadata=env_metadata,
                results=[],
                error_reason="Reference patch is empty; no executable lines available to mutate.",
            )

        if not test_files:
            return {
                "framework_status": "TESTS_MISSING",
                "blocked": True,
                "error_reason": f"No feature test files found under {tests_dir}",
            }

        env = _build_isolated_subprocess_env()

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            wt_path = td_path / "base_patched_wt"
            run_git(
                ["worktree", "add", "--detach", str(wt_path), manifest.base_commit],
                cwd=context.intake_dir,
                timeout=60.0,
            )
            try:
                apply_proc = subprocess.run(
                    ["git", "apply", str(patch_path.resolve())],
                    cwd=wt_path,
                    capture_output=True,
                    text=True,
                    timeout=30.0,
                )
                if apply_proc.returncode != 0:
                    return {
                        "framework_status": "PATCH_APPLY_FAILED",
                        "blocked": True,
                        "error_reason": f"Failed to apply reference patch cleanly: {apply_proc.stderr.strip()}",
                    }

                # Copy task's feature tests into the isolated worktree template
                for tf in test_files:
                    (wt_path / "tests" / tf.name).write_text(tf.read_text(encoding="utf-8"), encoding="utf-8")

                # Generate mutants strictly scoped to added/modified patch lines
                candidates = generate_mutants_from_patch(
                    patched_repo_dir=wt_path,
                    patch_text=patch_text,
                    max_total_mutants=max_mutants_opt,
                )

                baseline_reg_targets = [t for t in effective_regression_targets if (wt_path / t).exists()]
                if not candidates:
                    return self._build_and_persist_report(
                        context=context,
                        framework_status="NO_MUTABLE_AST_NODES",
                        patch_hash=patch_hash,
                        base_tree_hash=base_tree_hash,
                        feature_test_targets=feature_targets,
                        regression_targets=baseline_reg_targets,
                        baseline_reg_ok=None,
                        timeout_seconds=timeout_per_mutant,
                        max_mutants=max_mutants_opt,
                        env_metadata=env_metadata,
                        results=[],
                        error_reason="Patch modified no supported executable Python AST statements.",
                    )

                # Verify unmutated regression baseline in one copy before mutant loop
                baseline_reg_ok = True
                if baseline_reg_targets:
                    reg_rc, _, _ = self._run_pytest(
                        python_bin=context.python_bin,
                        cwd=wt_path,
                        targets=baseline_reg_targets,
                        env=env,
                        timeout_seconds=timeout_per_mutant,
                        is_regression=True,
                    )
                    baseline_reg_ok = (reg_rc == 0)

                results: List[MutantEvaluationResult] = []
                for idx, cand in enumerate(candidates):
                    mut_dir = td_path / f"mutant_{idx:03d}"
                    res = self.evaluate_mutant_in_copy(
                        patched_base_dir=wt_path,
                        mutant_work_dir=mut_dir,
                        candidate=cand,
                        feature_test_targets=feature_targets,
                        python_bin=context.python_bin,
                        timeout_seconds=timeout_per_mutant,
                        env=env,
                        regression_targets=effective_regression_targets,
                    )
                    results.append(res)

                return self._build_and_persist_report(
                    context=context,
                    framework_status="EXECUTED",
                    patch_hash=patch_hash,
                    base_tree_hash=base_tree_hash,
                    feature_test_targets=feature_targets,
                    regression_targets=baseline_reg_targets,
                    baseline_reg_ok=baseline_reg_ok,
                    timeout_seconds=timeout_per_mutant,
                    max_mutants=max_mutants_opt,
                    env_metadata=env_metadata,
                    results=results,
                )
            finally:
                run_git(
                    ["worktree", "remove", "--force", str(wt_path)],
                    cwd=context.intake_dir,
                    timeout=30.0,
                )
