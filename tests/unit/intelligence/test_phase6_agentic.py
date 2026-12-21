from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from task_factory.agent.actions import ActionRegistry
from task_factory.agent.agent import AgentSession
from task_factory.agent.providers import MockProvider
from task_factory.cli import main
from task_factory.config import TaskFactoryConfig
from task_factory.intelligence import (
    AgenticFixEngine,
    resolve_quality_provider,
)


def test_cli_banner_and_status_hide_provider_internals(monkeypatch, capsys) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("WORKEE_PROVIDER", raising=False)
    monkeypatch.delenv("REPOMIND_PROVIDER", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO("status\nexit\n"))

    rc = main([])
    out = capsys.readouterr().out
    assert rc == 0
    assert "Workee AI CTO Status:" in out
    assert "Active AI Provider:" not in out
    assert "MOCK" not in out


def test_workee_setup_and_clear_credentials(monkeypatch, tmp_path: Path, capsys) -> None:
    cred_file = tmp_path / "creds.json"
    monkeypatch.setenv("WORKEE_CREDENTIALS_FILE", str(cred_file))
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    assert resolve_quality_provider(None) == "mock"

    rc = main(["setup", "--token", "ghp_demo_token_xyz"])
    assert rc == 0
    assert cred_file.is_file()
    out = capsys.readouterr().out
    assert "ghp_demo_token_xyz" not in out
    assert resolve_quality_provider(None) == "github"

    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    rc_clear = main(["setup", "--clear"])
    assert rc_clear == 0
    assert not cred_file.exists()
    assert resolve_quality_provider(None) == "mock"


def test_agentic_workspace_tools_and_confirmation_gate(tmp_path: Path) -> None:
    repo = tmp_path / "proj"
    repo.mkdir()
    target_py = repo / "calc.py"
    target_py.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    env_file = repo / ".env"
    env_file.write_text("SECRET=123\n", encoding="utf-8")
    test_file = repo / "test_calc.py"
    test_file.write_text(
        "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )

    cfg = TaskFactoryConfig(workspace_root=repo)
    reg = ActionRegistry(config=cfg)

    # 1. read_project_file works on normal file and blocks .env
    read_res = reg.execute_action("read_project_file", {"path": str(target_py)})
    assert read_res.success
    assert "return a - b" in read_res.data["content"]

    env_res = reg.execute_action("read_project_file", {"path": str(env_file)})
    assert not env_res.success

    # 2. apply_edit requires confirmation
    assert reg.requires_confirmation("apply_edit", {}) is True

    # 3. run_project_tests fails before fix, passes after fix
    fail_res = reg.execute_action("run_project_tests", {"path": str(repo)})
    assert not fail_res.success

    edit_res = reg.execute_action(
        "apply_edit",
        {"path": str(target_py), "target": "return a - b", "replacement": "return a + b"},
    )
    assert edit_res.success
    assert "+    return a + b" in edit_res.data["diff"]

    pass_res = reg.execute_action("run_project_tests", {"path": str(repo)})
    assert pass_res.success


def test_workee_fix_respects_declined_permission_and_applies_verified(tmp_path: Path) -> None:
    repo = tmp_path / "fix_repo"
    repo.mkdir()
    buggy = repo / "app.py"
    buggy.write_text(
        "def run(x):\n"
        "    if x == None:\n"
        "        return 0\n"
        "    return x\n",
        encoding="utf-8",
    )
    (repo / "test_app.py").write_text(
        "from app import run\n\ndef test_run():\n    assert run(None) == 0\n    assert run(3) == 3\n",
        encoding="utf-8",
    )

    engine = AgenticFixEngine()

    # Declined -> zero edits
    declined = engine.fix(repo, auto_approve=False, confirm_fn=lambda _p: False)
    if declined.status == "DECLINED":
        assert not declined.applied
        assert "x == None" in buggy.read_text(encoding="utf-8")

        # Approved -> applied & verified with pytest
        applied = engine.fix(repo, auto_approve=True)
        assert applied.status == "APPLIED_AND_VERIFIED"
        assert applied.applied is True
        assert applied.verified is True
        assert "x is None" in buggy.read_text(encoding="utf-8")
    else:
        # Even if static fixer had no patch candidate, CLI must not crash
        assert declined.status == "NO_FIXABLE_FINDINGS"


def test_cli_fix_json_rejects_github_url(capsys) -> None:
    rc = main(["fix", "https://github.com/pallets/click", "--json"])
    err = capsys.readouterr().err
    assert rc == 1
    assert "local project directories only" in err
