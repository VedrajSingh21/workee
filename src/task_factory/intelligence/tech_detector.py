"""
Deterministic project metadata, dependency, entry-point, and technology detector.

Parses static manifest files (`pyproject.toml`, `requirements*.txt`, `package.json`,
`Cargo.toml`, `go.mod`) without executing untrusted project code, and probes local
installed tool versions safely via `shell=False` with bounded timeouts.
"""

from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from task_factory.agent.knowledge_models import contains_secret, redact_secrets_in_text
from task_factory.git import get_git_version

from .filesystem import FilesystemScanResult
from .models import (
    DependencyInfo,
    EntryPointInfo,
    EnvironmentInfo,
    LanguageStats,
    ProjectMetadata,
    TechnologyDetection,
)

MAX_MANIFEST_READ_BYTES = 262_144  # 256 KB
MAX_README_READ_BYTES = 65_536  # 64 KB

_REQ_LINE_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]+\])?\s*([<>=!~].*)?$")

KNOWN_FRAMEWORKS: Dict[str, str] = {
    "pytest": "pytest",
    "unittest2": "unittest2",
    "click": "Click",
    "typer": "Typer",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "pydantic": "Pydantic",
    "sqlalchemy": "SQLAlchemy",
    "google-genai": "Google GenAI SDK",
    "openai": "OpenAI SDK",
    "anthropic": "Anthropic SDK",
    "numpy": "NumPy",
    "pandas": "pandas",
    "rich": "Rich",
    "ruff": "Ruff",
    "mypy": "mypy",
    "react": "React",
    "next": "Next.js",
    "express": "Express",
    "typescript": "TypeScript",
    "vite": "Vite",
    "vitest": "Vitest",
    "jest": "Jest",
    "tailwindcss": "Tailwind CSS",
}

TEST_FRAMEWORK_DEPS = {"pytest", "jest", "vitest", "mocha", "playwright", "hypothesis", "tox", "nox"}


def _probe_tool_version(binary: str, args: Tuple[str, ...] = ("--version",), timeout: float = 3.0) -> Optional[str]:
    resolved = shutil.which(binary)
    if not resolved:
        return None
    try:
        proc = subprocess.run(
            [resolved, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode == 0:
            out = (proc.stdout or proc.stderr or "").strip().splitlines()
            if out:
                return redact_secrets_in_text(out[0].strip())[:80]
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def _parse_req_spec(raw: str) -> Tuple[str, str]:
    cleaned = raw.split(";", 1)[0].split("#", 1)[0].strip()
    m = _REQ_LINE_RE.match(cleaned)
    if not m:
        return "", ""
    return m.group(1), (m.group(2) or "").strip()


def _safe_read_text(path: Path, max_bytes: int) -> Optional[str]:
    try:
        if path.stat().st_size > max_bytes:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


class TechDetector:
    """Extracts technology stack, manifests, dependencies, and host tool versions."""

    def detect_environment(self, languages: List[str]) -> EnvironmentInfo:
        tools: Dict[str, str] = {}
        git_ver = get_git_version()
        if "Python" in languages:
            for tool in ("uv", "pip", "pytest", "ruff", "mypy"):
                ver = _probe_tool_version(tool)
                if ver:
                    tools[tool] = ver
        if "JavaScript" in languages or "TypeScript" in languages:
            for tool in ("node", "npm", "pnpm", "yarn"):
                ver = _probe_tool_version(tool)
                if ver:
                    tools[tool] = ver
        if "Go" in languages:
            ver = _probe_tool_version("go", args=("version",))
            if ver:
                tools["go"] = ver
        if "Rust" in languages:
            ver = _probe_tool_version("cargo")
            if ver:
                tools["cargo"] = ver

        return EnvironmentInfo(
            os_name=platform.system(),
            os_release=platform.release(),
            python_version=platform.python_version(),
            python_executable=sys.executable,
            git_version=git_ver,
            detected_tools=tools,
        )

    def detect(
        self,
        root: Path,
        fs_result: FilesystemScanResult,
        ast_supported_languages: set[str],
    ) -> Tuple[TechnologyDetection, ProjectMetadata, List[EntryPointInfo], List[str]]:
        warnings: List[str] = []
        metadata = ProjectMetadata()
        entry_points: List[EntryPointInfo] = []
        deps: List[DependencyInfo] = []
        pkg_managers: List[str] = []
        test_frameworks: List[str] = []
        unknown_or_unsupported: List[str] = []

        # Sort manifests shallowest-first so root manifests take precedence over nested examples/subprojects
        manifests = sorted(fs_result.manifest_files, key=lambda m: (len(Path(m).parts), m))
        lower_manifests: Dict[str, str] = {}
        for m in manifests:
            key = Path(m).name.lower()
            if key not in lower_manifests:
                lower_manifests[key] = m

        # Package manager lockfile/manifest signals
        if "uv.lock" in lower_manifests:
            pkg_managers.append("uv")
        if "poetry.lock" in lower_manifests:
            pkg_managers.append("poetry")
        if "pipfile" in lower_manifests or "pipfile.lock" in lower_manifests:
            pkg_managers.append("pipenv")
        if "pyproject.toml" in lower_manifests or any(
            k.startswith("requirements") for k in lower_manifests
        ):
            if "pip" not in pkg_managers and not any(m in pkg_managers for m in ("uv", "poetry", "pipenv")):
                pkg_managers.append("pip")
        if "pnpm-lock.yaml" in lower_manifests:
            pkg_managers.append("pnpm")
        if "yarn.lock" in lower_manifests:
            pkg_managers.append("yarn")
        if "package-lock.json" in lower_manifests or ("package.json" in lower_manifests and not any(m in pkg_managers for m in ("pnpm", "yarn"))):
            pkg_managers.append("npm")
        if "cargo.toml" in lower_manifests:
            pkg_managers.append("cargo")
        if "go.mod" in lower_manifests:
            pkg_managers.append("go")

        # Parse pyproject.toml
        if "pyproject.toml" in lower_manifests:
            rel_py = lower_manifests["pyproject.toml"]
            self._parse_pyproject(root / rel_py, rel_py, metadata, deps, entry_points, test_frameworks, warnings)

        # Parse requirements*.txt
        for m_rel in manifests:
            m_name = Path(m_rel).name.lower()
            if m_name.startswith("requirements") and m_name.endswith(".txt"):
                self._parse_requirements(root / m_rel, m_rel, deps, warnings)

        # Parse package.json
        if "package.json" in lower_manifests:
            rel_pkg = lower_manifests["package.json"]
            self._parse_package_json(root / rel_pkg, rel_pkg, metadata, deps, entry_points, warnings)

        # Parse Cargo.toml
        if "cargo.toml" in lower_manifests:
            rel_cargo = lower_manifests["cargo.toml"]
            self._parse_cargo_toml(root / rel_cargo, rel_cargo, metadata, warnings)

        # Parse go.mod
        if "go.mod" in lower_manifests:
            rel_go = lower_manifests["go.mod"]
            self._parse_go_mod(root / rel_go, rel_go, metadata, warnings)

        # Extract README summary safely
        for doc_rel in fs_result.documentation_files:
            if Path(doc_rel).name.lower().startswith("readme"):
                summary = self._extract_readme_summary(root / doc_rel)
                if summary:
                    metadata.readme_summary = summary
                    metadata.metadata_sources.append(doc_rel)
                break

        # Detect test frameworks from dependencies + test files
        dep_names_lower = {d.name.lower() for d in deps}
        for tf in sorted(TEST_FRAMEWORK_DEPS):
            if tf in dep_names_lower and tf not in test_frameworks:
                test_frameworks.append(tf)
        if not test_frameworks and any(f.endswith(".py") for f in fs_result.test_files):
            test_frameworks.append("pytest/unittest (inferred from Python test files)")

        # Language statistics & honest AST support reporting
        lang_stats: List[LanguageStats] = []
        for lang, files in sorted(fs_result.source_files_by_language.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            is_supported = lang in ast_supported_languages
            note = None if is_supported else "File extension detected; AST analysis not implemented for this language."
            if not is_supported:
                unknown_or_unsupported.append(f"{lang} AST analysis (not implemented; {len(files)} file(s) detected)")
            lang_stats.append(
                LanguageStats(
                    language=lang,
                    file_count=len(files),
                    extensions=sorted(fs_result.extensions_by_language.get(lang, set())),
                    ast_supported=is_supported,
                    note=note,
                )
            )

        if not manifests:
            unknown_or_unsupported.append("No dependency manifest found (e.g. pyproject.toml, package.json, requirements.txt)")

        tech = TechnologyDetection(
            languages=lang_stats,
            frameworks_and_libraries=deps,
            package_managers=pkg_managers,
            dependency_manifests=manifests,
            test_frameworks=test_frameworks,
            unknown_or_unsupported=unknown_or_unsupported,
        )
        return tech, metadata, entry_points, warnings

    def _parse_pyproject(
        self,
        path: Path,
        rel_path: str,
        metadata: ProjectMetadata,
        deps: List[DependencyInfo],
        entry_points: List[EntryPointInfo],
        test_frameworks: List[str],
        warnings: List[str],
    ) -> None:
        raw = _safe_read_text(path, MAX_MANIFEST_READ_BYTES)
        if raw is None:
            warnings.append(f"Could not read manifest '{rel_path}' within size limit.")
            return
        try:
            data = tomllib.loads(raw)
        except tomllib.TOMLDecodeError as exc:
            warnings.append(f"Malformed TOML in '{rel_path}': {exc}")
            return

        metadata.metadata_sources.append(rel_path)
        proj = data.get("project", {})
        if isinstance(proj, dict):
            metadata.name = metadata.name or proj.get("name")
            metadata.version = metadata.version or proj.get("version")
            desc = proj.get("description")
            if isinstance(desc, str) and not contains_secret(desc):
                metadata.description = metadata.description or redact_secrets_in_text(desc.strip())
            if isinstance(proj.get("requires-python"), str):
                metadata.requires_python = proj["requires-python"]
            lic = proj.get("license")
            if isinstance(lic, str):
                metadata.license_name = lic
            elif isinstance(lic, dict) and isinstance(lic.get("text"), str):
                metadata.license_name = lic["text"]

            for raw_dep in proj.get("dependencies", []) or []:
                if isinstance(raw_dep, str):
                    name, spec = _parse_req_spec(raw_dep)
                    if name:
                        deps.append(DependencyInfo(name=name, specifier=spec, scope="runtime", source_manifest=rel_path))

            opt = proj.get("optional-dependencies", {})
            if isinstance(opt, dict):
                for group, group_deps in opt.items():
                    if isinstance(group_deps, list):
                        for raw_dep in group_deps:
                            if isinstance(raw_dep, str):
                                name, spec = _parse_req_spec(raw_dep)
                                if name:
                                    scope = "dev" if str(group).lower() in {"dev", "test", "tests"} else f"optional:{group}"
                                    deps.append(DependencyInfo(name=name, specifier=spec, scope=scope, source_manifest=rel_path))

            scripts = proj.get("scripts", {})
            if isinstance(scripts, dict):
                for cmd_name, target in scripts.items():
                    if isinstance(cmd_name, str) and isinstance(target, str):
                        entry_points.append(
                            EntryPointInfo(
                                name=cmd_name,
                                kind="cli_script",
                                target=target,
                                source=f"{rel_path} [project.scripts]",
                            )
                        )

        tool = data.get("tool", {})
        if isinstance(tool, dict):
            if "pytest" in tool and "pytest" not in test_frameworks:
                test_frameworks.append("pytest")

    def _parse_requirements(
        self,
        path: Path,
        rel_path: str,
        deps: List[DependencyInfo],
        warnings: List[str],
    ) -> None:
        raw = _safe_read_text(path, MAX_MANIFEST_READ_BYTES)
        if raw is None:
            warnings.append(f"Could not read manifest '{rel_path}' within size limit.")
            return
        scope = "dev" if ("dev" in path.name.lower() or "ci" in path.name.lower()) else "runtime"
        for idx, line in enumerate(raw.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "-r", "--")):
                continue
            name, spec = _parse_req_spec(stripped)
            if name:
                deps.append(DependencyInfo(name=name, specifier=spec, scope=scope, source_manifest=rel_path))
            else:
                warnings.append(f"Unparsed requirement line in '{rel_path}' line {idx}.")

    def _parse_package_json(
        self,
        path: Path,
        rel_path: str,
        metadata: ProjectMetadata,
        deps: List[DependencyInfo],
        entry_points: List[EntryPointInfo],
        warnings: List[str],
    ) -> None:
        raw = _safe_read_text(path, MAX_MANIFEST_READ_BYTES)
        if raw is None:
            warnings.append(f"Could not read manifest '{rel_path}' within size limit.")
            return
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            warnings.append(f"Malformed JSON in '{rel_path}': {exc}")
            return
        if not isinstance(data, dict):
            warnings.append(f"Unexpected non-object JSON in '{rel_path}'.")
            return

        metadata.metadata_sources.append(rel_path)
        metadata.name = metadata.name or data.get("name")
        metadata.version = metadata.version or data.get("version")
        desc = data.get("description")
        if isinstance(desc, str) and not contains_secret(desc):
            metadata.description = metadata.description or redact_secrets_in_text(desc.strip())

        if isinstance(data.get("main"), str):
            entry_points.append(
                EntryPointInfo(name="main", kind="package_main", target=data["main"], source=rel_path)
            )
        bin_field = data.get("bin")
        if isinstance(bin_field, str):
            entry_points.append(
                EntryPointInfo(name=str(data.get("name") or "bin"), kind="cli_script", target=bin_field, source=rel_path)
            )
        elif isinstance(bin_field, dict):
            for k, v in bin_field.items():
                if isinstance(v, str):
                    entry_points.append(EntryPointInfo(name=str(k), kind="cli_script", target=v, source=rel_path))

        for dep_key, scope in (("dependencies", "runtime"), ("devDependencies", "dev")):
            section = data.get(dep_key)
            if isinstance(section, dict):
                for pkg_name, ver in section.items():
                    deps.append(
                        DependencyInfo(
                            name=str(pkg_name),
                            specifier=str(ver) if ver is not None else "",
                            scope=scope,
                            source_manifest=rel_path,
                        )
                    )

    def _parse_cargo_toml(
        self,
        path: Path,
        rel_path: str,
        metadata: ProjectMetadata,
        warnings: List[str],
    ) -> None:
        raw = _safe_read_text(path, MAX_MANIFEST_READ_BYTES)
        if raw is None:
            return
        try:
            data = tomllib.loads(raw)
        except tomllib.TOMLDecodeError as exc:
            warnings.append(f"Malformed TOML in '{rel_path}': {exc}")
            return
        metadata.metadata_sources.append(rel_path)
        pkg = data.get("package", {})
        if isinstance(pkg, dict):
            metadata.name = metadata.name or pkg.get("name")
            metadata.version = metadata.version or pkg.get("version")

    def _parse_go_mod(
        self,
        path: Path,
        rel_path: str,
        metadata: ProjectMetadata,
        warnings: List[str],
    ) -> None:
        raw = _safe_read_text(path, MAX_MANIFEST_READ_BYTES)
        if raw is None:
            return
        metadata.metadata_sources.append(rel_path)
        for line in raw.splitlines():
            stripped = line.strip()
            if stripped.startswith("module ") and not metadata.name:
                metadata.name = stripped.split(None, 1)[1].strip()

    def _extract_readme_summary(self, path: Path) -> Optional[str]:
        raw = _safe_read_text(path, MAX_README_READ_BYTES)
        if not raw or contains_secret(raw):
            return None
        paragraphs: List[str] = []
        current: List[str] = []
        for line in raw.splitlines():
            stripped = line.strip()
            if not stripped:
                if current:
                    paragraphs.append(" ".join(current))
                    current = []
                    if len(paragraphs) >= 2:
                        break
                continue
            if stripped.startswith(("#", "![", "[![", "---", "```", ">")):
                continue
            current.append(stripped)
        if current and len(paragraphs) < 2:
            paragraphs.append(" ".join(current))
        if not paragraphs:
            return None
        summary = redact_secrets_in_text(paragraphs[0])
        return summary[:320] + ("..." if len(summary) > 320 else "")
