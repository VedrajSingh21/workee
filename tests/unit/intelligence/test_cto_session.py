from __future__ import annotations

from io import StringIO
from pathlib import Path
from unittest.mock import patch

from task_factory.agent.actions import ActionRegistry, ActionResult
from task_factory.agent.agent import AgentSession
from task_factory.agent.providers import MockProvider
from task_factory.cli import main


def _make_sample_project(root: Path) -> None:
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(
        '[project]\nname = "sample-cto-app"\nversion = "0.1.0"\n'
        'dependencies = ["fastapi>=0.110.0"]\n',
        encoding="utf-8",
    )
    (root / "src" / "app.py").write_text(
        "def run_task():\n"
        "    try:\n"
        "        return 1 / 0\n"
        "    except Exception:\n"
        "        pass\n",
        encoding="utf-8",
    )


def test_agent_session_caches_github_target_and_answers_cto_followups() -> None:
    provider = MockProvider()
    session = AgentSession(provider=provider, registry=ActionRegistry())

    fake_audit_calls = 0

    def fake_quality_check(target: str):
        nonlocal fake_audit_calls
        fake_audit_calls += 1
        return ActionResult(
            action_name="quality_check",
            success=True,
            summary=f"Quality audit complete for {target}",
            data={
                "target": target,
                "source_type": "github",
                "summary_counts": {
                    "CRITICAL": 0,
                    "HIGH": 1,
                    "MEDIUM": 0,
                    "LOW": 0,
                    "UNUSUAL_FILES": 0,
                },
                "findings": [
                    {
                        "severity": "HIGH",
                        "title": "Broad except Exception: pass",
                        "file_path": "src/app.py",
                        "line_start": 4,
                        "recommendation": "Catch specific exceptions and log errors.",
                    }
                ],
                "unusual_files": [],
            },
        )

    with patch(
        "task_factory.agent.actions.ActionRegistry.execute_action",
        side_effect=lambda name, params: fake_quality_check(params["target"])
        if name == "quality_check"
        else ActionResult(
            action_name="simulate_audience",
            success=True,
            summary="[SIMULATED] Audience evaluation complete.",
            data={
                "target": params.get("target", ""),
                "personas": [{"name": "Junior Dev", "feedback": "[SIMULATED] Clearer error logs needed."}],
            },
        )
        if name == "simulate_audience"
        else ActionResult(
            action_name=name,
            success=False,
            summary=f"unexpected tool {name}",
            data={},
        ),
    ):
        first_reply = session.send_user_message(
            "analyze https://github.com/octocat/Hello-World"
        )
        assert fake_audit_calls == 1
        assert "Hello-World" in first_reply
        assert session.active_target_label == "https://github.com/octocat/Hello-World"
        assert "quality_check" in session.active_target_context

        fix_reply = session.send_user_message("what should I fix first?")
        arch_reply = session.send_user_message("explain its architecture")
        gap_reply = session.send_user_message("what are its gaps?")
        aud_reply = session.send_user_message("simulate users")

    # Follow-up questions must use cached context without re-cloning
    assert fake_audit_calls == 1
    assert "Broad except Exception: pass" in fix_reply
    assert "https://github.com/octocat/Hello-World" in arch_reply
    assert "https://github.com/octocat/Hello-World" in gap_reply
    assert "[SIMULATED]" in aud_reply or "Simulated" in aud_reply


def test_active_target_context_injected_into_system_instruction() -> None:
    session = AgentSession(provider=MockProvider(), registry=ActionRegistry())
    session.set_active_target_context(
        "https://github.com/example/demo",
        "explain_project",
        {
            "purpose": {"status": "CONFIRMED", "statement": "FastAPI demo service"},
        },
    )
    assert "### Active Target Context (https://github.com/example/demo)" in session.messages[0].content
    assert "FastAPI demo service" in session.messages[0].content


def test_cli_cto_preloads_local_project_and_answers_followup(tmp_path: Path) -> None:
    _make_sample_project(tmp_path)
    fake_stdin = StringIO("what should I fix first?\nexit\n")
    fake_stdout = StringIO()

    with patch("sys.stdin", fake_stdin), patch("sys.stdout", fake_stdout):
        rc = main(["cto", str(tmp_path), "--provider", "mock"])

    output = fake_stdout.getvalue()
    assert rc == 0
    assert "[CTO Brief]" in output
    assert "Python" in output
    assert "Priority Fixes" in output or "Quality" in output
