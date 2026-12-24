"""Regression gates for the default, no-key Workee product."""
from __future__ import annotations

import json
from pathlib import Path
import tomllib

import pytest

from task_factory.agent.actions import ActionRegistry
from task_factory.agent.agent import AgentSession
from task_factory.agent.local_core_provider import WorkeeCoreProvider
from task_factory.agent.providers import ChatMessage, ProviderError, get_provider
from task_factory.cli import main
from task_factory.config import TaskFactoryConfig
from task_factory.intelligence import LocalTestGenerator, ProjectScanner, TaskPackageBuilder
from task_factory.intelligence.llm_reviewer import select_cli_provider


def _project(root: Path) -> None:
    (root / "calc.py").write_text("import os\n\ndef add(a: int, b: int):\n    return a+b\n", encoding="utf-8")


def test_default_cli_and_specialists_never_use_ambient_keys(tmp_path, monkeypatch, capsys):
    _project(tmp_path)
    monkeypatch.chdir(tmp_path)
    for name in ("WORKEE_PROVIDER", "REPOMIND_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    for name in ("GITHUB_TOKEN", "GEMINI_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.setenv(name, "dummy-key-not-for-network")
    assert select_cli_provider() == "mock"
    assert select_cli_provider(default="workee-core") == "workee-core"
    assert select_cli_provider("gemini") == "gemini"

    # If a static specialist accidentally tries remote inference, fail rather
    # than allowing a network request or silently masking the problem.
    def forbidden(*args, **kwargs):
        raise AssertionError("Default local specialist tried LLM inference")

    monkeypatch.setattr("task_factory.intelligence.llm_reviewer.LLMCodeQualityReviewer.review", forbidden)
    assert main(["quality", ".", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["llm_review_status"].startswith("SKIPPED_OFFLINE")
    assert main(["cto", ".", "--prompt", "quality ."]) == 0
    output = capsys.readouterr().out
    assert "[CTO Brief]" in output
    assert "Workee Core · completed" in output
    assert "SKIPPED_OFFLINE" in output
    assert main(["chat", "--prompt", "scan ."]) == 0
    assert "WORKEE PROJECT SCAN" in capsys.readouterr().out


def test_exact_cto_aliases_and_remote_url_are_read_only(tmp_path):
    _project(tmp_path)
    provider = WorkeeCoreProvider()
    registry = ActionRegistry(config=TaskFactoryConfig(workspace_root=tmp_path), project_root=tmp_path)
    tools = registry.get_tool_definitions()
    for command, action in (("scan .", "scan_project"), ("quality .", "quality_check"),
                            ("team audit", "team_audit"), ("plan improvements", "plan_improvement"),
                            ("test plan", "generate_local_tests")):
        response = provider.generate_chat_response([ChatMessage(role="user", content=command)], tools)
        assert response.tool_calls[0].action_name == action
    remote = provider.generate_chat_response(
        [ChatMessage(role="user", content="https://github.com/pallets/click")], tools
    )
    assert remote.tool_calls[0].action_name == "team_audit"
    session = AgentSession(provider=provider, registry=registry)
    assert "Plan:" in session.send_user_message("plan improvements")
    assert "import os" in (tmp_path / "calc.py").read_text(encoding="utf-8")


def test_manual_package_does_not_contain_passing_placeholder(tmp_path):
    target = tmp_path / "empty"
    target.mkdir()
    result = TaskPackageBuilder().build(str(target), tmp_path / "packages")
    package = Path(result.package_dir)
    assert result.solution_status == "MANUAL_REQUIRED"
    assert result.test_status == "MANUAL_REQUIRED"
    assert "exit 2" in (package / "solution/solve.sh").read_text(encoding="utf-8")
    assert not list((package / "tests").glob("*.py"))
    assert (package / "tests/README.md").is_file()
    assert not (package / "environment/Dockerfile").exists()
    metadata = tomllib.loads((package / "task.toml").read_text(encoding="utf-8"))
    assert metadata["target"] == str(target)
    assert metadata["solution_status"] == "MANUAL_REQUIRED"
    with pytest.raises(FileExistsError):
        TaskPackageBuilder().build(str(target), tmp_path / "packages")


def test_generated_smoke_is_not_tautology(tmp_path):
    _project(tmp_path)
    tests = LocalTestGenerator().generate(tmp_path, ProjectScanner().scan(tmp_path))
    generated = tests.generated_files[0].content
    assert "assert result is not None or result is None" not in generated
    assert "Sample-call smoke only" in generated


def test_js_written_scaffold_imports_actual_module(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "package.json").write_text('{"name":"sample","type":"module"}', encoding="utf-8")
    (tmp_path / "src" / "math.js").write_text("export function add(a, b) { return a+b; }\n", encoding="utf-8")
    output = tmp_path / "a" / "b" / "c"
    result = LocalTestGenerator().generate(tmp_path, ProjectScanner().scan(tmp_path),
                                             output_dir=output, write_files=True, run_tests=True)
    assert result.execution.status == "SKIPPED"
    contents = (output / result.generated_files[0].test_file_name).read_text(encoding="utf-8")
    assert "../../../src/math.js" in contents
    assert "undefined/edge inputs" not in contents
    assert "export contract scaffolds" in " ".join(result.warnings)


def test_optional_credentials_without_home_fail_closed(monkeypatch, tmp_path):
    from task_factory.intelligence.credentials import load_saved_credentials

    def missing_home():
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", staticmethod(missing_home))
    monkeypatch.delenv("WORKEE_CREDENTIALS_FILE", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert load_saved_credentials() == {}
    with pytest.raises(ProviderError, match="API key"):
        get_provider("gemini")

    # Explicit, user-selected credentials are still supported without HOME.
    override = tmp_path / "credentials.json"
    override.write_text('{"ollama_model":"local-test-model"}', encoding="utf-8")
    monkeypatch.setenv("WORKEE_CREDENTIALS_FILE", str(override))
    assert load_saved_credentials() == {"ollama_model": "local-test-model"}
    override.write_bytes(b"\xff\xfe")
    assert load_saved_credentials() == {}
