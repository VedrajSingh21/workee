"""
Unit regression tests for agent provider error handling (DEF-02),
unified CLI interactive REPL, and help system discovery.
"""

import io
import sys
import pytest

from task_factory.cli import main
from task_factory.agent.agent import run_agent_repl
from task_factory.agent.providers import ProviderError, get_provider


def test_gemini_missing_api_key_clean_error(monkeypatch, capsys):
    """Test 1: Agent with --provider gemini without GEMINI_API_KEY produces clean error without NameError."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    exit_code = main(["agent", "--provider", "gemini", "--prompt", "hello"])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "Agent Provider Error: Gemini API key is required" in captured.err
    # Verify no traceback and no NameError
    assert "Traceback" not in captured.err
    assert "NameError" not in captured.err


def test_chat_gemini_missing_api_key_clean_error(monkeypatch, capsys):
    """Test 2: Chat subcommand with --provider gemini without GEMINI_API_KEY also exits cleanly."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    exit_code = main(["chat", "--provider", "gemini", "--prompt", "hello"])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "Agent Provider Error: Gemini API key is required" in captured.err
    assert "Traceback" not in captured.err


def test_mock_provider_offline_works(capsys):
    """Test 3: Mock provider functions offline with predictable responses."""
    exit_code = main(["chat", "--provider", "mock", "--prompt", "list tasks"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Discovered 5 benchmark task packages" in captured.out


def test_interactive_repl_builtins(monkeypatch, capsys):
    """Test 4: Interactive REPL supports built-in commands (help, commands, status, exit)."""
    user_inputs = io.StringIO("help\nstatus\ncommands\nexit\n")
    monkeypatch.setattr(sys, "stdin", user_inputs)

    exit_code = main([])  # No arguments triggers conversational REPL
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Welcome to RepoMind!" in captured.out
    assert "RepoMind Interactive Conversational Session Help:" in captured.out
    assert "RepoMind Session Status:" in captured.out
    assert "Available RepoMind Factory Actions:" in captured.out
    assert "Exiting RepoMind session. Goodbye!" in captured.out


def test_help_subcommands(capsys):
    """Test 5: Top-level help command and help <subcommand> dispatch."""
    # Top-level help
    code_main = main(["help"])
    out_main = capsys.readouterr().out
    assert code_main == 0
    assert "RepoMind v0.1.0" in out_main
    assert "PRACTICAL EXAMPLES:" in out_main

    # Specific subcommand help
    code_intake = main(["help", "intake"])
    out_intake = capsys.readouterr().out
    assert code_intake == 0
    assert "repomind intake [-h]" in out_intake

    code_val = main(["help", "validate"])
    out_val = capsys.readouterr().out
    assert code_val == 0
    assert "repomind validate [-h]" in out_val

    # Unknown command help
    code_unk = main(["help", "nonexistent_command"])
    err_unk = capsys.readouterr().err
    assert code_unk == 1
    assert "ERROR: Unknown command 'nonexistent_command'" in err_unk


def test_version_output(capsys):
    """Test 6: Version flag outputs cleanly."""
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "0.1.0" in out
