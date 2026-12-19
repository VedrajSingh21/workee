"""
Unit and CLI tests for `workee gaps` (`GapAndFeatureAnalyzer`).
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from task_factory.cli import main
from task_factory.intelligence import CodeQualityAnalyzer, GapAndFeatureAnalyzer, ProjectScanner


def test_gaps_and_feature_discovery_on_local_project(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "api-svc"\nversion = "0.1.0"\ndependencies = ["fastapi>=0.115.0", "google-genai>=1.0.0"]\n',
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text("def run():\n    eval('1')\n", encoding="utf-8")

    scan = ProjectScanner().scan(tmp_path)
    quality = CodeQualityAnalyzer().analyze(tmp_path, scan)
    report = GapAndFeatureAnalyzer().analyze(scan, quality)

    gap_titles = " | ".join(g.title for g in report.technical_gaps)
    assert "Missing automated test suite" in gap_titles
    assert "No CI/CD workflow" in gap_titles
    assert "Missing README" in gap_titles
    assert "security finding" in gap_titles

    feat_titles = " | ".join(f.title for f in report.feature_recommendations)
    assert "Health-check endpoint" in feat_titles
    assert "Structured AI response validation" in feat_titles


def test_gaps_cli_json_and_empty_repo(tmp_path: Path, capsys):
    code = main(["gaps", str(tmp_path), "--json"])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["technical_gaps"][0]["category"] == "architecture"
    assert data["feature_recommendations"] == []


def test_gaps_optional_llm_discovery_mocked(tmp_path: Path, monkeypatch):
    (tmp_path / "main.py").write_text("print('hi')\n", encoding="utf-8")
    scan = ProjectScanner().scan(tmp_path)
    quality = CodeQualityAnalyzer().analyze(tmp_path, scan)

    mock_provider = MagicMock()
    mock_provider.generate_chat_response.return_value = MagicMock(
        content=json.dumps([
            {
                "title": "Add structured CLI logging",
                "rationale": "Helps operators trace failures in production.",
                "impact": "HIGH",
                "feasibility": "HIGH",
                "complexity": "LOW",
                "suggested_next_step": "Configure Python logging module.",
            }
        ])
    )
    monkeypatch.setattr("task_factory.agent.providers.get_provider", lambda *a, **kw: mock_provider)

    report = GapAndFeatureAnalyzer().analyze(scan, quality, provider_name="copilot", api_key="fake-gh")
    assert "COMPLETED (1 LLM feature recommendation(s))" == report.llm_status
    assert any(f.title == "Add structured CLI logging" for f in report.feature_recommendations)
