"""
Typed JSON RPC router between Zone 0 host orchestrator and Zone 1 offline worker (P0-4).

Enforces:
- Fixed allowlisted tool set (zero arbitrary shell execution, zero docker.sock access).
- Canonical POSIX path boundaries and `src/` write allowlisting.
- Strict outbound response sanitization & canary-leak blocking before data reaches any LLM.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from task_factory.registry import get_approved_repository, is_path_in_source_allowlist

from .blind_solver_models import WorkerRPCRouterProtocol

ALLOWED_RPC_METHODS = frozenset(
    {
        "list_files",
        "read_file",
        "write_file",
        "delete_file",
        "search_text",
        "run_baseline_pytest",
        "submit",
    }
)

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class RPCValidationError(ValueError):
    """Raised on invalid RPC method names or malformed path/schema parameters."""


class RPCSecurityViolation(ValueError):
    """Raised when an RPC response leaks protected canary data or attempts boundary bypass."""


def _validate_rel_posix_path(raw_path: Any, *, allow_empty: bool = False) -> str:
    if not isinstance(raw_path, str):
        raise RPCValidationError(f"Path must be a string, got {type(raw_path).__name__}")
    cleaned = raw_path.strip()
    if allow_empty and cleaned in ("", "."):
        return "."
    if not cleaned or "\x00" in cleaned or "\\" in cleaned or ":" in cleaned or cleaned.startswith("/"):
        raise RPCValidationError(f"Unsafe relative POSIX path: {raw_path!r}")
    norm = posixpath.normpath(cleaned)
    if norm in ("", "..") or norm.startswith("../") or norm.startswith("/"):
        raise RPCValidationError(f"Path traversal forbidden: {raw_path!r}")
    parts = PurePosixPath(norm).parts
    if any(p in (".git", "solution", "task.toml") for p in parts):
        raise RPCValidationError(f"Forbidden repository segment in path: {raw_path!r}")
    return norm


def _sanitize_text_field(
    value: str,
    *,
    redact_values: Iterable[str],
    forbidden_canaries: Tuple[str, ...],
    max_bytes: int,
) -> str:
    for canary in forbidden_canaries:
        if canary and canary in value:
            raise RPCSecurityViolation("Protected canary content detected inside worker RPC response.")
    no_ansi = _ANSI_ESCAPE_RE.sub("", value)
    no_ctrl = _CTRL_CHARS_RE.sub("", no_ansi)
    cleaned = no_ctrl
    sorted_redacts = sorted(
        {v for v in redact_values if v and isinstance(v, str)},
        key=len,
        reverse=True,
    )
    for val in sorted_redacts:
        cleaned = cleaned.replace(val, "***REDACTED***")
        cleaned = cleaned.replace(val.replace("\\", "/"), "***REDACTED***")
        cleaned = cleaned.replace(val.replace("/", "\\"), "***REDACTED***")
    cleaned = re.sub(r"[A-Za-z]:[/\\][^\r\n'\";]+?(?=(?:\s+[a-z_]+=|['\";\r\n]|$))", "***HOST_PATH***", cleaned)
    cleaned = re.sub(r"/(?:Users|home|var/folders|mnt/[a-z])/[^\s'\";]+", "***HOST_PATH***", cleaned)
    cleaned = re.sub(
        r"(?i)(GEMINI_API_KEY|GOOGLE_API_KEY|GITHUB_TOKEN|api[_-]?key)\s*[:=]\s*['\"]?([A-Za-z0-9_\-\.]{6,})['\"]?",
        lambda m: f"{m.group(1)}=***REDACTED***",
        cleaned,
    )
    encoded = cleaned.encode("utf-8", errors="replace")
    if len(encoded) > max_bytes:
        cleaned = encoded[:max_bytes].decode("utf-8", errors="ignore") + "\n...[truncated]..."
    return cleaned


def sanitize_tool_response_for_model(
    response: Dict[str, Any],
    *,
    redact_values: Iterable[str] = (),
    forbidden_canaries: Iterable[str] = (),
    max_text_bytes: int = 16384,
) -> Dict[str, Any]:
    """
    Sanitizes every Zone 1 RPC response before returning it to the Gemini prompt context.
    Recursively scrubs strings, truncates oversized outputs, and aborts on canary leakage.
    """
    canaries = tuple(c for c in forbidden_canaries if isinstance(c, str) and len(c) >= 6)
    redacts = tuple(r for r in redact_values if isinstance(r, str) and r)

    def _walk(obj: Any) -> Any:
        if isinstance(obj, str):
            return _sanitize_text_field(
                obj,
                redact_values=redacts,
                forbidden_canaries=canaries,
                max_bytes=max_text_bytes,
            )
        if isinstance(obj, list):
            return [_walk(item) for item in obj[:500]]
        if isinstance(obj, dict):
            return {_walk(str(k)): _walk(v) for k, v in obj.items()}
        return obj

    if not isinstance(response, dict):
        raise RPCValidationError("Worker RPC returned non-dict response.")
    return _walk(response)


class WorkerRPCRouter(WorkerRPCRouterProtocol):
    """
    Zone 0 router translating typed solver tool calls into narrow Zone 1 worker RPCs.
    Rejects raw shell execution, path escapes, unauthorized writes, and non-baseline test paths.
    """

    def __init__(
        self,
        *,
        repo_id: str,
        executor: Callable[[Dict[str, Any]], Dict[str, Any]],
        redact_values: Iterable[str] = (),
        forbidden_canaries: Iterable[str] = (),
        max_writes_per_run: int = 64,
    ) -> None:
        get_approved_repository(repo_id)
        self.repo_id = repo_id
        self._executor = executor
        self._redact_values = tuple(redact_values)
        self._forbidden_canaries = tuple(forbidden_canaries)
        self._max_writes_per_run = max_writes_per_run
        self._write_count = 0
        self.submitted_summary: Optional[str] = None

    def _validate_request(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if method not in ALLOWED_RPC_METHODS:
            raise RPCValidationError(
                f"RPC method '{method}' is prohibited. Allowed methods: {sorted(ALLOWED_RPC_METHODS)}"
            )
        if not isinstance(params, dict):
            raise RPCValidationError("RPC params must be a JSON object.")

        if method == "list_files":
            rel_dir = _validate_rel_posix_path(params.get("dir", "."), allow_empty=True)
            max_entries = max(1, min(500, int(params.get("max_entries", 200))))
            return {"method": method, "params": {"dir": rel_dir, "max_entries": max_entries}}

        if method == "read_file":
            rel_path = _validate_rel_posix_path(params.get("path"))
            start_line = max(1, int(params.get("start_line", 1)))
            end_line = max(start_line, min(start_line + 399, int(params.get("end_line", start_line + 199))))
            return {
                "method": method,
                "params": {"path": rel_path, "start_line": start_line, "end_line": end_line},
            }

        if method == "write_file":
            rel_path = _validate_rel_posix_path(params.get("path"))
            if not is_path_in_source_allowlist(rel_path, self.repo_id):
                raise RPCValidationError(
                    f"write_file target '{rel_path}' is outside the approved source allowlist for '{self.repo_id}'."
                )
            content = params.get("content")
            if not isinstance(content, str):
                raise RPCValidationError("write_file 'content' must be a string.")
            if len(content.encode("utf-8")) > 256 * 1024:
                raise RPCValidationError("write_file content exceeds 256 KiB limit.")
            self._write_count += 1
            if self._write_count > self._max_writes_per_run:
                raise RPCValidationError("Exceeded maximum write_file calls per solve attempt.")
            return {"method": method, "params": {"path": rel_path, "content": content}}

        if method == "delete_file":
            rel_path = _validate_rel_posix_path(params.get("path"))
            if not is_path_in_source_allowlist(rel_path, self.repo_id):
                raise RPCValidationError(
                    f"delete_file target '{rel_path}' is outside the approved source allowlist."
                )
            return {"method": method, "params": {"path": rel_path}}

        if method == "search_text":
            pattern = params.get("pattern")
            if not isinstance(pattern, str) or not pattern or len(pattern) > 200:
                raise RPCValidationError("search_text 'pattern' must be a non-empty string (<= 200 chars).")
            rel_dir = _validate_rel_posix_path(params.get("dir", "src"), allow_empty=True)
            max_matches = max(1, min(100, int(params.get("max_matches", 50))))
            return {
                "method": method,
                "params": {"pattern": pattern, "dir": rel_dir, "max_matches": max_matches},
            }

        if method == "run_baseline_pytest":
            raw_paths = params.get("test_paths")
            if not isinstance(raw_paths, list) or not raw_paths:
                raise RPCValidationError("run_baseline_pytest requires non-empty 'test_paths' under tests/.")
            norm_paths: List[str] = []
            for p in raw_paths[:20]:
                np = _validate_rel_posix_path(p)
                parts = PurePosixPath(np).parts
                if not parts or parts[0] != "tests":
                    raise RPCValidationError(
                        f"run_baseline_pytest path must remain inside baseline 'tests/': {p!r}"
                    )
                norm_paths.append(np)
            keyword = params.get("keyword")
            if keyword is not None:
                if not isinstance(keyword, str) or len(keyword) > 100 or not re.fullmatch(r"[A-Za-z0-9_.\- ]+", keyword):
                    raise RPCValidationError("Invalid pytest -k keyword filter.")
            return {"method": method, "params": {"test_paths": norm_paths, "keyword": keyword}}

        # method == "submit"
        summary = params.get("summary", "")
        if not isinstance(summary, str):
            summary = str(summary)
        return {"method": "submit", "params": {"summary": summary[:1000]}}

    def call(self, method: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Validates, executes, and sanitizes one Zone 1 worker RPC."""
        try:
            validated = self._validate_request(method, params)
        except RPCValidationError as exc:
            return sanitize_tool_response_for_model(
                {"ok": False, "error": f"RPC validation rejected: {exc}"},
                redact_values=self._redact_values,
                forbidden_canaries=self._forbidden_canaries,
            )

        if validated["method"] == "submit":
            self.submitted_summary = validated["params"]["summary"]
            return {"ok": True, "submitted": True}

        raw_resp = self._executor(validated)
        return sanitize_tool_response_for_model(
            raw_resp,
            redact_values=self._redact_values,
            forbidden_canaries=self._forbidden_canaries,
        )


def make_local_repo_rpc_executor(
    repo_root: Path,
    *,
    python_bin: Optional[str] = None,
    subproc_env: Optional[Dict[str, str]] = None,
) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
    """
    Creates an isolated workspace-confined RPC executor operating ONLY inside `repo_root`
    (used both by container worker entrypoint logic and Phase 4 offline unit tests).
    """
    import subprocess
    import sys

    root_resolved = repo_root.resolve()
    py_exe = python_bin or sys.executable

    def _safe_resolve(rel: str) -> Path:
        if rel != ".":
            cur = root_resolved
            for comp in PurePosixPath(rel).parts:
                cur = cur / comp
                if cur.is_symlink():
                    raise RPCValidationError(f"Symlink component forbidden: {rel!r}")
        candidate = (root_resolved / rel).resolve()
        if candidate != root_resolved and root_resolved not in candidate.parents:
            raise RPCValidationError(f"Path escapes worker repository root: {rel!r}")
        return candidate

    def _execute(payload: Dict[str, Any]) -> Dict[str, Any]:
        method = payload["method"]
        params = payload["params"]

        if method == "list_files":
            target = _safe_resolve(params["dir"])
            if not target.is_dir():
                return {"ok": False, "error": f"Not a directory: {params['dir']}"}
            entries: List[str] = []
            for dp, dirnames, filenames in os.walk(target, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d != "__pycache__")
                for fn in sorted(filenames):
                    if fn.startswith(".") or fn.endswith((".pyc", ".pyo")):
                        continue
                    rel_f = (Path(dp) / fn).relative_to(root_resolved).as_posix()
                    entries.append(rel_f)
                    if len(entries) >= params["max_entries"]:
                        return {"ok": True, "files": entries, "truncated": True}
            return {"ok": True, "files": entries, "truncated": False}

        if method == "read_file":
            target = _safe_resolve(params["path"])
            if not target.is_file():
                return {"ok": False, "error": f"File not found: {params['path']}"}
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
            s = max(1, int(params["start_line"]))
            e = min(len(lines), int(params["end_line"]))
            chunk = "\n".join(f"{i}: {lines[i - 1]}" for i in range(s, e + 1))
            return {"ok": True, "path": params["path"], "start_line": s, "end_line": e, "content": chunk}

        if method == "write_file":
            target = _safe_resolve(params["path"])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(params["content"], encoding="utf-8", newline="\n")
            return {"ok": True, "path": params["path"], "bytes_written": len(params["content"].encode("utf-8"))}

        if method == "delete_file":
            target = _safe_resolve(params["path"])
            if not target.exists():
                return {"ok": False, "error": f"File not found: {params['path']}"}
            target.unlink()
            return {"ok": True, "path": params["path"], "deleted": True}

        if method == "search_text":
            target = _safe_resolve(params["dir"])
            if not target.exists():
                return {"ok": False, "error": f"Directory not found: {params['dir']}"}
            pat = params["pattern"]
            matches: List[Dict[str, Any]] = []
            for dp, dirnames, filenames in os.walk(target, followlinks=False):
                dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d != "__pycache__")
                for fn in sorted(filenames):
                    if not fn.endswith((".py", ".md", ".txt", ".toml", ".rst")):
                        continue
                    fp = Path(dp) / fn
                    rel_f = fp.relative_to(root_resolved).as_posix()
                    try:
                        text = fp.read_text(encoding="utf-8", errors="replace")
                    except OSError:
                        continue
                    for idx, line in enumerate(text.splitlines(), start=1):
                        if pat in line:
                            matches.append({"file": rel_f, "line": idx, "text": line[:200]})
                            if len(matches) >= params["max_matches"]:
                                return {"ok": True, "matches": matches, "truncated": True}
            return {"ok": True, "matches": matches, "truncated": False}

        if method == "run_baseline_pytest":
            cmd = [py_exe, "-m", "pytest", "-q", "--maxfail=10", "-o", "cache_dir=/tmp/pytest_cache"]
            for tp in params["test_paths"]:
                resolved_tp = _safe_resolve(tp)
                if not resolved_tp.exists():
                    return {"ok": False, "error": f"Baseline test path not found: {tp}"}
                cmd.append(tp)
            if params.get("keyword"):
                cmd.extend(["-k", params["keyword"]])
            env = dict(subproc_env) if subproc_env is not None else None
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(root_resolved),
                    capture_output=True,
                    text=True,
                    timeout=45,
                    env=env,
                    shell=False,
                )
                return {
                    "ok": proc.returncode == 0,
                    "exit_code": proc.returncode,
                    "stdout": proc.stdout[-8000:],
                    "stderr": proc.stderr[-4000:],
                }
            except subprocess.TimeoutExpired:
                return {"ok": False, "exit_code": 124, "error": "Baseline pytest timed out after 45s."}

        return {"ok": False, "error": f"Unsupported RPC method: {method}"}

    return _execute


WORKERS_RPC_SCRIPT = '''"""Read-only containerized Zone 1 RPC worker script (`python -I -B /verifier_rpc/worker_rpc.py`)."""
from __future__ import annotations

import json
import os
import posixpath
import re
import subprocess
import sys
from pathlib import Path, PurePosixPath

sys.dont_write_bytecode = True

REPO_ROOT = Path("/repo").resolve()
ALLOWED_WRITE_RE = re.compile(r"^src/click/.+\\.py$")
FORBIDDEN_NAMES = {"conftest.py", "sitecustomize.py", "usercustomize.py", "pyproject.toml", "setup.py", "setup.cfg", "task.toml"}


def _norm_rel(raw: str, *, allow_empty: bool = False) -> str:
    cleaned = str(raw).strip()
    if allow_empty and cleaned in ("", "."):
        return "."
    if not cleaned or "\\x00" in cleaned or "\\\\" in cleaned or ":" in cleaned or cleaned.startswith("/"):
        raise ValueError(f"Unsafe path: {raw!r}")
    norm = posixpath.normpath(cleaned)
    if norm in ("", "..") or norm.startswith("../"):
        raise ValueError(f"Traversal forbidden: {raw!r}")
    parts = PurePosixPath(norm).parts
    if any(p in (".git", "solution", "task.toml") for p in parts):
        raise ValueError(f"Forbidden path segment: {raw!r}")
    return norm


def _is_allowed_write_path(rel: str) -> bool:
    parts = PurePosixPath(rel).parts
    return bool(
        ALLOWED_WRITE_RE.match(rel)
        and not any(p.startswith(".") or p == "__pycache__" or p.endswith(".egg-info") for p in parts)
        and "tests" not in parts
        and parts[-1] not in FORBIDDEN_NAMES
        and not parts[-1].endswith(".pth")
        and not parts[-1].startswith("test_")
        and not parts[-1].endswith("_test.py")
    )


def _resolve(rel: str) -> Path:
    if rel != ".":
        cur = REPO_ROOT
        for comp in PurePosixPath(rel).parts:
            cur = cur / comp
            if cur.is_symlink():
                raise ValueError(f"Symlinks forbidden: {rel!r}")
    target = (REPO_ROOT / rel).resolve()
    if target != REPO_ROOT and REPO_ROOT not in target.parents:
        raise ValueError(f"Path escapes /repo: {rel!r}")
    return target


def handle(req: dict) -> dict:
    method = req["method"]
    params = req["params"]

    if method == "list_files":
        base = _resolve(_norm_rel(params.get("dir", "."), allow_empty=True))
        if not base.is_dir():
            return {"ok": False, "error": "Not a directory"}
        cap = max(1, min(500, int(params.get("max_entries", 200))))
        files = []
        for dp, dns, fns in os.walk(base, followlinks=False):
            dns[:] = sorted(d for d in dns if not d.startswith(".") and d != "__pycache__")
            for fn in sorted(fns):
                if fn.startswith(".") or fn.endswith((".pyc", ".pyo")):
                    continue
                files.append((Path(dp) / fn).relative_to(REPO_ROOT).as_posix())
                if len(files) >= cap:
                    return {"ok": True, "files": files, "truncated": True}
        return {"ok": True, "files": files, "truncated": False}

    if method == "read_file":
        rel = _norm_rel(params["path"])
        target = _resolve(rel)
        if not target.is_file():
            return {"ok": False, "error": "File not found"}
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        s = max(1, int(params.get("start_line", 1)))
        e = min(len(lines), int(params.get("end_line", s + 199)))
        content = "\\n".join(f"{i}: {lines[i - 1]}" for i in range(s, e + 1))
        return {"ok": True, "path": rel, "start_line": s, "end_line": e, "content": content}

    if method == "write_file":
        rel = _norm_rel(params["path"])
        if not _is_allowed_write_path(rel):
            return {"ok": False, "error": "Write path not in source allowlist"}
        target = _resolve(rel)
        missing_parents = []
        cur_p = target.parent
        while cur_p != REPO_ROOT and not cur_p.exists():
            missing_parents.append(cur_p)
            cur_p = cur_p.parent
        target.parent.mkdir(parents=True, exist_ok=True)
        for new_dir in missing_parents:
            try:
                os.chmod(new_dir, 0o777)
            except OSError:
                pass
        content = params["content"]
        target.write_text(content, encoding="utf-8", newline="\\n")
        return {"ok": True, "path": rel, "bytes_written": len(content.encode("utf-8"))}

    if method == "delete_file":
        rel = _norm_rel(params["path"])
        if not _is_allowed_write_path(rel):
            return {"ok": False, "error": "Delete path not in source allowlist"}
        target = _resolve(rel)
        if not target.is_file():
            return {"ok": False, "error": "File not found"}
        target.unlink()
        return {"ok": True, "path": rel, "deleted": True}

    if method == "search_text":
        base = _resolve(_norm_rel(params.get("dir", "src"), allow_empty=True))
        pat = str(params["pattern"])
        cap = max(1, min(100, int(params.get("max_matches", 50))))
        matches = []
        for dp, dns, fns in os.walk(base, followlinks=False):
            dns[:] = sorted(d for d in dns if not d.startswith(".") and d != "__pycache__")
            for fn in sorted(fns):
                if not fn.endswith((".py", ".md", ".txt", ".toml", ".rst")):
                    continue
                fp = Path(dp) / fn
                rel = fp.relative_to(REPO_ROOT).as_posix()
                text = fp.read_text(encoding="utf-8", errors="replace")
                for idx, line in enumerate(text.splitlines(), start=1):
                    if pat in line:
                        matches.append({"file": rel, "line": idx, "text": line[:200]})
                        if len(matches) >= cap:
                            return {"ok": True, "matches": matches, "truncated": True}
        return {"ok": True, "matches": matches, "truncated": False}

    if method == "run_baseline_pytest":
        paths = []
        for raw_p in params.get("test_paths", []):
            np = _norm_rel(raw_p)
            if not PurePosixPath(np).parts[0] == "tests":
                return {"ok": False, "error": "Only baseline tests/ paths permitted"}
            _resolve(np)
            paths.append(np)
        cmd = [sys.executable, "-B", "-m", "pytest", "-q", "--maxfail=10", "-o", "cache_dir=/tmp/pytest_cache"] + paths
        if params.get("keyword"):
            cmd.extend(["-k", str(params["keyword"])])
        child_env = dict(os.environ)
        child_env["PYTHONPATH"] = str(REPO_ROOT / "src")
        proc = subprocess.run(cmd, cwd=str(REPO_ROOT), env=child_env, capture_output=True, text=True, timeout=45, shell=False)
        return {
            "ok": proc.returncode == 0,
            "exit_code": proc.returncode,
            "stdout": proc.stdout[-8000:],
            "stderr": proc.stderr[-4000:],
        }

    return {"ok": False, "error": f"Unsupported method: {method}"}


def main() -> int:
    raw = sys.stdin.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        print(json.dumps({"ok": False, "error": "RPC payload exceeded 1 MiB"}))
        return 0
    try:
        req = json.loads(raw)
        resp = handle(req)
    except Exception as exc:
        resp = {"ok": False, "error": f"Worker RPC error: {exc}"}
    print(json.dumps(resp))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
