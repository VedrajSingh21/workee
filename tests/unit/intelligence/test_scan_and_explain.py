"""
Comprehensive unit and CLI tests for `workee scan` and `workee explain`
(`task_factory.intelligence`).
"""

from __future__ import annotations

import json
from pathlib import Path

from task_factory.cli import main
from task_factory.git import run_git
from task_factory.intelligence import ProjectExplainer, ProjectScanner


def _make_sample_python_project(root: Path, *, with_git: bool = True) -> Path:
    (root / "src" / "myapp").mkdir(parents=True)
    (root / "tests").mkdir(parents=True)
    (root / "docs").mkdir(parents=True)

    (root / "pyproject.toml").write_text(
        '[project]\n'
        'name = "myapp"\n'
        'version = "1.2.3"\n'
        'description = "A sample CLI tool for data formatting."\n'
        'requires-python = ">=3.12"\n'
        'dependencies = ["click>=8.1.0", "pydantic>=2.0"]\n\n'
        '[project.optional-dependencies]\n'
        'dev = ["pytest>=8.0.0"]\n\n'
        '[project.scripts]\n'
        'myapp = "myapp.cli:run"\n',
        encoding="utf-8",
    )
    (root / "README.md").write_text(
        "# MyApp\n\nMyApp formats structured JSON and CSV files from the command line.\n",
        encoding="utf-8",
    )
    (root / "src" / "myapp" / "__init__.py").write_text('"""MyApp package."""\n', encoding="utf-8")
    (root / "src" / "myapp" / "core.py").write_text(
        "class Formatter:\n"
        "    def format_text(self, text: str) -> str:\n"
        "        return text.strip()\n",
        encoding="utf-8",
    )
    (root / "src" / "myapp" / "cli.py").write_text(
        "from myapp.core import Formatter\n\n"
        "def run() -> int:\n"
        "    return 0\n\n"
        'if __name__ == "__main__":\n'
        "    raise SystemExit(run())\n",
        encoding="utf-8",
    )
    (root / "tests" / "test_core.py").write_text(
        "from myapp.core import Formatter\n\n"
        "def test_fmt():\n"
        "    assert Formatter().format_text(' hi ') == 'hi'\n",
        encoding="utf-8",
    )
    (root / "docs" / "guide.md").write_text("# Guide\n", encoding="utf-8")

    if with_git:
        run_git(["init", "-b", "main"], cwd=root)
        run_git(["config", "user.email", "dev@example.com"], cwd=root)
        run_git(["config", "user.name", "Dev"], cwd=root)
        run_git(["add", "."], cwd=root)
        run_git(["commit", "-m", "initial commit"], cwd=root)

    return root


def test_scan_valid_python_project(tmp_path: Path):
    proj = _make_sample_python_project(tmp_path)
    report = ProjectScanner().scan(proj)

    assert report.repo_name == "myapp"
    assert report.metadata.version == "1.2.3"
    assert report.metadata.requires_python == ">=3.12"
    assert report.git.is_git is True
    assert report.git.active_branch == "main"
    assert report.git.is_clean is True
    assert "pip" in report.technologies.package_managers
    assert "pyproject.toml" in report.technologies.dependency_manifests
    assert "pytest" in report.technologies.test_frameworks

    py_lang = next(l for l in report.technologies.languages if l.language == "Python")
    assert py_lang.ast_supported is True
    assert py_lang.file_count == 4

    ep_names = {ep.name for ep in report.entry_points}
    assert "myapp" in ep_names
    assert "cli" in ep_names

    dep_names = {d.name for d in report.technologies.frameworks_and_libraries}
    assert {"click", "pydantic", "pytest"}.issubset(dep_names)
    assert "src" in report.structure.source_directories
    assert "tests" in report.structure.test_directories


def test_scan_python_main_guard_requires_equality(tmp_path: Path):
    (tmp_path / "cli.py").write_text('if __name__ == "__main__":\n    pass\n', encoding="utf-8")
    (tmp_path / "library.py").write_text('if __name__ != "__main__":\n    pass\n', encoding="utf-8")

    report = ProjectScanner().scan(tmp_path)

    assert {ep.target for ep in report.entry_points if ep.kind == "python_main"} == {"cli.py"}
    assert {mod.rel_path: mod.has_main_guard for mod in report.modules} == {"cli.py": True, "library.py": False}


def test_scan_empty_project(tmp_path: Path):
    report = ProjectScanner().scan(tmp_path)
    assert report.structure.total_files_scanned == 0
    assert report.technologies.languages == []
    assert any("no scannable files" in w.lower() for w in report.warnings)

    explanation = ProjectExplainer().explain(report)
    assert explanation.purpose.status == "UNKNOWN"


def test_scan_rust_project_reports_structural_ast(tmp_path: Path):
    (tmp_path / "Cargo.toml").write_text('[package]\nname = "rust-svc"\nversion = "0.1.0"\n', encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.rs").write_text("fn main() {}\n", encoding="utf-8")

    report = ProjectScanner().scan(tmp_path)
    assert report.repo_name == "rust-svc"
    assert "cargo" in report.technologies.package_managers
    rust_lang = next(lang for lang in report.technologies.languages if lang.language == "Rust")
    assert rust_lang.ast_supported is True
    assert not any("Rust AST analysis (not implemented" in u for u in report.technologies.unknown_or_unsupported)
    assert any(m.language == "Rust" and m.functions == ["main"] for m in report.modules)


def test_scan_mixed_language_repository(tmp_path: Path):
    (tmp_path / "package.json").write_text(
        json.dumps({"name": "web-app", "version": "0.5.0", "dependencies": {"react": "^19.0.0"}, "devDependencies": {"vitest": "^2.0.0"}}),
        encoding="utf-8",
    )
    (tmp_path / "requirements.txt").write_text("fastapi>=0.115.0\n", encoding="utf-8")
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "api.py").write_text("def health() -> dict:\n    return {'ok': True}\n", encoding="utf-8")
    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "App.tsx").write_text("export function App() { return null; }\n", encoding="utf-8")

    report = ProjectScanner().scan(tmp_path)
    langs = {l.language: l for l in report.technologies.languages}
    assert langs["Python"].ast_supported is True
    assert langs["TypeScript"].ast_supported is True
    ts_mod = next(m for m in report.modules if m.language == "TypeScript")
    assert "App" in ts_mod.functions
    assert "npm" in report.technologies.package_managers
    assert "pip" in report.technologies.package_managers
    assert "vitest" in report.technologies.test_frameworks


def test_scan_missing_manifests_and_inferred_explanation(tmp_path: Path):
    (tmp_path / "app.py").write_text("def compute(x: int) -> int:\n    return x * 2\n", encoding="utf-8")

    report = ProjectScanner().scan(tmp_path)
    assert any("No dependency manifest found" in u for u in report.technologies.unknown_or_unsupported)

    explanation = ProjectExplainer().explain(report)
    assert explanation.purpose.status == "INFERRED"
    assert "compute" in explanation.purpose.statement


def test_scan_malformed_manifests_handled_gracefully(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text("[project\nbroken = true", encoding="utf-8")
    (tmp_path / "package.json").write_text("{bad json", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("===invalid===\npytest>=8.0\n", encoding="utf-8")

    report = ProjectScanner().scan(tmp_path)
    assert any("Malformed TOML" in w for w in report.warnings)
    assert any("Malformed JSON" in w for w in report.warnings)
    assert any("Unparsed requirement line" in w for w in report.warnings)
    assert any(d.name == "pytest" for d in report.technologies.frameworks_and_libraries)


def test_scan_large_directory_truncation_and_ignored_dirs(tmp_path: Path):
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / "index.js").write_text("module.exports = {};\n", encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "x.pyc").write_bytes(b"00")
    for idx in range(10):
        (tmp_path / f"mod_{idx}.py").write_text(f"X = {idx}\n", encoding="utf-8")

    report = ProjectScanner(max_files=4, max_depth=5).scan(tmp_path)
    assert report.structure.truncated is True
    assert report.structure.total_files_scanned <= 4
    assert "node_modules" in report.structure.ignored_directories_skipped
    assert "__pycache__" in report.structure.ignored_directories_skipped
    assert any("traversal limits" in w.lower() for w in report.warnings)


def test_scan_skips_symlinks_and_secrets(tmp_path: Path, monkeypatch):
    (tmp_path / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (tmp_path / ".env").write_text("API_KEY=super-secret-value-12345\n", encoding="utf-8")
    (tmp_path / "credentials.json").write_text('{"token": "secret"}\n', encoding="utf-8")

    # Simulate a symlink without requiring elevated Windows symlink privileges
    link_file = tmp_path / "external_link.py"
    link_file.write_text("x = 1\n", encoding="utf-8")
    orig_is_symlink = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda self: True if self.name == "external_link.py" else orig_is_symlink(self))

    report = ProjectScanner().scan(tmp_path)
    serialized = json.dumps(report.to_dict())
    assert "super-secret-value-12345" not in serialized
    assert report.structure.symlinks_skipped >= 1
    assert ".env" in report.structure.sensitive_files_redacted
    assert "credentials.json" in report.structure.sensitive_files_redacted


def test_scan_handles_permission_errors_safely(tmp_path: Path, monkeypatch):
    (tmp_path / "ok.py").write_text("x = 1\n", encoding="utf-8")
    blocked = tmp_path / "blocked.py"
    blocked.write_text("y = 2\n", encoding="utf-8")

    orig_stat = Path.stat

    def _guarded_stat(self, *args, **kwargs):
        if self.name == "blocked.py":
            raise PermissionError("Access denied")
        return orig_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", _guarded_stat)

    report = ProjectScanner().scan(tmp_path)
    assert report.structure.permission_errors >= 1
    assert any("permission/access error" in w.lower() for w in report.warnings)
    assert any(m.rel_path == "ok.py" for m in report.modules)


def test_explain_accuracy_and_read_only_guarantee(tmp_path: Path):
    proj = _make_sample_python_project(tmp_path, with_git=True)
    scan_report = ProjectScanner().scan(proj)
    explanation = ProjectExplainer().explain(scan_report)

    assert explanation.purpose.status == "CONFIRMED"
    assert "JSON and CSV" in explanation.purpose.statement
    assert explanation.architecture_overview.status == "CONFIRMED"
    assert any(c.path == "src/myapp" for c in explanation.major_components)
    assert explanation.likely_execution_flow.status == "INFERRED"
    assert "myapp.cli" in explanation.likely_execution_flow.statement
    assert explanation.testing_structure.status == "CONFIRMED"
    assert "1 test file(s)" in explanation.testing_structure.statement

    # Verify scanned project was not modified
    status_proc = run_git(["status", "--porcelain"], cwd=proj)
    assert status_proc.stdout.strip() == ""


def test_cli_scan_and_explain_success_and_failures(tmp_path: Path, capsys):
    proj = _make_sample_python_project(tmp_path, with_git=False)

    assert main(["scan", str(proj)]) == 0
    out_scan = capsys.readouterr().out
    assert "WORKEE PROJECT SCAN: myapp" in out_scan
    assert "Python: 4 file(s)" in out_scan

    assert main(["scan", str(proj), "--json"]) == 0
    scan_json = json.loads(capsys.readouterr().out)
    assert scan_json["repo_name"] == "myapp"

    assert main(["explain", str(proj)]) == 0
    out_explain = capsys.readouterr().out
    assert "WORKEE PROJECT EXPLANATION: myapp" in out_explain
    assert "PURPOSE [CONFIRMED]" in out_explain

    assert main(["explain", str(proj), "--json"]) == 0
    explain_json = json.loads(capsys.readouterr().out)
    assert explain_json["purpose"]["status"] == "CONFIRMED"

    # Error cases: missing dir, file instead of dir, invalid bounds, null byte
    assert main(["scan", str(tmp_path / "does_not_exist")]) == 1
    assert "ERROR:" in capsys.readouterr().err

    file_target = proj / "README.md"
    assert main(["explain", str(file_target)]) == 1
    assert "ERROR:" in capsys.readouterr().err

    assert main(["scan", str(proj), "--max-files", "0"]) == 1
    assert "ERROR:" in capsys.readouterr().err

    assert main(["scan", "bad\x00path"]) == 1
    assert "ERROR:" in capsys.readouterr().err
