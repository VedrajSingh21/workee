from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from task_factory.agent.actions import ActionRegistry
from task_factory.agent.agent import AgentSession
from task_factory.agent.providers import MockProvider
from task_factory.cli import main
from task_factory.config import TaskFactoryConfig
from task_factory.intelligence.improve import CTOImprovementEngine, safe_path
from task_factory.intelligence.team import AgentTeamOrchestrator


def fixture(root: Path) -> Path:
    root.mkdir(exist_ok=True)
    (root / "pyproject.toml").write_text('[project]\nname = "cto-demo"\nversion = "0.1.0"\n')
    app = root / "calculator.py"
    app.write_text("import os\n\ndef add(a: int, b: int):\n    return a+b\n")
    return app


def snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_team_evidence_and_full_plan_read_only(tmp_path: Path):
    app = fixture(tmp_path)
    before = snapshot(tmp_path)
    report = CTOImprovementEngine().plan(tmp_path)
    assert snapshot(tmp_path) == before
    assert report.status == "PLAN_READY"
    assert report.team.cto_agent["agent_name"] == "AI CTO"
    assert set(report.team.evidence) == {"scan_project","explain_project","quality_check","generate_local_tests","gap_and_feature_analysis","simulate_audience"}
    assert len(report.team.agent_reports) == 4
    assert [c.path for c in report.changes] == [app.name,"tests/generated/test_generated_calculator.py","README.md"]
    assert report.team.evidence["generate_local_tests"]["execution"]["status"] == "NOT_RUN"
    assert report.plan_id == CTOImprovementEngine().plan(tmp_path).plan_id


def test_decline_stale_and_verified_apply(tmp_path: Path):
    app = fixture(tmp_path)
    engine = CTOImprovementEngine()
    report = engine.plan(tmp_path)
    original = app.read_bytes()
    assert engine.apply(tmp_path,report,confirm=lambda _:False).status == "DECLINED"
    assert app.read_bytes() == original
    app.write_text(app.read_text()+"# changed independently\n")
    changed = app.read_bytes()
    assert engine.apply(tmp_path,report,confirm=lambda _:True).status == "STALE_PLAN"
    assert app.read_bytes() == changed
    assert not (tmp_path/"README.md").exists()
    fresh = engine.plan(tmp_path)
    applied = engine.apply(tmp_path,fresh,confirm=lambda _:True)
    assert applied.status == "APPLIED_STATIC_ONLY"
    assert applied.tests == "NOT_RUN"
    assert "import os" not in app.read_text()
    assert (tmp_path/"README.md").is_file()
    assert (tmp_path/"tests/generated/test_generated_calculator.py").is_file()
    assert not engine.plan(tmp_path).changes


def test_test_failure_rolls_back_all_planned_files(tmp_path: Path):
    app = fixture(tmp_path)
    (tmp_path/"test_existing.py").write_text("def test_failure():\n    assert False\n")
    original = app.read_bytes()
    engine = CTOImprovementEngine()
    report = engine.plan(tmp_path)
    assert report.changes
    out = engine.apply(tmp_path,report,confirm=lambda _:True,run_tests=True)
    assert out.status == "ROLLED_BACK"
    assert out.tests == "FAILED"
    assert app.read_bytes() == original
    assert not (tmp_path/"README.md").exists()


def test_actual_test_success(tmp_path: Path):
    app = fixture(tmp_path)
    (tmp_path/"test_existing.py").write_text("from calculator import add\ndef test_add():\n    assert add(1,2)==3\n")
    engine=CTOImprovementEngine()
    result=engine.apply(tmp_path,engine.plan(tmp_path),confirm=lambda _:True,run_tests=True)
    assert result.status == "APPLIED_AND_TESTED"
    assert result.tests == "PASSED"
    assert "import os" not in app.read_text()


def test_remote_clone_once_and_no_execution(tmp_path: Path, monkeypatch):
    fixture(tmp_path)
    calls=[]
    @contextmanager
    def clone(url):
        calls.append(url)
        yield tmp_path,"owner","repo"
    monkeypatch.setattr("task_factory.intelligence.team.clone_github_sandbox",clone)
    url="https://github.com/owner/repo"
    before=snapshot(tmp_path)
    result=CTOImprovementEngine().plan(url)
    assert result.status=="REMOTE_READ_ONLY" and not result.changes
    assert calls==[url]
    assert snapshot(tmp_path)==before
    with pytest.raises(ValueError):
        CTOImprovementEngine().apply(url,result,confirm=lambda _:True)
    with pytest.raises(ValueError):
        AgentTeamOrchestrator().run(url,run_tests=True)
    assert len(calls)==1


def test_cli_and_conversation_gates(tmp_path: Path, capsys):
    fixture(tmp_path)
    assert main(["improve",str(tmp_path),"--provider","mock","--json"])==0
    data=json.loads(capsys.readouterr().out)
    assert data["status"]=="PLAN_READY"
    assert main(["improve",str(tmp_path),"--apply","--json"])==1
    capsys.readouterr()
    registry=ActionRegistry(config=TaskFactoryConfig(workspace_root=tmp_path))
    plan=registry.execute_action("plan_improvement",{"target":"."})
    assert plan.success
    plan_id=plan.data["plan_id"]
    assert "calculator.py" in registry.confirmation_prompt("apply_improvement",{"plan_id":plan_id})
    assert not registry.execute_action("apply_improvement",{"plan_id":plan_id}).success
    session=AgentSession(provider=MockProvider(),registry=registry)
    assert "AI CTO Improvement" in session.send_user_message("plan improvements")
    response=session.send_user_message("apply improvement "+plan_id,confirm_callback=lambda _:False)
    assert "declined" in response.lower()
    assert not (tmp_path/"README.md").exists()
    response=session.send_user_message("apply improvement "+plan_id,confirm_callback=lambda p: "calculator.py" in p)
    assert "APPLIED_STATIC_ONLY" in response
    assert (tmp_path/"README.md").exists()


def test_workspace_confinement_and_remote_lock(tmp_path: Path):
    root=tmp_path/"repo";root.mkdir()
    external=tmp_path/"outside.py";external.write_text("x=1")
    with pytest.raises(ValueError): safe_path(root,"../outside.py")
    with pytest.raises(ValueError): safe_path(root,"/etc/passwd")
    try:
        (root/"link.py").symlink_to(external)
    except OSError:
        pass
    else:
        with pytest.raises(ValueError): safe_path(root,"link.py")
    reg=ActionRegistry(config=TaskFactoryConfig(workspace_root=tmp_path),project_root=root)
    assert not reg.execute_action("read_project_file", {"path":str(external)}).success
    remote=ActionRegistry(config=TaskFactoryConfig(workspace_root=tmp_path),remote_read_only=True)
    assert not remote.execute_action("read_project_file", {"path":str(external)}).success
    assert reg.requires_confirmation("run_project_tests",{})
    assert reg.requires_confirmation("generate_local_tests",{"run_tests":True})


@pytest.mark.parametrize("provider", ["openai","openrouter","ollama","gemini","github"])
def test_all_provider_backends_reach_specialist_agents(tmp_path: Path, monkeypatch, provider: str):
    from task_factory.agent.providers import ProviderResponse
    calls=[]
    class Provider:
        def generate_chat_response(self, **kwargs):
            return ProviderResponse(content="[]",tool_calls=[])
    def get(name, **kwargs):
        calls.append((name,kwargs.get("model_name")))
        return Provider()
    monkeypatch.setattr("task_factory.agent.providers.get_provider",get)
    fixture(tmp_path)
    report=AgentTeamOrchestrator().run(tmp_path,provider_name=provider)
    assert len(calls)==3
    assert all(name==provider and model is None for name,model in calls)
    assert report.cto_agent["quality_provider_status"].startswith("COMPLETED")
    assert report.evidence["simulate_audience"]["epistemic_status"]=="SIMULATED"


def test_cto_can_stage_new_feature_files_without_writing(tmp_path: Path):
    fixture(tmp_path)
    registry=ActionRegistry(config=TaskFactoryConfig(workspace_root=tmp_path),project_root=tmp_path)
    base=registry.execute_action("plan_improvement",{"max_changes":1})
    assert base.success
    staged=registry.execute_action("stage_project_change",{
        "plan_id":base.data["plan_id"],"path":"feature.py","replacement":"def double(value: int) -> int:\n    return 2 * value\n"})
    assert staged.success and staged.data["plan_id"]!=base.data["plan_id"]
    assert not (tmp_path/"feature.py").exists()
    assert not registry.execute_action("stage_project_change",{
        "plan_id":staged.data["plan_id"],"path":"../outside.py","replacement":"x=1"}).success
    assert "feature.py" in registry.confirmation_prompt("apply_improvement",{"plan_id":staged.data["plan_id"]})
    assert not registry.execute_action("apply_improvement",{"plan_id":staged.data["plan_id"]}).success
    applied=registry.execute_action("apply_improvement",{"plan_id":staged.data["plan_id"]},user_confirmed=True)
    assert applied.success and "return 2 * value" in (tmp_path/"feature.py").read_text()
    assert applied.data["status"]=="APPLIED_STATIC_ONLY"


def test_cli_remote_quality_never_executes_even_with_yes(monkeypatch, capsys):
    def forbidden_clone(*args, **kwargs):
        pytest.fail("Remote test execution must fail before cloning.")
    monkeypatch.setattr("task_factory.intelligence.clone_github_sandbox", forbidden_clone)
    assert main(["quality","https://github.com/owner/repo","--run-tests","--yes","--provider","mock"])==1
    assert "read-only" in capsys.readouterr().err
