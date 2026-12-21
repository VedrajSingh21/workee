# Support & Troubleshooting

Thank you for using **Workee**! Before opening a new issue, check the quick troubleshooting guide below.

---

## 1. Where to Ask Questions

- **Usage questions, setup help, and architecture ideas:** Use **GitHub Discussions** (once enabled in repository settings) or open a [Documentation / Question](https://github.com/VedrajSingh21/workee/issues/new/choose) issue.
- **Reproducible bugs:** Open a [Bug Report](https://github.com/VedrajSingh21/workee/issues/new?template=bug_report.md) with your OS, Python version, exact command, and error output.
- **Security vulnerabilities:** **Do not** open a public issue. Follow [SECURITY.md](SECURITY.md).

---

## 2. Common Troubleshooting

### Workee starts in Offline Static Mode
- Workee works offline for `scan`, `explain`, `test-gen`, and deterministic AST/hygiene checks without any API key.
- To enable full LLM-backed CTO chat and semantic reviews, run `workee setup` (saved in `~/.workee/credentials.json`) or set `GITHUB_TOKEN` (with `models:read` scope) or `GEMINI_API_KEY`.

### `GitHub Models API HTTP 403 ... not allowed by policy`
- Your `GITHUB_TOKEN` does not have `models:read` permission or GitHub Models access is restricted by an organization policy.
- Use a personal access token with `models:read` scope, or configure `GEMINI_API_KEY` via `workee setup --backend gemini`.

### `workee` command not found
- Ensure your virtual environment is activated, or install in editable mode:
  ```bash
  pip install -e ".[dev]"
  ```

### Windows G4 Linux Preflight Tests Skipped
- The 14 tests in `tests/unit/validation/test_g4_linux_preflight.py` target Linux Bash + Docker (`ubuntu-latest` CI) and skip cleanly on Windows when MSYS2 `bash.exe` cannot initialize. Run them on Linux or via the `G4 Linux Preflight` GitHub Actions workflow.
