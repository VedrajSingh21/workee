"""
Layer C — Repository Intelligence Engine & Read-Only Improvement Analyzer.
Builds an incremental, secret-safe, prompt-injection-resistant RepositoryIndex
from actual workspace files and produces evidence-backed ImprovementFindings.
"""

from __future__ import annotations

import ast
import hashlib
import os
import time
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from task_factory.git import (
    get_head_commit_sha,
    get_origin_url,
    is_valid_git_repository,
    run_git,
)

from .knowledge_models import (
    EpistemicStatus,
    KnowledgeLayer,
    KnowledgeRecord,
    contains_secret,
    redact_secrets_in_text,
    sanitize_untrusted_text,
)

EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "env",
    ".env",
    ".idea",
    ".vscode",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    "build",
    "dist",
    "intake",
}

SENSITIVE_PATTERNS = (
    ".env",
    "id_rsa",
    "id_ed25519",
    "credentials",
    "secret",
    "token",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
)

MAX_INDEX_FILE_BYTES = 262_144  # 256 KB
MAX_INDEXED_MODULES = 120


def is_sensitive_path(path: Path | str) -> bool:
    """Returns True if a file or directory name matches sensitive credential patterns."""
    name_lower = str(path).lower().replace("\\", "/")
    parts = [p for p in name_lower.split("/") if p]
    for part in parts:
        if any(pat in part for pat in SENSITIVE_PATTERNS):
            return True
    return False


def _find_git_root(start_dir: Path) -> Optional[Path]:
    curr = start_dir.resolve()
    while True:
        marker = curr / ".git"
        # A marker alone is not a repository (e.g. empty sandbox mount).
        # Do not widen the indexed workspace to an invalid ancestor.
        if (marker.is_file() or (marker / "HEAD").is_file()) and is_valid_git_repository(curr):
            return curr
        parent = curr.parent
        if parent == curr:
            break
        curr = parent
    return None


@dataclass
class ModuleSummary:
    """Static AST summary for an indexed Python module."""

    rel_path: str
    module_name: str
    lines: int
    classes: List[str] = field(default_factory=list)
    functions: List[str] = field(default_factory=list)
    has_docstring: bool = False
    docstring_preview: str = ""
    broad_except_count: int = 0
    bare_except_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ImprovementFinding:
    """Structured read-only repository review and improvement recommendation."""

    finding: str
    evidence: str
    location: str
    why_it_matters: str
    priority: str  # "Critical", "High", "Medium", "Low"
    recommended_action: str
    confidence: float
    verification_status: str  # "VERIFIED_DEFECT", "POTENTIAL_RISK", "MISSING_EVIDENCE", "OPTIONAL_IMPROVEMENT"
    category: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RepositoryIndex:
    """Complete, verified knowledge index of a repository."""

    repo_name: str
    workspace_root: Path
    is_git: bool
    git_root: Optional[Path] = None
    origin_url: Optional[str] = None
    active_branch: Optional[str] = None
    head_commit: Optional[str] = None
    is_clean: bool = True
    modified_files_count: int = 0
    changed_files: List[str] = field(default_factory=list)
    project_name: Optional[str] = None
    project_version: Optional[str] = None
    project_description: Optional[str] = None
    dependencies: List[str] = field(default_factory=list)
    optional_dependencies: Dict[str, List[str]] = field(default_factory=dict)
    entry_points: Dict[str, str] = field(default_factory=dict)
    layout_type: str = "generic"
    key_directories: List[str] = field(default_factory=list)
    key_files: List[str] = field(default_factory=list)
    documentation_files: List[str] = field(default_factory=list)
    ci_workflows: List[str] = field(default_factory=list)
    modules: List[ModuleSummary] = field(default_factory=list)
    test_files: List[str] = field(default_factory=list)
    test_categories: List[str] = field(default_factory=list)
    packaged_tasks: List[str] = field(default_factory=list)
    fingerprint: str = ""
    indexed_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["workspace_root"] = str(self.workspace_root)
        d["git_root"] = str(self.git_root) if self.git_root else None
        return d

    def find_module(self, name_or_path: str) -> Optional[ModuleSummary]:
        """Resolves a module by partial filename, module name, or path."""
        needle = name_or_path.strip().lower().replace("\\", "/")
        if not needle:
            return None
        for m in self.modules:
            if needle == m.module_name.lower() or needle == m.rel_path.lower():
                return m
        for m in self.modules:
            if needle in m.module_name.lower() or needle in m.rel_path.lower():
                return m
        return None

    def find_related_tests(self, module: ModuleSummary) -> List[str]:
        """Finds test files likely covering the given module."""
        stem = Path(module.rel_path).stem.lower()
        if stem == "__init__":
            stem = Path(module.rel_path).parent.name.lower()
        matches: List[str] = []
        for tf in self.test_files:
            tf_low = tf.lower()
            if stem and stem in Path(tf_low).name:
                matches.append(tf)
        return matches

    def to_knowledge_records(self) -> List[KnowledgeRecord]:
        """Generates bounded, secret-safe Layer C KnowledgeRecords from this index."""
        L = KnowledgeLayer.REPOSITORY
        now = self.indexed_at
        records: List[KnowledgeRecord] = []

        entry_str = ", ".join(f"{k}={v}" for k, v in self.entry_points.items()) or "None declared"
        deps_str = ", ".join(self.dependencies) or "None declared"
        opt_str = "; ".join(f"{k}: {', '.join(v)}" for k, v in self.optional_dependencies.items()) or "None"
        top_pkgs = sorted({Path(m.rel_path).parts[1] if len(Path(m.rel_path).parts) > 1 else Path(m.rel_path).parts[0] for m in self.modules})

        records.append(
            KnowledgeRecord(
                key=f"repo_index_overview_{self.repo_name}",
                layer=L,
                category="repository_overview",
                domain=self.repo_name,
                title=f"Repository Overview: {self.repo_name}",
                summary=sanitize_untrusted_text(
                    f"{self.project_name or self.repo_name} v{self.project_version or 'unknown'}: "
                    f"{self.project_description or 'Software project'} (branch: {self.active_branch or 'N/A'})",
                    240,
                ),
                details=(
                    f"Root: {self.workspace_root}\n"
                    f"Git: branch={self.active_branch or 'N/A'}, head={self.head_commit or 'N/A'}, "
                    f"clean={self.is_clean}, modified={self.modified_files_count}\n"
                    f"Layout: {self.layout_type}; Key directories: {', '.join(self.key_directories) or 'None'}\n"
                    f"Description: {sanitize_untrusted_text(self.project_description or 'N/A', 240)}\n"
                    f"Packages/Roots: {', '.join(top_pkgs) or 'None'}; Modules indexed: {len(self.modules)}; "
                    f"Tests: {len(self.test_files)}; Packaged tasks: {len(self.packaged_tasks)}"
                ),
                keywords=[self.repo_name, "repository", "project", "overview", "architecture", "directories", "branch", "head", "status"],
                source=str(self.workspace_root / "pyproject.toml"),
                provenance="repository_index",
                epistemic_status=EpistemicStatus.CONFIRMED.value,
                created_at=now,
                updated_at=now,
                pack_id="repository_index",
                ttl_seconds=300.0,
            )
        )

        records.append(
            KnowledgeRecord(
                key=f"repo_index_deps_entrypoints_{self.repo_name}",
                layer=L,
                category="repository_config",
                domain=self.repo_name,
                title=f"Entry Points, Dependencies & CI for {self.repo_name}",
                summary=f"Entry points: {entry_str}; Dependencies: {deps_str}",
                details=(
                    f"CLI/Script Entry Points: {entry_str}\n"
                    f"Core Dependencies: {deps_str}\n"
                    f"Optional Dependencies: {opt_str}\n"
                    f"CI Workflows: {', '.join(self.ci_workflows) or 'None'}\n"
                    f"Documentation Files: {', '.join(self.documentation_files[:12]) or 'None'}"
                ),
                keywords=[self.repo_name, "entry point", "entrypoint", "dependencies", "scripts", "ci", "workflows", "docs"],
                source=str(self.workspace_root / "pyproject.toml"),
                provenance="repository_index",
                epistemic_status=EpistemicStatus.CONFIRMED.value,
                created_at=now,
                updated_at=now,
                pack_id="repository_index",
                ttl_seconds=300.0,
            )
        )

        test_preview = ", ".join(self.test_files[:15]) or "None"
        records.append(
            KnowledgeRecord(
                key=f"repo_index_tests_tasks_{self.repo_name}",
                layer=L,
                category="repository_tests",
                domain=self.repo_name,
                title=f"Test Suite & Tasks Inventory for {self.repo_name}",
                summary=f"{len(self.test_files)} test files ({', '.join(self.test_categories) or 'none'}); {len(self.packaged_tasks)} tasks.",
                details=(
                    f"Test Categories: {', '.join(self.test_categories) or 'None'}\n"
                    f"Sample Test Files: {test_preview}\n"
                    f"Packaged Benchmark Tasks: {', '.join(self.packaged_tasks) or 'None'}"
                ),
                keywords=[self.repo_name, "tests", "test files", "unit", "integration", "ci", "tasks", "benchmark"],
                source="tests/",
                provenance="repository_index",
                epistemic_status=EpistemicStatus.CONFIRMED.value,
                created_at=now,
                updated_at=now,
                pack_id="repository_index",
                ttl_seconds=300.0,
            )
        )

        # Add compact records for important modules (up to 15 largest/most central modules)
        sorted_mods = sorted(self.modules, key=lambda m: (len(m.classes) + len(m.functions), m.lines), reverse=True)[:15]
        for mod in sorted_mods:
            related_tests = self.find_related_tests(mod)
            records.append(
                KnowledgeRecord(
                    key=f"repo_mod_{mod.module_name}",
                    layer=L,
                    category="repository_module",
                    domain=self.repo_name,
                    title=f"Module {mod.module_name} ({mod.rel_path})",
                    summary=f"{mod.lines} lines, {len(mod.classes)} classes, {len(mod.functions)} functions; tests: {len(related_tests)}",
                    details=(
                        f"File: {mod.rel_path} ({mod.lines} lines)\n"
                        f"Classes: {', '.join(mod.classes[:12]) or 'None'}\n"
                        f"Functions: {', '.join(mod.functions[:12]) or 'None'}\n"
                        f"Docstring: {mod.docstring_preview or 'None'}\n"
                        f"Related Tests: {', '.join(related_tests) or 'No exact filename match detected'}"
                    ),
                    keywords=[self.repo_name, mod.module_name, Path(mod.rel_path).stem, *mod.classes[:6]],
                    source=mod.rel_path,
                    is_verified=True,
                    epistemic_status=EpistemicStatus.CONFIRMED.value,
                    provenance="repository_index",
                    created_at=now,
                    updated_at=now,
                    pack_id="repository_index",
                    ttl_seconds=300.0,
                )
            )

        return records


def _compute_workspace_fingerprint(root: Path, head_commit: Optional[str], modified_count: int) -> str:
    """
    Computes a fast structural fingerprint from Git HEAD/status, pyproject.toml,
    and bounded stat() metadata of nested Python source files (no file reads).
    """
    pyproject = root / "pyproject.toml"
    pyproject_mtime = pyproject.stat().st_mtime_ns if pyproject.is_file() else 0
    src_dir = root / "src"
    scan_root = src_dir if src_dir.is_dir() else root
    src_mtime = scan_root.stat().st_mtime_ns if scan_root.is_dir() else 0

    py_count = 0
    max_py_mtime = 0
    total_py_bytes = 0
    cap = MAX_INDEXED_MODULES * 2
    if scan_root.is_dir():
        for dirpath, dirnames, filenames in os.walk(scan_root):
            dirnames[:] = sorted(
                d for d in dirnames
                if d not in EXCLUDED_DIRS and not d.startswith(".") and not d.endswith(".egg-info") and not is_sensitive_path(d)
            )
            if scan_root == root and Path(dirpath) == root:
                dirnames[:] = [d for d in dirnames if d not in ("tests", "tasks", "docs", "workspace", "evidence")]
            for fname in sorted(filenames):
                if not fname.endswith(".py"):
                    continue
                fpath = Path(dirpath) / fname
                try:
                    st = fpath.stat()
                except OSError:
                    continue
                py_count += 1
                total_py_bytes += st.st_size
                if st.st_mtime_ns > max_py_mtime:
                    max_py_mtime = st.st_mtime_ns
                if py_count >= cap:
                    break
            if py_count >= cap:
                break

    raw = f"{root}|{head_commit or ''}|{modified_count}|{pyproject_mtime}|{src_mtime}|{py_count}|{total_py_bytes}|{max_py_mtime}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def _inspect_python_file(file_path: Path, rel_path: str, module_name: str) -> Optional[ModuleSummary]:
    """Safely parses a Python file via AST without executing it or leaking secrets."""
    if is_sensitive_path(file_path):
        return None
    try:
        if file_path.stat().st_size > MAX_INDEX_FILE_BYTES:
            return None
        raw_bytes = file_path.read_bytes()
        if b"\x00" in raw_bytes:
            return None
        source = raw_bytes.decode("utf-8", errors="replace")
        if contains_secret(source):
            # Still index structural AST symbols, never store docstring text if secret-like string present
            allow_doc = False
        else:
            allow_doc = True
        tree = ast.parse(source)
    except Exception:
        return None

    classes: List[str] = []
    functions: List[str] = []
    broad_except = 0
    bare_except = 0

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes.append(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(node.name)

    for walk_node in ast.walk(tree):
        if isinstance(walk_node, ast.ExceptHandler):
            if walk_node.type is None:
                bare_except += 1
            elif isinstance(walk_node.type, ast.Name) and walk_node.type.id in ("Exception", "BaseException"):
                broad_except += 1

    raw_doc = ast.get_docstring(tree) if allow_doc else None
    doc_preview = sanitize_untrusted_text(raw_doc.strip().splitlines()[0], 160) if raw_doc and raw_doc.strip() else ""

    return ModuleSummary(
        rel_path=rel_path,
        module_name=module_name,
        lines=len(source.splitlines()),
        classes=classes,
        functions=functions,
        has_docstring=bool(raw_doc),
        docstring_preview=doc_preview,
        broad_except_count=broad_except,
        bare_except_count=bare_except,
    )


def build_repository_index(workspace_root: Optional[Path] = None) -> RepositoryIndex:
    """Scans the active repository safely and builds a structured RepositoryIndex."""
    start_dir = (workspace_root or Path.cwd()).resolve()
    git_root = _find_git_root(start_dir)
    root = git_root if git_root else start_dir
    is_git = git_root is not None and is_valid_git_repository(git_root)

    repo_name = root.name
    origin_url: Optional[str] = None
    active_branch: Optional[str] = None
    head_commit: Optional[str] = None
    is_clean = True
    modified_count = 0
    changed_files: List[str] = []

    if is_git and git_root:
        try:
            raw_origin = get_origin_url(git_root)
            if raw_origin:
                origin_url = redact_secrets_in_text(raw_origin)
                clean_orig = origin_url.rstrip("/").removesuffix(".git")
                repo_name = clean_orig.split("/")[-1].split(":")[-1]
        except Exception:
            pass

        try:
            proc = run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=git_root, timeout=5.0, check=False)
            if proc.returncode == 0:
                out = proc.stdout.strip()
                active_branch = out if out != "HEAD" else "detached HEAD"
        except Exception:
            pass

        try:
            head_commit = get_head_commit_sha(git_root)
        except Exception:
            pass

        try:
            proc = run_git(["status", "--porcelain", "-uall"], cwd=git_root, timeout=5.0, check=False)
            if proc.returncode == 0:
                lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
                is_clean = len(lines) == 0
                modified_count = len(lines)
                for ln in lines[:30]:
                    p_str = ln[3:].strip().strip('"')
                    if not is_sensitive_path(p_str):
                        changed_files.append(p_str)
        except Exception:
            pass

    # Parse pyproject.toml metadata cleanly
    project_name: Optional[str] = None
    project_version: Optional[str] = None
    project_description: Optional[str] = None
    dependencies: List[str] = []
    optional_deps: Dict[str, List[str]] = {}
    entry_points: Dict[str, str] = {}

    pyproject_path = root / "pyproject.toml"
    if pyproject_path.is_file():
        try:
            data = tomllib.loads(pyproject_path.read_text(encoding="utf-8", errors="ignore"))
            project = data.get("project", {}) if isinstance(data.get("project"), dict) else {}
            project_name = project.get("name")
            project_version = project.get("version")
            project_description = project.get("description")
            if isinstance(project.get("dependencies"), list):
                dependencies = [str(d) for d in project["dependencies"]]
            if isinstance(project.get("optional-dependencies"), dict):
                optional_deps = {
                    str(k): [str(v) for v in vals]
                    for k, vals in project["optional-dependencies"].items()
                    if isinstance(vals, list)
                }
            if isinstance(project.get("scripts"), dict):
                entry_points = {str(k): str(v) for k, v in project["scripts"].items()}
        except Exception:
            pass

    # Layout and key top-level artifacts
    key_dirs: List[str] = []
    key_files: List[str] = []
    layout_type = "generic"

    if (root / "src").is_dir():
        layout_type = "src_layout"
        key_dirs.append("src")
    else:
        try:
            if any(
                (root / p).is_dir() and (root / p / "__init__.py").exists()
                for p in os.listdir(root)
                if not p.startswith(".") and p not in EXCLUDED_DIRS
            ):
                layout_type = "flat_package"
        except OSError:
            pass

    for d in ("tests", "tasks", "docs", "workspace", "analysis", "scripts", "config", "evidence"):
        if (root / d).is_dir() and d not in key_dirs:
            key_dirs.append(d)

    for f in ("pyproject.toml", "README.md", "task.toml", "harbor.json", "setup.py", "LICENSE", ".taskfactory.toml"):
        if (root / f).is_file() and not is_sensitive_path(f):
            key_files.append(f)

    # Docs and CI workflows
    doc_files: List[str] = []
    if (root / "README.md").is_file():
        doc_files.append("README.md")
    docs_dir = root / "docs"
    if docs_dir.is_dir():
        for p in sorted(docs_dir.rglob("*.md"))[:30]:
            rel = p.relative_to(root).as_posix()
            if not is_sensitive_path(rel):
                doc_files.append(rel)

    ci_workflows: List[str] = []
    wf_dir = root / ".github" / "workflows"
    if wf_dir.is_dir():
        for wf in sorted(wf_dir.iterdir()):
            if wf.is_file() and wf.suffix.lower() in (".yml", ".yaml") and not is_sensitive_path(wf.name):
                ci_workflows.append(wf.relative_to(root).as_posix())

    # Index Python source modules
    modules: List[ModuleSummary] = []
    scan_root = (root / "src") if (root / "src").is_dir() else root
    for dirpath, dirnames, filenames in os.walk(scan_root):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in EXCLUDED_DIRS and not d.startswith(".") and not d.endswith(".egg-info") and not is_sensitive_path(d)
        )
        # Skip tests/tasks when scanning flat root
        if scan_root == root and Path(dirpath) == root:
            dirnames[:] = [d for d in dirnames if d not in ("tests", "tasks", "docs", "workspace", "evidence")]

        for fname in sorted(filenames):
            if not fname.endswith(".py"):
                continue
            fpath = Path(dirpath) / fname
            rel_p = fpath.relative_to(root).as_posix()
            mod_rel = fpath.relative_to(scan_root).with_suffix("")
            parts = list(mod_rel.parts)
            if parts and parts[-1] == "__init__":
                parts = parts[:-1]
            mod_name = ".".join(parts) if parts else fname[:-3]
            summary = _inspect_python_file(fpath, rel_p, mod_name)
            if summary is not None:
                modules.append(summary)
            if len(modules) >= MAX_INDEXED_MODULES:
                break
        if len(modules) >= MAX_INDEXED_MODULES:
            break

    # Tests & packaged tasks
    tests_dir = root / "tests"
    test_files: List[str] = []
    test_categories: List[str] = []
    if tests_dir.is_dir():
        for entry in sorted(tests_dir.iterdir()):
            if entry.is_dir() and not entry.name.startswith((".", "_")):
                test_categories.append(entry.name)
        for p in sorted(tests_dir.rglob("test_*.py"))[:150]:
            rel = p.relative_to(root).as_posix()
            if not is_sensitive_path(rel):
                test_files.append(rel)

    tasks_dir = root / "tasks"
    packaged_tasks: List[str] = []
    if tasks_dir.is_dir():
        for t in sorted(tasks_dir.iterdir()):
            if t.is_dir() and not t.name.startswith((".", "_")):
                packaged_tasks.append(t.name)

    fingerprint = _compute_workspace_fingerprint(root, head_commit, modified_count)
    return RepositoryIndex(
        repo_name=repo_name,
        workspace_root=root,
        is_git=is_git,
        git_root=git_root,
        origin_url=origin_url,
        active_branch=active_branch,
        head_commit=head_commit,
        is_clean=is_clean,
        modified_files_count=modified_count,
        changed_files=changed_files,
        project_name=project_name,
        project_version=project_version,
        project_description=project_description,
        dependencies=dependencies,
        optional_dependencies=optional_deps,
        entry_points=entry_points,
        layout_type=layout_type,
        key_directories=key_dirs,
        key_files=key_files,
        documentation_files=doc_files,
        ci_workflows=ci_workflows,
        modules=modules,
        test_files=test_files,
        test_categories=test_categories,
        packaged_tasks=packaged_tasks,
        fingerprint=fingerprint,
    )


_INDEX_CACHE: Dict[str, RepositoryIndex] = {}


def is_repository_index_stale(index: RepositoryIndex) -> bool:
    """Checks quickly whether the cached RepositoryIndex differs from live git/filesystem state."""
    root = index.workspace_root
    head_commit: Optional[str] = index.head_commit
    modified_count = index.modified_files_count
    if index.is_git and index.git_root:
        try:
            head_commit = get_head_commit_sha(index.git_root)
        except Exception:
            pass
        try:
            proc = run_git(["status", "--porcelain", "-uall"], cwd=index.git_root, timeout=5.0, check=False)
            if proc.returncode == 0:
                modified_count = len([ln for ln in proc.stdout.splitlines() if ln.strip()])
        except Exception:
            pass
    current_fp = _compute_workspace_fingerprint(root, head_commit, modified_count)
    return current_fp != index.fingerprint


def get_or_build_repository_index(
    workspace_root: Optional[Path] = None,
    force_refresh: bool = False,
) -> RepositoryIndex:
    """Returns a cached RepositoryIndex when fresh, or rebuilds incrementally when stale."""
    start = (workspace_root or Path.cwd()).resolve()
    git_root = _find_git_root(start)
    cache_key = str(git_root if git_root else start)

    cached = _INDEX_CACHE.get(cache_key)
    if cached is not None and not force_refresh and not is_repository_index_stale(cached):
        return cached

    built = build_repository_index(workspace_root=start)
    _INDEX_CACHE[cache_key] = built
    return built


def clear_repository_index_cache() -> None:
    """Clears the in-memory repository index cache."""
    _INDEX_CACHE.clear()


def analyze_repository_improvements(index: RepositoryIndex) -> Dict[str, Any]:
    """
    Performs strictly read-only, evidence-grounded repository analysis across
    architecture, maintainability, tests, error handling, docs, CI, and dependencies.
    Never claims a security vulnerability exists merely because a scanner was not run.
    """
    findings: List[ImprovementFinding] = []

    # 1. Oversized / high-density modules (Maintainability & Refactoring)
    large_modules = [m for m in index.modules if m.lines >= 550]
    for mod in sorted(large_modules, key=lambda m: m.lines, reverse=True)[:5]:
        findings.append(
            ImprovementFinding(
                finding=f"Large module '{mod.rel_path}' ({mod.lines} lines)",
                evidence=f"Static AST/line count measured {mod.lines} lines, {len(mod.classes)} classes, {len(mod.functions)} top-level functions.",
                location=mod.rel_path,
                why_it_matters="Oversized modules increase cognitive load, merge conflicts, and coupling across responsibilities.",
                priority="Medium",
                recommended_action="Consider decomposing cohesive helpers or submodules along single-responsibility boundaries.",
                confidence=0.95,
                verification_status="OPTIONAL_IMPROVEMENT",
                category="maintainability",
            )
        )

    # 2. Bare or broad exception handlers (Error Handling)
    for mod in index.modules:
        if mod.bare_except_count > 0:
            findings.append(
                ImprovementFinding(
                    finding=f"Bare 'except:' clause(s) detected in '{mod.rel_path}'",
                    evidence=f"AST scan found {mod.bare_except_count} bare except handler(s) catching KeyboardInterrupt/SystemExit.",
                    location=mod.rel_path,
                    why_it_matters="Bare except handlers mask fatal signals and unexpected programming errors.",
                    priority="High",
                    recommended_action="Replace bare 'except:' with explicit expected exception classes.",
                    confidence=1.0,
                    verification_status="VERIFIED_DEFECT",
                    category="error_handling",
                )
            )
        elif mod.broad_except_count >= 4:
            findings.append(
                ImprovementFinding(
                    finding=f"Frequent broad 'except Exception' handlers in '{mod.rel_path}'",
                    evidence=f"AST scan observed {mod.broad_except_count} broad Exception handlers.",
                    location=mod.rel_path,
                    why_it_matters="Excessive broad exception catches can obscure specific failure modes unless strictly justified at I/O boundaries.",
                    priority="Low",
                    recommended_action="Review catch blocks and narrow to domain-specific exceptions where practical.",
                    confidence=0.8,
                    verification_status="POTENTIAL_RISK",
                    category="error_handling",
                )
            )

    # 3. Modules lacking matching unit test filename (Test Coverage Gaps)
    non_init_modules = [m for m in index.modules if not m.rel_path.endswith("__init__.py") and not m.rel_path.endswith("__main__.py")]
    unmatched = [m for m in non_init_modules if not index.find_related_tests(m)]
    if non_init_modules and unmatched:
        sample = ", ".join(m.rel_path for m in unmatched[:6])
        findings.append(
            ImprovementFinding(
                finding=f"{len(unmatched)}/{len(non_init_modules)} source modules lack a name-matched test file",
                evidence=f"Filename-based mapping found no direct 'test_<module>.py' match for: {sample}{'...' if len(unmatched) > 6 else ''}.",
                location="tests/",
                why_it_matters="Modules may still be tested indirectly via integration/scenario suites, so missing coverage requires pytest-cov verification.",
                priority="Medium",
                recommended_action="Run coverage measurement (pytest --cov) to separate indirectly covered modules from true coverage gaps.",
                confidence=0.7,
                verification_status="MISSING_EVIDENCE",
                category="testing",
            )
        )

    # 4. Missing module docstrings (Documentation Quality)
    no_doc_mods = [m for m in non_init_modules if not m.has_docstring]
    if no_doc_mods:
        findings.append(
            ImprovementFinding(
                finding=f"{len(no_doc_mods)} module(s) omit top-level module docstrings",
                evidence=f"AST docstring check found missing module docstrings in: {', '.join(m.rel_path for m in no_doc_mods[:5])}.",
                location=no_doc_mods[0].rel_path,
                why_it_matters="Module-level docstrings clarify ownership and boundaries for contributors and static indexers.",
                priority="Low",
                recommended_action="Add concise module docstrings summarizing each module's responsibility.",
                confidence=1.0,
                verification_status="OPTIONAL_IMPROVEMENT",
                category="documentation",
            )
        )

    # 5. Working-tree dirty state (Git / Hygiene)
    if index.is_git and not index.is_clean:
        findings.append(
            ImprovementFinding(
                finding=f"Uncommitted working-tree changes present ({index.modified_files_count} item(s))",
                evidence=f"Git status on branch '{index.active_branch}' reported {index.modified_files_count} modified/untracked path(s): {', '.join(index.changed_files[:6])}.",
                location=str(index.workspace_root),
                why_it_matters="Uncommitted changes should be reviewed, tested, and explicitly committed when ready.",
                priority="Medium",
                recommended_action="Review diff and run the full test suite before staging or committing.",
                confidence=1.0,
                verification_status="OPTIONAL_IMPROVEMENT",
                category="git_hygiene",
            )
        )

    # 6. CI & Dependency checks
    if not index.ci_workflows:
        findings.append(
            ImprovementFinding(
                finding="No GitHub Actions workflows detected under .github/workflows/",
                evidence="Directory check found no .yml/.yaml CI workflow files.",
                location=".github/workflows/",
                why_it_matters="Automated CI gates prevent regressions and packaging drift across commits.",
                priority="Medium",
                recommended_action="Add a lightweight CI workflow executing pytest and linter checks.",
                confidence=0.9,
                verification_status="POTENTIAL_RISK",
                category="cicd",
            )
        )

    # 7. Explicit Missing Evidence notice for security/runtime scanners (never fabricate vulnerabilities)
    findings.append(
        ImprovementFinding(
            finding="Dynamic test coverage, static type-check (mypy), and dependency vulnerability scans were not executed",
            evidence="This analysis performed read-only AST and metadata inspection only; ruff/mypy/pip-audit were not run.",
            location=str(index.workspace_root),
            why_it_matters="Absence of a live scan is missing evidence, NOT confirmation of either defects or zero risk.",
            priority="Low",
            recommended_action="Run 'pytest', 'ruff check', and 'mypy' explicitly when full runtime verification is desired.",
            confidence=1.0,
            verification_status="MISSING_EVIDENCE",
            category="verification_boundary",
        )
    )

    priority_order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    findings.sort(key=lambda f: (priority_order.get(f.priority, 9), -f.confidence))

    return {
        "repository": index.repo_name,
        "branch": index.active_branch,
        "head_commit": index.head_commit,
        "modules_analyzed": len(index.modules),
        "test_files_found": len(index.test_files),
        "ci_workflows": index.ci_workflows,
        "findings_count": len(findings),
        "findings": [f.to_dict() for f in findings],
        "summary": (
            f"Read-only review of '{index.repo_name}' ({len(index.modules)} modules, {len(index.test_files)} test files): "
            f"{len(findings)} structured observation(s) categorized across defects, risks, missing evidence, and improvements."
        ),
    }
