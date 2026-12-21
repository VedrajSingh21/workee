"""
Unit and CLI tests for `workee quality` (local + GitHub URL, report-only).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from task_factory.cli import main
from task_factory.git import run_git
from task_factory.intelligence import (
    CodeQualityAnalyzer,
    GitHubIngestError,
    ProjectScanner,
    clone_github_sandbox,
    validate_github_url,
)


def test_validate_github_url_accepts_https_and_rejects_unsafe():
    canon, owner, repo = validate_github_url("https://github.com/pallets/click")
    assert canon == "https://github.com/pallets/click.git"
    assert owner == "pallets"
    assert repo == "click"

    canon2, owner2, repo2 = validate_github_url("https://github.com/pallets/click.git/")
    assert canon2 == "https://github.com/pallets/click.git"
    assert (owner2, repo2) == ("pallets", "click")

    for bad in (
        "file:///C:/repo",
        "http://github.com/pallets/click",
        "ssh://git@github.com/pallets/click.git",
        "git@github.com:pallets/click.git",
        "ext::sh -c evil",
        "https://user:pass@github.com/pallets/click",
        "https://gitlab.com/pallets/click",
        "https://github.com/pallets/../secret",
        "",
    ):
        with pytest.raises(GitHubIngestError):
            validate_github_url(bad)


def test_clone_github_sandbox_strips_hooks_and_cleans_up(monkeypatch):
    captured = {}

    def _fake_clone(cmd, **kwargs):
        if len(cmd) >= 2 and cmd[0] == "git" and cmd[1] == "clone":
            dest = Path(cmd[-1])
            hooks = dest / ".git" / "hooks"
            hooks.mkdir(parents=True)
            (hooks / "post-checkout").write_text("#!/bin/sh\necho pwn\n", encoding="utf-8")
            (dest / "app.py").write_text("x = 1\n", encoding="utf-8")
            captured["cmd"] = cmd
            captured["env"] = kwargs["env"]
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr("task_factory.intelligence.github_ingest.shutil.which", lambda _: "git")
    monkeypatch.setattr("task_factory.intelligence.github_ingest.subprocess.run", _fake_clone)

    sandbox_path = None
    with clone_github_sandbox("https://github.com/example/demo") as (repo_dir, owner, repo):
        sandbox_path = repo_dir
        assert (owner, repo) == ("example", "demo")
        assert (repo_dir / "app.py").is_file()
        assert not (repo_dir / ".git" / "hooks").exists()
        assert captured["env"]["GIT_TERMINAL_PROMPT"] == "0"
        assert "--depth" in captured["cmd"]

    assert sandbox_path is not None
    assert not sandbox_path.exists()


def test_quality_detects_unusual_files_and_python_ast_issues(tmp_path: Path):
    (tmp_path / ".DS_Store").write_bytes(b"junk")
    (tmp_path / "debug.log").write_text("trace\n", encoding="utf-8")
    (tmp_path / "tool.exe").write_bytes(b"MZ\x00\x00")
    (tmp_path / ".env").write_text("SECRET_TOKEN=top-secret-999\n", encoding="utf-8")

    (tmp_path / "bad.py").write_text(
        "import os\n"
        "import subprocess\n\n"
        "def risky(items=[]):\n"
        "    try:\n"
        "        eval('1+1')\n"
        "        subprocess.run('ls', shell=True)\n"
        "    except:\n"
        "        pass\n"
        "    try:\n"
        "        return len(items)\n"
        "    except ValueError:\n"
        "        pass\n",
        encoding="utf-8",
    )
    (tmp_path / "broken.py").write_text("def broken(:\n", encoding="utf-8")

    run_git(["init", "-b", "main"], cwd=tmp_path)
    run_git(["config", "user.email", "dev@example.com"], cwd=tmp_path)
    run_git(["config", "user.name", "Dev"], cwd=tmp_path)
    run_git(["add", "bad.py", "broken.py"], cwd=tmp_path)
    run_git(["commit", "-m", "init"], cwd=tmp_path)

    scan = ProjectScanner().scan(tmp_path)
    report = CodeQualityAnalyzer().analyze(tmp_path, scan, provider_name="mock", run_tests=False)

    assert report.report_only_guaranteed is True
    assert report.test_execution.status == "NOT_RUN"
    assert "SKIPPED_OFFLINE" in report.llm_review_status

    serialized = json.dumps(report.to_dict())
    assert "top-secret-999" not in serialized

    unusual_cats = {u.path: u.category for u in report.unusual_files}
    assert unusual_cats[".DS_Store"] == "temp_or_os_junk"
    assert unusual_cats["debug.log"] == "temp_or_os_junk"
    assert unusual_cats["tool.exe"] == "binary"
    assert unusual_cats[".env"] == "sensitive_redacted"

    titles = " | ".join(f.title for f in report.findings)
    assert "syntax error" in titles.lower()
    assert "eval()" in titles
    assert "shell=True" in titles
    assert "Bare 'except:'" in titles
    assert "Swallowed exception" in titles
    assert "Mutable default argument" in titles
    assert "Unused import 'os'" in titles
    assert "No automated test files" in titles

    # Verify report-only: git working tree untouched
    status = run_git(["status", "--porcelain", "-uno"], cwd=tmp_path)
    assert status.stdout.strip() == ""


def test_quality_high_complexity_detection(tmp_path: Path):
    branches = "\n".join(f"    if x == {i}:\n        return {i}" for i in range(13))
    (tmp_path / "complex_mod.py").write_text(
        f"def mega(x: int) -> int:\n{branches}\n    return -1\n",
        encoding="utf-8",
    )
    scan = ProjectScanner().scan(tmp_path)
    report = CodeQualityAnalyzer().analyze(tmp_path, scan)
    assert any("High-complexity" in f.title for f in report.findings)


def test_quality_cli_local_github_and_safety_gates(tmp_path: Path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    (tmp_path / "app.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text(
        "from app import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )

    out_file = tmp_path / "reports" / "quality.json"
    code = main(["quality", str(tmp_path), "--json", "--run-tests", "--output", str(out_file)])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["report_only_guaranteed"] is True
    assert data["test_execution"]["status"] == "PASSED"
    assert out_file.is_file()

    # Remote GitHub URL + --run-tests without --yes must fail closed
    code_blocked = main(["quality", "https://github.com/example/demo", "--run-tests"])
    assert code_blocked == 1
    assert "--yes" in capsys.readouterr().err

    # Invalid URL fails cleanly
    code_bad_url = main(["quality", "file:///etc/passwd"])
    assert code_bad_url == 1
    assert "ERROR:" in capsys.readouterr().err

    # Mocked GitHub clone end-to-end
    def _fake_clone(cmd, **kwargs):
        if len(cmd) >= 2 and cmd[0] == "git" and cmd[1] == "clone":
            dest = Path(cmd[-1])
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "main.py").write_text("eval('1')\n", encoding="utf-8")
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr("task_factory.intelligence.github_ingest.shutil.which", lambda _: "git")
    monkeypatch.setattr("task_factory.intelligence.github_ingest.subprocess.run", _fake_clone)

    code_gh = main(["quality", "https://github.com/example/demo", "--json"])
    assert code_gh == 0
    gh_data = json.loads(capsys.readouterr().out)
    assert gh_data["source_type"] == "github"
    assert gh_data["summary_counts"]["CRITICAL"] >= 1


def test_quality_optional_gemini_review_mocked(tmp_path: Path, monkeypatch):
    (tmp_path / "svc.py").write_text("def f(x):\n    return x\n", encoding="utf-8")
    scan = ProjectScanner().scan(tmp_path)

    mock_provider = MagicMock()
    mock_provider.generate_chat_response.return_value = MagicMock(
        content=json.dumps([
            {
                "severity": "MEDIUM",
                "category": "edge_case",
                "file_path": "svc.py",
                "line_start": 1,
                "line_end": 2,
                "title": "Missing type validation on input x",
                "evidence": "f(x) returns x directly",
                "recommended_action": "Validate input type.",
            }
        ])
    )
    monkeypatch.setattr("task_factory.agent.providers.get_provider", lambda *a, **kw: mock_provider)

    report = CodeQualityAnalyzer().analyze(tmp_path, scan, provider_name="gemini", api_key="fake-key")
    assert "COMPLETED (1 inferred finding(s)" in report.llm_review_status
    assert any(f.status == "INFERRED" and "Missing type validation" in f.title for f in report.findings)


def test_agent_chat_analyzes_dropped_github_url(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from task_factory.agent.agent import AgentSession
    from task_factory.agent.actions import ActionRegistry
    from task_factory.agent.providers import MockProvider

    def _fake_clone(cmd, **kwargs):
        if len(cmd) >= 2 and cmd[0] == "git" and cmd[1] == "clone":
            dest = Path(cmd[-1])
            dest.mkdir(parents=True, exist_ok=True)
            (dest / "app.py").write_text("eval('1')\n", encoding="utf-8")
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr("task_factory.intelligence.github_ingest.shutil.which", lambda _: "git")
    monkeypatch.setattr("task_factory.intelligence.github_ingest.subprocess.run", _fake_clone)

    session = AgentSession(provider=MockProvider(), registry=ActionRegistry())
    reply = session.send_user_message("see my github repo and analyze completely https://github.com/example/demo")
    assert "WORKEE CODE QUALITY REPORT: demo" in reply
    assert "Report-Only:  True" in reply
    assert "eval()" in reply


def test_quality_lockfiles_not_flagged_and_js_ts_checks(tmp_path: Path):
    (tmp_path / "package.json").write_text(json.dumps({"name": "web", "version": "1.0.0"}), encoding="utf-8")
    (tmp_path / "package-lock.json").write_text("x" * 300_000, encoding="utf-8")
    (tmp_path / "app.js").write_text(
        "const el = document.getElementById('x');\n"
        "el.innerHTML = userInput;\n"
        "try { eval('1'); } catch (e) {}\n"
        "debugger;\n",
        encoding="utf-8",
    )

    scan = ProjectScanner().scan(tmp_path)
    report = CodeQualityAnalyzer().analyze(tmp_path, scan)

    assert not any(u.path == "package-lock.json" for u in report.unusual_files)
    titles = " | ".join(f.title for f in report.findings)
    assert "No 'test' script" in titles
    assert "innerHTML" in titles
    assert "eval / Function" in titles
    assert "empty catch block" in titles
    assert "debugger" in titles
    assert any(p.verification_status == "VERIFIED_FIX" and p.file_path == "app.js" for p in report.recommended_patches)


def test_quality_sandbox_patch_verifier_and_markdown_export(tmp_path: Path, capsys, monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    target_py = tmp_path / "sample.py"
    original_src = (
        "import unused_mod\n\n"
        "def run() -> int:\n"
        "    try:\n"
        "        return 1\n"
        "    except:\n"
        "        return 0\n"
    )
    target_py.write_text(original_src, encoding="utf-8")

    md_out = tmp_path / "quality.md"
    code = main(["quality", str(tmp_path), "--output", str(md_out)])
    assert code == 0
    out_text = capsys.readouterr().out
    assert "RECOMMENDED VERIFIED PATCHES" in out_text
    assert "VERIFIED_FIX" in out_text
    assert md_out.is_file()
    md_text = md_out.read_text(encoding="utf-8")
    assert "## Recommended Verified Patches" in md_text
    assert "```diff" in md_text
    # Ensure original file was NEVER modified
    assert target_py.read_text(encoding="utf-8") == original_src


def test_quality_llm_reviewer_multi_language_and_patch_synthesis(tmp_path: Path, monkeypatch):
    from task_factory.intelligence import resolve_quality_provider

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert resolve_quality_provider(None) == "mock"
    assert resolve_quality_provider("gemini") == "gemini"
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-123")
    assert resolve_quality_provider(None) == "gemini"
    assert resolve_quality_provider("mock") == "mock"

    js_file = tmp_path / "handler.js"
    js_file.write_text("function greet(user) {\n  return 'Hi ' + user.name;\n}\n", encoding="utf-8")
    scan = ProjectScanner().scan(tmp_path)

    mock_provider = MagicMock()
    mock_provider.generate_chat_response.return_value = MagicMock(
        content=json.dumps([
            {
                "severity": "HIGH",
                "category": "null_safety",
                "file_path": "handler.js",
                "line_start": 2,
                "line_end": 2,
                "title": "Possible TypeError if user is null/undefined",
                "evidence": "Accesses user.name without null check",
                "recommended_action": "Use optional chaining user?.name ?? 'Guest'.",
                "original_snippet": "return 'Hi ' + user.name;",
                "replacement_snippet": "return 'Hi ' + (user?.name ?? 'Guest');",
            }
        ])
    )
    monkeypatch.setattr("task_factory.agent.providers.get_provider", lambda *a, **kw: mock_provider)

    report = CodeQualityAnalyzer().analyze(tmp_path, scan, provider_name="gemini", api_key="test-key-123")
    assert "COMPLETED (1 inferred finding(s), 1 LLM patch(es))" == report.llm_review_status
    assert any(p.verification_status == "VERIFIED_FIX" and "optional chaining" in p.unified_diff or "user?.name" in p.unified_diff for p in report.recommended_patches)


def test_github_models_provider_and_copilot_alias(tmp_path: Path, monkeypatch):
    import io
    from task_factory.agent.providers import ChatMessage, GitHubModelsProvider, ProviderError, ToolDefinition, get_provider
    from task_factory.intelligence import resolve_quality_provider

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert resolve_quality_provider(None) == "mock"
    with pytest.raises(ProviderError):
        get_provider("copilot")

    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret_token_999")
    assert resolve_quality_provider(None) == "github"
    assert resolve_quality_provider("copilot") == "github"

    prov = get_provider("copilot")
    assert isinstance(prov, GitHubModelsProvider)

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *args):
            self.close()

    fake_payload = json.dumps({
        "choices": [{
            "message": {
                "content": None,
                "tool_calls": [{
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "quality_check", "arguments": '{"target": "."}'},
                }],
            }
        }],
        "usage": {"total_tokens": 42},
    }).encode("utf-8")

    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=60.0: _FakeResp(fake_payload))
    resp = prov.generate_chat_response(
        messages=[ChatMessage(role="user", content="check quality")],
        tools=[ToolDefinition(name="quality_check", description="check", parameters_schema={"type": "object", "properties": {}})],
    )
    assert len(resp.tool_calls) == 1
    assert resp.tool_calls[0].action_name == "quality_check"
    assert resp.tool_calls[0].arguments == {"target": "."}
    assert prov._redact("token=ghp_secret_token_999") == "token=[REDACTED]"
