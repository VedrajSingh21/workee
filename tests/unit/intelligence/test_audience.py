"""
Unit and CLI tests for `workee audience` (`SimulatedAudienceEngine`).
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from task_factory.cli import main
from task_factory.intelligence import (
    CodeQualityAnalyzer,
    GapAndFeatureAnalyzer,
    ProjectScanner,
    SIMULATION_DISCLAIMER,
    SimulatedAudienceEngine,
)


def test_audience_offline_personas_and_epistemic_labels(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "cli-tool"\nversion = "1.0.0"\ndescription = "Helpful CLI"\n'
        '[project.scripts]\nmycli = "mycli:main"\n',
        encoding="utf-8",
    )
    (tmp_path / "mycli.py").write_text("def main():\n    pass\n", encoding="utf-8")

    scan = ProjectScanner().scan(tmp_path)
    quality = CodeQualityAnalyzer().analyze(tmp_path, scan)
    gaps = GapAndFeatureAnalyzer().analyze(scan, quality)
    report = SimulatedAudienceEngine().evaluate(scan, gaps)

    assert report.epistemic_status == "SIMULATED"
    assert report.disclaimer == SIMULATION_DISCLAIMER
    assert len(report.personas) >= 2
    assert all(p.status == "SIMULATED" for p in report.personas)
    assert any("First-Time User" in p.persona_name for p in report.personas)
    assert any("Tech Lead" in p.persona_name for p in report.personas)


def test_audience_cli_json_and_llm_mock(tmp_path: Path, capsys, monkeypatch):
    (tmp_path / "app.py").write_text("print('ok')\n", encoding="utf-8")

    code = main(["audience", str(tmp_path), "--json"])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["epistemic_status"] == "SIMULATED"
    assert "NOT real human user testing" in data["disclaimer"]

    scan = ProjectScanner().scan(tmp_path)
    quality = CodeQualityAnalyzer().analyze(tmp_path, scan)
    gaps = GapAndFeatureAnalyzer().analyze(scan, quality)

    mock_provider = MagicMock()
    mock_provider.generate_chat_response.return_value = MagicMock(
        content=json.dumps([
            {
                "persona_name": "Solo Founder",
                "role": "Indie builder",
                "goal": "Ship fast",
                "first_impression": "Minimal setup",
                "confusing_workflows": ["Missing README"],
                "missing_functionality": ["CLI flags"],
                "adoption_barriers": ["No tests"],
            }
        ])
    )
    monkeypatch.setattr("task_factory.agent.providers.get_provider", lambda *a, **kw: mock_provider)
    llm_report = SimulatedAudienceEngine().evaluate(scan, gaps, provider_name="copilot", api_key="fake")
    assert llm_report.personas[0].persona_name == "Solo Founder"
    assert llm_report.personas[0].status == "SIMULATED"
