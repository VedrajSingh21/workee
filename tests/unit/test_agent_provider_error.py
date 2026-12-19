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
    """Test 4: Interactive REPL supports built-in commands (help, commands, status, exit) under mock provider."""
    monkeypatch.setenv("REPOMIND_PROVIDER", "mock")
    user_inputs = io.StringIO("help\nstatus\ncommands\nexit\n")
    monkeypatch.setattr(sys, "stdin", user_inputs)

    exit_code = main([])  # No arguments triggers conversational REPL
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Workee - A Coding Task Factory" in captured.out
    assert "Welcome to Workee!" in captured.out
    assert "Workee Interactive Conversational Session Help:" in captured.out
    assert "Workee Session Status:" in captured.out
    assert "Workee — Available Actions:" in captured.out
    assert "Workee: Exiting session. Goodbye!" in captured.out


def test_interactive_repl_default_mock_without_api_key(monkeypatch, capsys):
    """Test 4b: Bare interactive REPL defaults to offline MockProvider without requiring GEMINI_API_KEY."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("REPOMIND_PROVIDER", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO("exit\n"))

    exit_code = main([])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "MockProvider" in captured.out or "Workee" in captured.out
    assert "Agent Provider Error" not in captured.err


def test_env_provider_gemini_missing_key_fails_closed(monkeypatch, capsys):
    """Test 4c: Explicit REPOMIND_PROVIDER=gemini without GEMINI_API_KEY fails closed without silent fallback."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("REPOMIND_PROVIDER", "gemini")

    exit_code = main([])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "Agent Provider Error: Gemini API key is required" in captured.err
    assert "Traceback" not in captured.err


def test_mock_agent_flag_overrides_env_gemini(monkeypatch, capsys):
    """Test 4d: --mock-agent works deterministically even when REPOMIND_PROVIDER=gemini."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("REPOMIND_PROVIDER", "gemini")

    exit_code = main(["agent", "--mock-agent", "--prompt", "list tasks"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Discovered 5 benchmark task packages" in captured.out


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


def test_workee_branding_aliases_and_env_provider(monkeypatch, capsys):
    """Test 7: Workee executable prog detection, WORKEE_PROVIDER env var, and Q&A work cleanly."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("REPOMIND_PROVIDER", raising=False)
    monkeypatch.setenv("WORKEE_PROVIDER", "gemini")

    exit_code = main(["agent", "--prompt", "hello"])
    err = capsys.readouterr().err
    assert exit_code == 1
    assert "Agent Provider Error: Gemini API key is required" in err

    # Workee invoked as sys.argv[0] displays workee in usage while preserving mock offline default
    monkeypatch.delenv("WORKEE_PROVIDER", raising=False)
    monkeypatch.setattr(sys, "argv", ["workee"])
    assert main(["help", "intake"]) == 0
    out_help = capsys.readouterr().out
    assert "workee intake [-h]" in out_help

    assert main(["chat", "--prompt", "What does Workee do?"]) == 0
    out_qa = capsys.readouterr().out
    assert "coding-task factory" in out_qa.lower() or "Workee" in out_qa
