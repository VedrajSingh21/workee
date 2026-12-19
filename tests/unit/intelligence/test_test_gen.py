"""
Unit and CLI tests for `workee test-gen` (`LocalTestGenerator`).
"""

from __future__ import annotations

import json
from pathlib import Path

from task_factory.cli import main
from task_factory.intelligence import LocalTestGenerator, ProjectScanner


def _make_python_pkg(root: Path) -> Path:
    (root / "src" / "calc").mkdir(parents=True)
    (root / "src" / "calc" / "__init__.py").write_text("", encoding="utf-8")
    (root / "src" / "calc" / "ops.py").write_text(
        "class Calculator:\n"
        "    def add(self, a: int, b: int) -> int:\n"
        "        return a + b\n\n"
        "def multiply(x: int, y: int) -> int:\n"
        "    return x * y\n\n"
        "def greet(name: str) -> str:\n"
        "    return f'Hello, {name}'\n",
        encoding="utf-8",
    )
    return root


def test_test_gen_preview_and_sandbox_execution(tmp_path: Path):
    proj = _make_python_pkg(tmp_path)
    scan = ProjectScanner().scan(proj)

    report = LocalTestGenerator().generate(proj, scan, write_files=False, run_tests=True)
    assert report.written_to_disk is False
    assert not (proj / "tests" / "generated").exists()
    assert len(report.generated_files) == 1

    gf = report.generated_files[0]
    assert gf.test_file_name == "test_generated_calc_ops.py"
    assert gf.test_count >= 7
    assert "multiply" in gf.functions_covered
    assert "Calculator" in gf.classes_covered
    assert report.execution.status == "PASSED", report.execution
    assert report.execution.passed >= 7
    assert report.execution.failed == 0


def test_test_gen_write_and_cli_execution(tmp_path: Path, capsys):
    proj = _make_python_pkg(tmp_path)
    out_dir = proj / "tests" / "auto"

    code = main(["test-gen", str(proj), "--output-dir", str(out_dir), "--write", "--run", "--json"])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["written_to_disk"] is True
    assert data["execution"]["status"] == "PASSED"
    assert (out_dir / "test_generated_calc_ops.py").is_file()


def test_test_gen_empty_project_and_invalid_args(tmp_path: Path, capsys):
    scan = ProjectScanner().scan(tmp_path)
    report = LocalTestGenerator().generate(tmp_path, scan, run_tests=True)
    assert report.generated_files == []
    assert report.execution.status == "SKIPPED"
    assert any("No eligible public Python modules" in w for w in report.warnings)

    assert main(["test-gen", str(tmp_path), "--max-targets", "0"]) == 1
    assert "ERROR:" in capsys.readouterr().err
