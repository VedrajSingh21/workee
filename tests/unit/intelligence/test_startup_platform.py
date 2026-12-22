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



def test_team_github_url_uses_mocked_sandbox(tmp_path: Path, monkeypatch) -> None:
    from contextlib import contextmanager

    from task_factory.intelligence import team as team_module

    repo_dir = tmp_path / "demo"
    repo_dir.mkdir()
    (repo_dir / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (repo_dir / "README.md").write_text("# Demo\n", encoding="utf-8")
    calls: list[str] = []
    exited: list[bool] = []

    @contextmanager
    def fake_clone(url: str):
        calls.append(url)
        try:
            yield repo_dir, "octo", "demo"
        finally:
            exited.append(True)

    monkeypatch.setattr(team_module, "clone_github_sandbox", fake_clone)
    url = "https://github.com/octo/demo"
    report = AgentTeamOrchestrator().run(url, include_audience=False)

    assert calls == [url]
    assert exited == [True]
    assert report.source_type == "github"
    assert report.target == url
    assert report.repo_name == "demo"
    assert [r.agent_name for r in report.agent_reports] == [
        "Architect Agent",
        "Security & Quality Agent",
        "Test Engineer Agent",
        "Product & Gap Agent",
    ]


@pytest.mark.parametrize(
    "url",
    ["git@github.com:octo/demo.git", "https://github.com/octo/demo.git"],
)
def test_team_github_url_forms_route_to_sandbox(url: str, tmp_path: Path, monkeypatch) -> None:
    from contextlib import contextmanager

    from task_factory.intelligence import team as team_module

    calls: list[str] = []

    @contextmanager
    def fake_clone(target: str):
        calls.append(target)
        yield tmp_path, "octo", "demo"

    monkeypatch.setattr(team_module, "clone_github_sandbox", fake_clone)
    orchestrator = AgentTeamOrchestrator()
    seen: dict[str, object] = {}

    def fake_run_on_root(**kwargs):
        seen.update(kwargs)
        return "report"

    monkeypatch.setattr(orchestrator, "_run_on_root", fake_run_on_root)
    assert orchestrator.run(url, include_audience=False) == "report"
    assert calls == [url]
    assert seen["repo_dir"] == tmp_path
    assert seen["source_type"] == "github"
    assert seen["target"] == url


def test_team_github_clone_failure_propagates(monkeypatch) -> None:
    from task_factory.intelligence import team as team_module

    def failing_clone(url: str):
        raise ValueError(f"cannot clone {url}")

    monkeypatch.setattr(team_module, "clone_github_sandbox", failing_clone)
    orchestrator = AgentTeamOrchestrator()
    monkeypatch.setattr(
        orchestrator,
        "_run_on_root",
        lambda **kwargs: pytest.fail("_run_on_root must not run when cloning fails"),
    )
    with pytest.raises(ValueError, match="cannot clone"):
        orchestrator.run("https://github.com/octo/missing", include_audience=False)
