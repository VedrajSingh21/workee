"""
Safe archive extraction, candidate patch policy enforcement, and post-apply
filesystem manifest auditing for G4 Blind Solver validation (P1-1).
"""

from __future__ import annotations

import ast
import difflib
import hashlib
import os
import posixpath
import re
import stat
import subprocess
import tarfile
import tempfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Dict, Iterable, List, Optional, Set, Tuple

from task_factory.git import run_git
from task_factory.registry import get_approved_repository, is_path_in_source_allowlist


class CandidatePatchSecurityError(ValueError):
    """Raised when an archive member, patch header, or post-apply delta violates security policy."""


class CandidatePatchInvalidError(ValueError):
    """Raised when candidate output is empty, malformed, or unapplicable without malicious policy violations."""


@dataclass(frozen=True)
class ManifestEntry:
    """Single filesystem entry snapshot for pre/post patch application integrity checks."""

    rel_path: str
    kind: str  # "reg", "dir", "symlink", "other"
    size: int
    sha256: str
    mode: int
    nlink: int


def _validate_archive_member_path(raw_name: str) -> str:
    if not raw_name or "\x00" in raw_name or "\\" in raw_name or ":" in raw_name:
        raise CandidatePatchSecurityError(f"Unsafe archive member path characters: {raw_name!r}")
    if raw_name.startswith("/"):
        raise CandidatePatchSecurityError(f"Absolute archive member path forbidden: {raw_name!r}")

    cleaned = raw_name.rstrip("/")
    if not cleaned:
        return ""
    norm = posixpath.normpath(cleaned)
    if norm in (".", "..") or norm.startswith("../") or norm.startswith("/"):
        raise CandidatePatchSecurityError(f"Path traversal in archive member: {raw_name!r}")

    parts = PurePosixPath(norm).parts
    if any(p in ("", ".", "..", ".git") for p in parts):
        raise CandidatePatchSecurityError(f"Forbidden '.git' or traversal component in archive: {raw_name!r}")
    return norm


class SafeArchiveExtractor:
    """
    Validates every tar member header BEFORE extracting a single byte to disk
    from `git archive`, ensuring zero symlinks, hardlinks, devices, traversal, or .git state.
    """

    DEFAULT_MAX_MEMBERS = 5000
    DEFAULT_MAX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MiB

    @classmethod
    def validate_tar_members(
        cls,
        tar: tarfile.TarFile,
        *,
        max_members: int = DEFAULT_MAX_MEMBERS,
        max_uncompressed_bytes: int = DEFAULT_MAX_UNCOMPRESSED_BYTES,
    ) -> List[str]:
        """Inspects all TarInfo headers prior to extraction; raises CandidatePatchSecurityError on any violation."""
        validated_paths: List[str] = []
        seen_paths: Set[str] = set()
        total_bytes = 0
        members = tar.getmembers()
        if len(members) > max_members:
            raise CandidatePatchSecurityError(
                f"Archive exceeds maximum member limit ({len(members)} > {max_members})."
            )

        for member in members:
            if member.issym() or member.islnk():
                raise CandidatePatchSecurityError(
                    f"Symlink or hardlink archive member forbidden: {member.name!r} -> {member.linkname!r}"
                )
            if member.isdev() or member.ischr() or member.isblk() or member.isfifo():
                raise CandidatePatchSecurityError(
                    f"Special file / device archive member forbidden: {member.name!r}"
                )
            if not (member.isreg() or member.isdir()):
                raise CandidatePatchSecurityError(
                    f"Unsupported tar member type ({member.type!r}) for {member.name!r}"
                )
            if member.mode & 0o7000:
                raise CandidatePatchSecurityError(
                    f"Special setuid/setgid/sticky mode bits forbidden on archive member: {member.name!r}"
                )

            norm = _validate_archive_member_path(member.name)
            if norm:
                if norm in seen_paths:
                    raise CandidatePatchSecurityError(
                        f"Duplicate archive member path forbidden: {norm!r}"
                    )
                seen_paths.add(norm)
                validated_paths.append(norm)

            if member.isreg():
                if member.size < 0:
                    raise CandidatePatchSecurityError(f"Negative tar member size for {member.name!r}")
                total_bytes += member.size
                if total_bytes > max_uncompressed_bytes:
                    raise CandidatePatchSecurityError(
                        f"Archive uncompressed size exceeds cap ({total_bytes} > {max_uncompressed_bytes} bytes)."
                    )

        return validated_paths

    @classmethod
    def extract_clean_commit(
        cls,
        intake_dir: Path,
        base_commit: str,
        dest_dir: Path,
        *,
        max_members: int = DEFAULT_MAX_MEMBERS,
        max_uncompressed_bytes: int = DEFAULT_MAX_UNCOMPRESSED_BYTES,
    ) -> Path:
        """
        Exports `base_commit` via `git archive` to a temp tar, validates all headers,
        and safely extracts to `dest_dir` with zero `.git` metadata.
        """
        if not re.fullmatch(r"[0-9a-fA-F]{40}", base_commit.strip()):
            raise CandidatePatchSecurityError(f"Invalid pinned base_commit SHA: {base_commit!r}")
        if not intake_dir.is_dir():
            raise FileNotFoundError(f"Intake repository directory not found: {intake_dir}")

        dest_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="g4_archive_") as tmp_tar_dir:
            tar_path = Path(tmp_tar_dir) / "source.tar"
            proc = run_git(
                ["archive", "--format=tar", "-o", str(tar_path), base_commit.strip()],
                cwd=intake_dir,
            )
            if proc.returncode != 0 or not tar_path.is_file():
                raise RuntimeError(
                    f"git archive failed for commit {base_commit}: {(proc.stderr or proc.stdout).strip()}"
                )

            try:
                with tarfile.open(tar_path, mode="r:*") as tar:
                    cls.validate_tar_members(
                        tar,
                        max_members=max_members,
                        max_uncompressed_bytes=max_uncompressed_bytes,
                    )
                    try:
                        tar.extractall(path=dest_dir, filter="data")
                    except TypeError:  # pragma: no cover - Python < 3.12 compatibility
                        tar.extractall(path=dest_dir)
            except CandidatePatchSecurityError:
                raise
            except (tarfile.TarError, EOFError, zlib.error, OSError) as exc:
                raise CandidatePatchSecurityError(
                    f"Malformed or unreadable archive stream: {exc}"
                ) from exc

        if (dest_dir / ".git").exists():
            raise CandidatePatchSecurityError("Extracted archive unexpectedly contains .git metadata.")
        return dest_dir


class CandidatePatchPolicyValidator:
    """
    Pre-apply static validator for unified diffs emitted by G4 Zone 1 freeze.
    Enforces strict source-allowlist, text-only, non-executable, and anti-escape rules.
    """

    DEFAULT_MAX_BYTES = 512 * 1024
    DEFAULT_MAX_FILES = 20

    _FORBIDDEN_LINE_PREFIXES = (
        "GIT binary patch",
        "Binary files ",
        "rename from ",
        "rename to ",
        "copy from ",
        "copy to ",
    )

    @classmethod
    def validate_patch_text(
        cls,
        patch_text: str,
        repo_id: str,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        max_files: int = DEFAULT_MAX_FILES,
    ) -> List[str]:
        """
        Validates unified diff before `git apply`.
        Returns sorted list of allowlisted target source paths.
        Raises CandidatePatchSecurityError on policy breach or CandidatePatchInvalidError on empty/malformed patch.
        """
        get_approved_repository(repo_id)

        if not isinstance(patch_text, str):
            raise CandidatePatchInvalidError("Candidate patch must be a string.")
        if "\x00" in patch_text:
            raise CandidatePatchSecurityError("Candidate patch contains NUL bytes.")

        raw_bytes = patch_text.encode("utf-8", errors="strict")
        if len(raw_bytes) > max_bytes:
            raise CandidatePatchSecurityError(
                f"Candidate patch exceeds maximum size ({len(raw_bytes)} > {max_bytes} bytes)."
            )
        if not patch_text.strip():
            raise CandidatePatchInvalidError("Candidate patch is empty.")

        lines = patch_text.splitlines()
        touched_paths: Set[str] = set()
        hunk_count = 0
        block_has_hunks = False
        current_a: Optional[str] = None
        current_b: Optional[str] = None

        for idx, line in enumerate(lines, start=1):
            for forbidden in cls._FORBIDDEN_LINE_PREFIXES:
                if line.startswith(forbidden):
                    raise CandidatePatchSecurityError(
                        f"Forbidden diff directive at line {idx}: {line!r}"
                    )

            if line.startswith(
                ("new file mode ", "deleted file mode ", "old mode ", "new mode ")
            ):
                mode_str = line.rsplit(" ", 1)[-1].strip()
                if mode_str not in ("100644", "000000"):
                    raise CandidatePatchSecurityError(
                        f"Forbidden git file mode '{mode_str}' at line {idx}; only regular non-executable files (100644) are permitted."
                    )
                continue

            if line.startswith("diff --git "):
                rest = line[len("diff --git "):]
                if '"' in rest:
                    raise CandidatePatchSecurityError(
                        f"C-quoted git diff path forbidden at line {idx}: {line!r}"
                    )
                parts = rest.split(" ")
                if len(parts) != 2 or not parts[0].startswith("a/") or not parts[1].startswith("b/"):
                    raise CandidatePatchSecurityError(
                        f"Malformed diff --git header at line {idx}: {line!r}"
                    )
                current_a = parts[0][2:]
                current_b = parts[1][2:]
                block_has_hunks = False
                if not is_path_in_source_allowlist(current_a, repo_id) or not is_path_in_source_allowlist(current_b, repo_id):
                    raise CandidatePatchSecurityError(
                        f"Patch targets path outside approved source allowlist at line {idx}: {current_a!r} -> {current_b!r}"
                    )
                if current_a != current_b:
                    raise CandidatePatchSecurityError(
                        f"Cross-path diff header forbidden at line {idx}: {current_a!r} != {current_b!r}"
                    )
                touched_paths.add(current_b)
                continue

            if line.startswith("--- "):
                if block_has_hunks:
                    # New file section started without preceding `diff --git`
                    current_a = None
                    current_b = None
                    block_has_hunks = False
                raw_p = line[4:].split("\t", 1)[0].strip()
                if raw_p.startswith('"'):
                    raise CandidatePatchSecurityError(f"C-quoted '---' path forbidden at line {idx}")
                if raw_p != "/dev/null":
                    if not raw_p.startswith("a/"):
                        raise CandidatePatchSecurityError(f"Expected 'a/' prefix in '---' at line {idx}: {raw_p!r}")
                    rel = raw_p[2:]
                    if not is_path_in_source_allowlist(rel, repo_id):
                        raise CandidatePatchSecurityError(
                            f"'---' path outside approved source allowlist at line {idx}: {rel!r}"
                        )
                    if current_a is not None and rel != current_a:
                        raise CandidatePatchSecurityError(
                            f"Mismatched '---' path '{rel}' vs diff header '{current_a}'"
                        )
                    touched_paths.add(rel)
                continue

            if line.startswith("+++ "):
                raw_p = line[4:].split("\t", 1)[0].strip()
                if raw_p.startswith('"'):
                    raise CandidatePatchSecurityError(f"C-quoted '+++' path forbidden at line {idx}")
                if raw_p == "/dev/null":
                    raise CandidatePatchSecurityError(
                        f"Deleting source files via '+++ /dev/null' is prohibited at line {idx}."
                    )
                if not raw_p.startswith("b/"):
                    raise CandidatePatchSecurityError(f"Expected 'b/' prefix in '+++' at line {idx}: {raw_p!r}")
                rel = raw_p[2:]
                if not is_path_in_source_allowlist(rel, repo_id):
                    raise CandidatePatchSecurityError(
                        f"'+++' path outside approved source allowlist at line {idx}: {rel!r}"
                    )
                if current_b is not None and rel != current_b:
                    raise CandidatePatchSecurityError(
                        f"Mismatched '+++' path '{rel}' vs diff header '{current_b}'"
                    )
                touched_paths.add(rel)
                continue

            if line.startswith("@@ "):
                if not re.match(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@", line):
                    raise CandidatePatchInvalidError(f"Malformed hunk header at line {idx}: {line!r}")
                hunk_count += 1
                block_has_hunks = True

        if not touched_paths or hunk_count == 0:
            raise CandidatePatchInvalidError("Candidate patch contains no valid file diffs or hunks.")
        if len(touched_paths) > max_files:
            raise CandidatePatchSecurityError(
                f"Candidate patch modifies too many files ({len(touched_paths)} > {max_files})."
            )
        return sorted(touched_paths)


class WorkspaceManifestAuditor:
    """Full filesystem tree auditor comparing pre-apply and post-apply snapshots."""

    @staticmethod
    def _hash_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            while chunk := handle.read(65536):
                digest.update(chunk)
        return digest.hexdigest()

    @classmethod
    def capture_manifest(cls, root: Path) -> Dict[str, ManifestEntry]:
        """Captures full tree metadata without following symlinks."""
        root_resolved = root.resolve()
        manifest: Dict[str, ManifestEntry] = {}

        for dirpath, dirnames, filenames in os.walk(root_resolved, followlinks=False):
            dp = Path(dirpath)
            for name in list(dirnames) + list(filenames):
                full = dp / name
                rel = full.relative_to(root_resolved).as_posix()
                st = os.lstat(full)
                if stat.S_ISLNK(st.st_mode):
                    kind = "symlink"
                    digest = ""
                elif stat.S_ISDIR(st.st_mode):
                    kind = "dir"
                    digest = ""
                elif stat.S_ISREG(st.st_mode):
                    kind = "reg"
                    digest = cls._hash_file(full)
                else:
                    kind = "other"
                    digest = ""

                manifest[rel] = ManifestEntry(
                    rel_path=rel,
                    kind=kind,
                    size=st.st_size if kind == "reg" else 0,
                    sha256=digest,
                    mode=stat.S_IMODE(st.st_mode),
                    nlink=st.st_nlink,
                )
        return manifest

    @staticmethod
    def _is_allowed_parent_dir(rel_path: str, repo_id: str) -> bool:
        repo = get_approved_repository(repo_id)
        if repo.id == "click":
            return rel_path == "src" or rel_path == "src/click" or rel_path.startswith("src/click/")
        return False

    @staticmethod
    def _is_benign_container_rw_mode_only(pre: ManifestEntry, post: ManifestEntry) -> bool:
        """
        Permits ONLY non-executable/non-setuid POSIX permission widening applied by
        _ensure_container_tree_permissions(..., writable=True) for UID 65534:65534 container access.
        Content hashes, sizes, link counts, exec bits, and setuid/setgid/sticky bits must remain unchanged.
        """
        if pre.kind != post.kind:
            return False
        if (post.mode & 0o7000) != 0:
            return False
        if pre.kind == "dir":
            return pre.nlink == post.nlink and post.mode == ((pre.mode | 0o777) & 0o777)
        if pre.kind == "reg":
            return (
                pre.nlink == 1
                and post.nlink == 1
                and pre.size == post.size
                and pre.sha256 == post.sha256
                and (post.mode & 0o111) == (pre.mode & 0o111)
                and post.mode == ((pre.mode | 0o666) & 0o777)
            )
        return False

    @classmethod
    def audit_post_apply(
        cls,
        pre_manifest: Dict[str, ManifestEntry],
        post_manifest: Dict[str, ManifestEntry],
        repo_id: str,
        *,
        allow_container_rw_modes: bool = False,
    ) -> List[str]:
        """
        Compares full workspace manifests pre- vs post-patch application.
        Returns sorted list of verified modified/added source files.
        Raises CandidatePatchSecurityError on any unauthorized change, symlink, hardlink, or hidden file.
        """
        # 1. Structural safety check across the entire post-apply tree
        for rel, entry in post_manifest.items():
            if entry.kind not in ("reg", "dir"):
                raise CandidatePatchSecurityError(
                    f"Forbidden non-regular filesystem entry '{rel}' (kind={entry.kind})."
                )
            if entry.kind == "reg" and entry.nlink > 1:
                raise CandidatePatchSecurityError(
                    f"Hardlink detected (st_nlink={entry.nlink} > 1) at '{rel}'."
                )

        # 2. Verify all deltas between pre_manifest and post_manifest
        all_paths = sorted(set(pre_manifest.keys()) | set(post_manifest.keys()))
        mutated_sources: List[str] = []

        for rel in all_paths:
            pre = pre_manifest.get(rel)
            post = post_manifest.get(rel)

            if pre == post:
                continue

            if (
                allow_container_rw_modes
                and pre is not None
                and post is not None
                and cls._is_benign_container_rw_mode_only(pre, post)
            ):
                continue

            # Reject deletions cleanly
            if post is None:
                raise CandidatePatchSecurityError(
                    f"Unexpected file or directory deletion after patch apply: '{rel}'."
                )

            if post.kind == "dir":
                if not cls._is_allowed_parent_dir(rel, repo_id) or any(
                    part.startswith(".") or part == "__pycache__" for part in PurePosixPath(rel).parts
                ):
                    raise CandidatePatchSecurityError(
                        f"Unauthorized directory mutation after patch apply: '{rel}'."
                    )
                continue

            if not is_path_in_source_allowlist(rel, repo_id):
                raise CandidatePatchSecurityError(
                    f"Unauthorized file mutation outside approved source allowlist: '{rel}'."
                )

            if pre is not None and pre.mode != post.mode:
                # Permit clean non-executable mode consistency without setuid/exec changes
                if post.mode & 0o111 and not (pre.mode & 0o111):
                    raise CandidatePatchSecurityError(
                        f"Executable permission bit added on '{rel}' (mode={oct(post.mode)})."
                    )

            mutated_sources.append(rel)

        return mutated_sources


def validate_python_syntax_ast(root: Path, modified_rel_paths: Iterable[str]) -> Optional[str]:
    """Parses modified Python source files with ast.parse(); returns error string on SyntaxError else None."""
    for rel in modified_rel_paths:
        if not rel.endswith(".py"):
            continue
        target = root / rel
        if not target.is_file():
            return f"Modified Python file missing on disk: {rel}"
        try:
            source = target.read_text(encoding="utf-8")
            ast.parse(source, filename=rel)
        except SyntaxError as exc:
            return f"SyntaxError in {rel} at line {exc.lineno}: {exc.msg}"
        except UnicodeDecodeError as exc:
            return f"UTF-8 decode error in {rel}: {exc}"
    return None


def apply_and_audit_candidate_patch(
    clean_base_dir: Path,
    verify_dir: Path,
    patch_text: str,
    repo_id: str,
) -> List[str]:
    """
    Validates `patch_text` statically, copies/snapshots clean workspace into `verify_dir`,
    applies patch in an isolated temporary git index or patch applier, and audits post-apply manifest.
    Returns list of modified source relative paths.
    """
    import shutil

    expected_paths = CandidatePatchPolicyValidator.validate_patch_text(patch_text, repo_id=repo_id)

    if verify_dir.exists():
        shutil.rmtree(verify_dir)
    shutil.copytree(clean_base_dir, verify_dir, symlinks=False)

    pre_manifest = WorkspaceManifestAuditor.capture_manifest(verify_dir)

    with tempfile.TemporaryDirectory(prefix="g4_apply_") as tmp_patch_dir:
        patch_file = Path(tmp_patch_dir) / "candidate.patch"
        patch_file.write_text(patch_text, encoding="utf-8", newline="\n")

        # Isolate git apply from any parent .git repository above verify_dir
        git_env = dict(os.environ)
        git_env["GIT_CEILING_DIRECTORIES"] = str(verify_dir.resolve().parent)
        check_proc = subprocess.run(
            ["git", "apply", "--check", "--verbose", str(patch_file)],
            cwd=str(verify_dir),
            env=git_env,
            capture_output=True,
            text=True,
            timeout=60,
            shell=False,
        )
        if check_proc.returncode != 0:
            raise CandidatePatchInvalidError(
                f"Candidate patch failed git apply --check: {(check_proc.stderr or check_proc.stdout).strip()}"
            )
        apply_proc = subprocess.run(
            ["git", "apply", str(patch_file)],
            cwd=str(verify_dir),
            env=git_env,
            capture_output=True,
            text=True,
            timeout=60,
            shell=False,
        )
        if apply_proc.returncode != 0:
            raise CandidatePatchInvalidError(
                f"Candidate patch failed git apply: {(apply_proc.stderr or apply_proc.stdout).strip()}"
            )

    post_manifest = WorkspaceManifestAuditor.capture_manifest(verify_dir)
    mutated = WorkspaceManifestAuditor.audit_post_apply(pre_manifest, post_manifest, repo_id=repo_id)

    if set(mutated) != set(expected_paths):
        unexpected = set(mutated) - set(expected_paths)
        if unexpected:
            raise CandidatePatchSecurityError(
                f"Post-apply audit found files mutated outside declared patch targets: {sorted(unexpected)}"
            )
    return mutated


def compute_clean_unified_diff(
    clean_base_dir: Path,
    candidate_dir: Path,
    repo_id: str,
) -> Tuple[str, List[str]]:
    """
    Computes a frozen Zone 0 unified diff comparing `clean_base_dir` against `candidate_dir`.
    Audits the full directory tree first so any tampering/symlink/non-allowlisted edit in Zone 1
    raises CandidatePatchSecurityError BEFORE Phase 2 begins.
    """
    pre_manifest = WorkspaceManifestAuditor.capture_manifest(clean_base_dir)
    post_manifest = WorkspaceManifestAuditor.capture_manifest(candidate_dir)

    # Ignore ONLY benign non-symlink, single-link runtime bytecode/pytest caches in Zone 1 workspace
    filtered_post: Dict[str, ManifestEntry] = {}
    for rel, entry in post_manifest.items():
        parts = PurePosixPath(rel).parts
        if entry.kind == "dir" and (
            "__pycache__" in parts
            or ".pytest_cache" in parts
            or (parts and parts[0].endswith(".egg-info"))
        ):
            continue
        if entry.kind == "reg" and entry.nlink == 1:
            if "__pycache__" in parts and rel.endswith((".pyc", ".pyo")):
                continue
            if ".pytest_cache" in parts and not rel.endswith((".py", ".pth")):
                continue
            if rel not in pre_manifest and parts and parts[0].endswith(".egg-info") and not rel.endswith((".py", ".pth")):
                continue
        filtered_post[rel] = entry

    mutated_paths = WorkspaceManifestAuditor.audit_post_apply(
        pre_manifest,
        filtered_post,
        repo_id=repo_id,
        allow_container_rw_modes=True,
    )
    if not mutated_paths:
        return "", []

    diff_chunks: List[str] = []
    for rel in sorted(mutated_paths):
        pre_entry = pre_manifest.get(rel)
        old_lines: List[str] = []
        if pre_entry is not None:
            old_lines = (clean_base_dir / rel).read_text(encoding="utf-8").splitlines()
        new_lines = (candidate_dir / rel).read_text(encoding="utf-8").splitlines()

        from_label = "/dev/null" if pre_entry is None else f"a/{rel}"
        to_label = f"b/{rel}"
        diff_iter = list(
            difflib.unified_diff(
                old_lines,
                new_lines,
                fromfile=from_label,
                tofile=to_label,
                lineterm="",
            )
        )
        if not diff_iter:
            continue
        diff_chunks.append(f"diff --git a/{rel} b/{rel}")
        if pre_entry is None:
            diff_chunks.append("new file mode 100644")
        diff_chunks.extend(diff_iter)

    patch_text = "\n".join(diff_chunks) + ("\n" if diff_chunks else "")
    return patch_text, sorted(mutated_paths)
