"""
Automatic Test Case Generation & Execution Engine (`workee test-gen`).

Inspects Python modules using `PythonASTParser`, generates runnable `pytest`
import, signature, sample-call and negative tests, and optionally executes them via
`pytest` (`shell=False`) to report actual pass/fail results.
"""

from __future__ import annotations

import ast
import datetime
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from task_factory.agent.knowledge_models import redact_secrets_in_text
from task_factory.analyzers.models import FunctionSymbol, ModuleInventory
from task_factory.analyzers.python_ast import PythonASTParser

from .analyzers import _rel_path_to_module_name
from .js_ast import JSASTParser, JSModuleInventory
from .models import ProjectScanReport

_PYTEST_SUMMARY_RE = re.compile(r"(\d+)\s+(passed|failed|error|errors|skipped)")


@dataclass
class GeneratedTestFile:
    """Represents a synthesized pytest test file."""

    target_module: str
    target_source_path: str
    test_file_name: str
    test_count: int
    functions_covered: List[str] = field(default_factory=list)
    classes_covered: List[str] = field(default_factory=list)
    content: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TestRunResult:
    """Empirical pytest execution outcome."""

    status: str  # "NOT_RUN" | "PASSED" | "FAILED" | "SKIPPED" | "ERROR"
    command: Optional[str] = None
    exit_code: Optional[int] = None
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    summary: str = "Test execution not requested (use --run to execute pytest)."

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TestGenerationReport:
    """Complete output of `workee test-gen`."""

    schema_version: str
    generated_at_utc: str
    project_root: str
    repo_name: str
    written_to_disk: bool
    output_dir: Optional[str]
    generated_files: List[GeneratedTestFile] = field(default_factory=list)
    execution: TestRunResult = field(default_factory=lambda: TestRunResult(status="NOT_RUN"))
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "generated_at_utc": self.generated_at_utc,
            "project_root": self.project_root,
            "repo_name": self.repo_name,
            "written_to_disk": self.written_to_disk,
            "output_dir": self.output_dir,
            "generated_files": [f.to_dict() for f in self.generated_files],
            "execution": self.execution.to_dict(),
            "warnings": list(self.warnings),
        }


def _sample_value_for_annotation(annotation: Optional[str]) -> Optional[str]:
    if not annotation:
        return None
    norm = annotation.strip().lower()
    if norm in {"int", "builtins.int"}:
        return "1"
    if norm in {"float", "builtins.float"}:
        return "1.5"
    if norm in {"str", "builtins.str"}:
        return '"sample"'
    if norm in {"bool", "builtins.bool"}:
        return "True"
    if norm.startswith("list") or norm == "list":
        return "[]"
    if norm.startswith("dict") or norm == "dict":
        return "{}"
    if norm.startswith("optional"):
        return "None"
    return None


def _render_function_tests(mod_name: str, fn: FunctionSymbol) -> List[str]:
    """Generate signature, happy-path (when safely inferable), and negative tests for a function."""
    lines: List[str] = []
    safe_fn = fn.name
    params = fn.signature.parameters
    required_params = [
        p for p in params
        if not p.has_default and p.kind in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD", "KEYWORD_ONLY")
    ]

    # 1. Signature & callable contract test
    lines.append(f"def test_{safe_fn}_signature_contract():")
    lines.append(f"    sig = inspect.signature(target_mod.{safe_fn})")
    lines.append(f"    assert callable(target_mod.{safe_fn})")
    lines.append(f"    assert len(sig.parameters) == {len(params)}")
    lines.append("")

    # 2. Negative test when function has required positional parameters
    pos_required = [p for p in required_params if p.kind in ("POSITIONAL_ONLY", "POSITIONAL_OR_KEYWORD")]
    if pos_required and not fn.is_async:
        lines.append(f"def test_{safe_fn}_missing_required_args_raises_type_error():")
        lines.append("    with pytest.raises(TypeError):")
        lines.append(f"        target_mod.{safe_fn}()")
        lines.append("")

    # 3. Typed boundary call test if all required parameters have simple primitive annotations
    if not fn.is_async and len(pos_required) == len(required_params) and len(required_params) <= 4:
        sample_args: List[str] = []
        can_call = True
        for p in required_params:
            val = _sample_value_for_annotation(p.type_annotation)
            if val is None:
                can_call = False
                break
            sample_args.append(val)
        if can_call and len(required_params) > 0:
            arg_str = ", ".join(sample_args)
            lines.append(f"def test_{safe_fn}_accepts_typed_inputs():")
            if fn.signature.return_annotation and fn.signature.return_annotation.strip() in {"int", "str", "bool", "float", "list", "dict"}:
                lines.append(f"    result = target_mod.{safe_fn}({arg_str})")
                lines.append(f"    assert isinstance(result, {fn.signature.return_annotation.strip()})")
            else:
                lines.append("    # Sample-call smoke only; no expected result is known.")
                lines.append(f"    target_mod.{safe_fn}({arg_str})")
            lines.append("")

    return lines


def _synthesize_module_tests(inv: ModuleInventory, mod_name: str) -> Optional[GeneratedTestFile]:
    """Synthesize a valid pytest module for a parsed Python ModuleInventory."""
    public_funcs = [f for f in inv.functions if not f.name.startswith("_")][:8]
    public_classes = [c for c in inv.classes if not c.name.startswith("_")][:6]
    if not public_funcs and not public_classes:
        return None

    lines: List[str] = [
        f'"""Auto-generated pytest suite for `{mod_name}` ({inv.file_path})."""',
        "",
        "import importlib",
        "import inspect",
        "import pytest",
        "",
        f'target_mod = importlib.import_module("{mod_name}")',
        "",
        "",
        "def test_module_imports_cleanly():",
        "    assert target_mod is not None",
        "",
    ]

    for fn in public_funcs:
        lines.extend(_render_function_tests(mod_name, fn))

    for cls in public_classes:
        lines.append(f"def test_{cls.name.lower()}_class_contract():")
        lines.append(f"    cls_obj = getattr(target_mod, {cls.name!r})")
        lines.append("    assert inspect.isclass(cls_obj)")
        public_methods = [m.name for m in cls.methods if not m.name.startswith("_")][:5]
        for m_name in public_methods:
            lines.append(f"    assert callable(getattr(cls_obj, {m_name!r}))")
        lines.append("")

    content = "\n".join(lines).rstrip() + "\n"
    try:
        tree = ast.parse(content)
    except SyntaxError:
        return None

    test_count = sum(
        1 for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    )
    stem = mod_name.replace(".", "_")
    return GeneratedTestFile(
        target_module=mod_name,
        target_source_path=inv.file_path,
        test_file_name=f"test_generated_{stem}.py",
        test_count=test_count,
        functions_covered=[f.name for f in public_funcs],
        classes_covered=[c.name for c in public_classes],
        content=content,
    )


def _synthesize_js_module_tests(inv: JSModuleInventory, import_target: str) -> Optional[GeneratedTestFile]:
    """Generate a node:test-compatible test file for exported JS/TS symbols."""
    exported_funcs = [f for f in inv.functions if f.is_exported]
    exported_classes = [c for c in inv.classes if c.is_exported]
    if not exported_funcs and not exported_classes:
        return None

    is_ts = inv.language == "TypeScript"
    ext = ".test.ts" if is_ts else ".test.mjs"
    stem = re.sub(r"[^A-Za-z0-9_]+", "_", Path(inv.file_path).stem).strip("_") or "module"

    lines = [
        f"// Auto-generated test suite for {inv.file_path} ({inv.language})",
        "import test from 'node:test';",
        "import assert from 'node:assert/strict';",
        f"import * as targetMod from {import_target!r};",
        "",
    ]

    test_count = 0
    for fn in exported_funcs[:8]:
        test_count += 1
        lines.extend([
            f"test('{fn.name} is exported and callable', () => {{",
            f"  assert.equal(typeof targetMod.{fn.name}, 'function');",
            "});",
            "",
        ])

    for cls in exported_classes[:5]:
        test_count += 1
        lines.extend([
            f"test('{cls.name} class contract', () => {{",
            f"  assert.equal(typeof targetMod.{cls.name}, 'function');",
            "});",
            "",
        ])

    return GeneratedTestFile(
        target_module=inv.module_name,
        target_source_path=inv.file_path,
        test_file_name=f"test_generated_{stem}{ext}",
        test_count=test_count,
        functions_covered=[f.name for f in exported_funcs[:8]],
        classes_covered=[c.name for c in exported_classes[:5]],
        content="\n".join(lines).rstrip() + "\n",
    )


def _parse_pytest_counts(output: str) -> Dict[str, int]:
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0}
    for num_str, label in _PYTEST_SUMMARY_RE.findall(output.lower()):
        num = int(num_str)
        if label in ("error", "errors"):
            counts["errors"] += num
        elif label in counts:
            counts[label] += num
    return counts


class LocalTestGenerator:
    """Generates and optionally executes pytest suites for local Python repositories."""

    SCHEMA_VERSION = "1.0"

    def generate(
        self,
        root: Path,
        scan_report: ProjectScanReport,
        *,
        output_dir: Optional[Path] = None,
        write_files: bool = False,
        run_tests: bool = False,
        max_targets: int = 8,
    ) -> TestGenerationReport:
        parser = PythonASTParser()
        js_parser = JSASTParser()
        warnings: List[str] = []
        generated: List[GeneratedTestFile] = []

        existing_test_stems = {Path(t).stem.lower() for t in scan_report.structure.test_files}
        candidate_modules = [
            m for m in scan_report.modules
            if m.parsing_status == "SUCCESS"
            and m.language in {"Python", "JavaScript", "TypeScript"}
            and not any(part in {"tests", "test", "__tests__"} for part in Path(m.rel_path).parts)
            and not Path(m.rel_path).name.startswith("test_")
            and not Path(m.rel_path).name.endswith((".test.js", ".spec.js", ".test.ts", ".spec.ts"))
            and Path(m.rel_path).name != "__init__.py"
            and not m.has_main_guard
        ]
        # Prioritize untested modules first, then largest modules
        candidate_modules.sort(
            key=lambda m: (
                f"test_{Path(m.rel_path).stem.lower()}" in existing_test_stems,
                -m.line_count,
                m.rel_path,
            )
        )

        for mod in candidate_modules:
            if len(generated) >= max_targets:
                break
            fpath = root / mod.rel_path
            if mod.language == "Python":
                mod_name = _rel_path_to_module_name(mod.rel_path)
                inv = parser.parse_file(fpath, mod.rel_path, mod_name)
                if inv.parsing_status != "SUCCESS":
                    continue
                gen_file = _synthesize_module_tests(inv, mod_name)
            else:
                js_inv = js_parser.parse_file(fpath, mod.rel_path, mod.module_name, mod.language)
                if js_inv.parsing_status != "SUCCESS":
                    continue
                # Preview follows the default destination; written scaffolds use
                # the actual destination so imports resolve after moving out of src.
                destination = output_dir or (root / "tests" / "generated")
                try:
                    target_import = os.path.relpath(fpath, destination).replace(os.sep, "/")
                except ValueError:
                    warnings.append(f"Cannot construct relative module import for {mod.rel_path}; skipped.")
                    continue
                if not target_import.startswith("."):
                    target_import = "./" + target_import
                gen_file = _synthesize_js_module_tests(js_inv, target_import)
            if gen_file is not None:
                generated.append(gen_file)

        if any(gf.test_file_name.endswith((".mjs", ".ts")) for gf in generated):
            warnings.append("JS/TS export contract scaffolds are not executed by Workee; use the project's configured Node/TypeScript runner.")
        if not generated:
            has_js_ts = any(m.language in {"JavaScript", "TypeScript"} for m in scan_report.modules)
            warnings.append(
                "No eligible public Python/JS/TS modules found for test generation."
                if has_js_ts
                else "No eligible public Python modules found for test generation."
            )

        resolved_out_dir: Optional[Path] = None
        if write_files and generated:
            resolved_out_dir = output_dir or (root / "tests" / "generated")
            resolved_out_dir.mkdir(parents=True, exist_ok=True)
            for gf in generated:
                (resolved_out_dir / gf.test_file_name).write_text(gf.content, encoding="utf-8")

        if run_tests:
            execution = self._execute_generated_tests(root, generated, resolved_out_dir if write_files else None)
        else:
            execution = TestRunResult(status="NOT_RUN")

        return TestGenerationReport(
            schema_version=self.SCHEMA_VERSION,
            generated_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
            project_root=str(root),
            repo_name=scan_report.repo_name,
            written_to_disk=write_files and bool(generated),
            output_dir=str(resolved_out_dir) if resolved_out_dir else None,
            generated_files=generated,
            execution=execution,
            warnings=warnings,
        )

    def _execute_generated_tests(
        self,
        root: Path,
        generated: List[GeneratedTestFile],
        written_dir: Optional[Path],
    ) -> TestRunResult:
        py_generated = [gf for gf in generated if gf.test_file_name.endswith(".py")]
        if not py_generated:
            if generated:
                return TestRunResult(
                    status="SKIPPED",
                    summary="Generated JS/TS export-contract scaffolds require the project’s Node/TypeScript runner; Workee did not execute them.",
                )
            return TestRunResult(status="SKIPPED", summary="No generated test files to execute.")

        with tempfile.TemporaryDirectory(prefix="workee_testgen_") as tmp_dir:
            if written_dir is not None:
                run_dir = written_dir.resolve()
            else:
                run_dir = (Path(tmp_dir) / "generated_tests").resolve()
                run_dir.mkdir(parents=True, exist_ok=True)
                for gf in py_generated:
                    (run_dir / gf.test_file_name).write_text(gf.content, encoding="utf-8")

            env = dict(os.environ)
            py_paths = [str(root)]
            if (root / "src").is_dir():
                py_paths.insert(0, str(root / "src"))
            env["PYTHONPATH"] = os.pathsep.join(py_paths)

            cmd = [sys.executable, "-B", "-m", "pytest", "-q", str(run_dir)]
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=root,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=90.0,
                    check=False,
                )
                combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
                counts = _parse_pytest_counts(combined)
                tail = [ln.strip() for ln in combined.strip().splitlines() if ln.strip()]
                summary = redact_secrets_in_text(tail[-1] if tail else f"exit code {proc.returncode}")[:200]
                return TestRunResult(
                    status="PASSED" if proc.returncode == 0 else "FAILED",
                    command=" ".join(cmd),
                    exit_code=proc.returncode,
                    passed=counts["passed"],
                    failed=counts["failed"],
                    errors=counts["errors"],
                    skipped=counts["skipped"],
                    summary=summary,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                return TestRunResult(
                    status="ERROR",
                    command=" ".join(cmd),
                    summary=f"Pytest execution failed: {exc}",
                )


def format_test_gen_report(report: TestGenerationReport) -> str:
    total_tests = sum(f.test_count for f in report.generated_files)
    lines: List[str] = [
        "============================================================",
        f"WORKEE TEST GENERATION REPORT: {report.repo_name}",
        "============================================================",
        f"Project Root:    {report.project_root}",
        f"Generated Files: {len(report.generated_files)} ({total_tests} test case(s))",
        f"Written To Disk: {report.written_to_disk}" + (f" ({report.output_dir})" if report.output_dir else " (preview/sandbox only)"),
        f"Test Execution:  {report.execution.status} — {report.execution.summary}",
    ]
    if report.generated_files:
        lines.append("")
        lines.append("GENERATED TEST SUITES:")
        for gf in report.generated_files:
            lines.append(
                f"  - {gf.test_file_name} ({gf.test_count} tests) -> {gf.target_source_path}"
            )
    if report.warnings:
        lines.append("")
        lines.append("WARNINGS:")
        for w in report.warnings:
            lines.append(f"  - {w}")
    lines.append("============================================================")
    return "\n".join(lines)
