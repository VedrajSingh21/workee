from __future__ import annotations

import json
from pathlib import Path

import pytest

from task_factory.agent.providers import (
    OllamaProvider,
    OpenAIProvider,
    OpenRouterProvider,
    ProviderError,
    get_provider,
)
from task_factory.cli import main
from task_factory.git import run_git
from task_factory.intelligence import (
    AgentTeamOrchestrator,
    PRReviewEngine,
    resolve_quality_provider,
)


def test_multi_model_providers_and_setup(monkeypatch, tmp_path: Path) -> None:
    cred_file = tmp_path / "creds.json"
    monkeypatch.setenv("WORKEE_CREDENTIALS_FILE", str(cred_file))
    for var in ("GITHUB_TOKEN", "GEMINI_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "OLLAMA_MODEL"):
        monkeypatch.delenv(var, raising=False)

    with pytest.raises(ProviderError):
        get_provider("openai")
    with pytest.raises(ProviderError):
        get_provider("openrouter")

    ollama = get_provider("ollama")
    assert isinstance(ollama, OllamaProvider)
    assert ollama.endpoint_url.endswith("/v1/chat/completions")

    assert main(["setup", "--backend", "openai", "--token", "sk-proj-test-123"]) == 0
    assert resolve_quality_provider(None) == "openai"
    assert isinstance(get_provider("openai"), OpenAIProvider)

    assert main(["setup", "--clear"]) == 0
    assert main(["setup", "--backend", "openrouter", "--token", "sk-or-test-456"]) == 0
    assert resolve_quality_provider(None) == "openrouter"
    assert isinstance(get_provider("openrouter"), OpenRouterProvider)

    assert main(["setup", "--clear"]) == 0
    assert main(["setup", "--backend", "ollama", "--token", "qwen2.5-coder"]) == 0
    assert resolve_quality_provider(None) == "ollama"


def test_multi_agent_workee_team_cli_and_orchestrator(tmp_path: Path, capsys) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "team-app"\nversion = "0.1.0"\n', encoding="utf-8")
    (tmp_path / "app.py").write_text(
        "def risky(x):\n"
        "    try:\n"
        "        return eval(x)\n"
        "    except Exception:\n"
        "        return None\n",
        encoding="utf-8",
    )

    report = AgentTeamOrchestrator().run(tmp_path, provider_name="mock", run_tests=False)
    assert len(report.agent_reports) == 4
    assert [r.agent_name for r in report.agent_reports] == [
        "Architect Agent",
        "Security & Quality Agent",
        "Test Engineer Agent",
        "Product & Gap Agent",
    ]
    assert report.prioritized_action_plan

    rc = main(["team", str(tmp_path), "--provider", "mock", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["repo_name"] == "team-app"
    assert len(payload["agent_reports"]) == 4


def test_pr_review_scopes_to_git_diff_and_enforces_fail_on(tmp_path: Path, capsys) -> None:
    repo = tmp_path / "pr_repo"
    repo.mkdir()
    run_git(["init", "-b", "main"], cwd=repo)
    run_git(["config", "user.email", "dev@example.com"], cwd=repo)
    run_git(["config", "user.name", "Dev"], cwd=repo)

    # Pre-existing issue on main should NOT be flagged in a PR touching a different file
    (repo / "old_bad.py").write_text("def legacy():\n    return eval('1')\n", encoding="utf-8")
    run_git(["add", "old_bad.py"], cwd=repo)
    run_git(["commit", "-m", "chore: initial"], cwd=repo)

    run_git(["checkout", "-b", "feat/new-change"], cwd=repo)
    (repo / "new_bad.py").write_text("def unsafe():\n    return eval('2')\n", encoding="utf-8")
    run_git(["add", "new_bad.py"], cwd=repo)
    run_git(["commit", "-m", "feat: add new_bad"], cwd=repo)

    report = PRReviewEngine().review(repo, base_ref="main", head_ref="HEAD", fail_on_severity="CRITICAL")
    assert report.changed_files == ["new_bad.py"]
    assert report.verdict == "REQUEST_CHANGES"
    assert report.should_fail is True
    assert all(f.file_path == "new_bad.py" for f in report.findings)

    rc = main(["pr-review", str(repo), "--base-ref", "main", "--fail-on", "CRITICAL", "--provider", "mock"])
    out = capsys.readouterr().out
    assert rc == 1
    assert "Workee AI CTO PR Review" in out
    assert "new_bad.py" in out
