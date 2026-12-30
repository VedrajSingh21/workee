"""New developer onboarding must fail clearly and remain offline."""
import json

from task_factory.cli import main


def test_bare_cli_bad_configuration_returns_actionable_error(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".taskfactory.toml").write_text("[task_factory\n", encoding="utf-8")
    assert main([]) == 1
    captured = capsys.readouterr()
    assert "CONFIGURATION ERROR:" in captured.err
    assert "config validate --legacy" in captured.err
    assert "Traceback" not in captured.err


def test_nested_help_typo_fails(capsys):
    assert main(["help", "config", "typo"]) == 1
    captured = capsys.readouterr()
    assert "typo" in captured.err
    assert "validate" in captured.err
    assert main(["help", "config", "validate"]) == 0
    assert "--legacy" in capsys.readouterr().out


def test_validate_uses_same_local_config_precedence_as_scan(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".taskfactory.toml").write_text("[task_factory\n", encoding="utf-8")
    (tmp_path / ".workee.toml").write_text("[workee]\nmax_scan_files = 2\n", encoding="utf-8")
    assert main(["config", "validate", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "local"
    assert result["config"]["max_scan_files"] == 2
    assert main(["config", "validate", "--legacy", "--json"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "legacy"
    assert ".taskfactory.toml" in str(result["errors"])


def test_malformed_preferred_local_config_fails_without_legacy_fallback(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".taskfactory.toml").write_text("[task_factory]\n", encoding="utf-8")
    (tmp_path / ".workee.toml").write_text("[workee\n", encoding="utf-8")
    assert main(["config", "validate", "--json"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["mode"] == "local"
    assert ".workee.toml" in str(result["errors"])
