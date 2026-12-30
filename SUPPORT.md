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

This is not an installation failure. Deterministic scans and quality checks need no API key. Current Workee's default conversational mode uses the bundled local Core router, while an explicitly selected mock backend uses static routing. The Core model routes supported intents to tools; it does not generate arbitrary code. Try `workee cto . --prompt "team audit"` in a trusted local repository. Optional network providers require an explicit selection and may incur charges. Do not paste API keys into a bug report or command transcript.

### Configuration errors or unexpected legacy benchmark requirements

Use `workee config validate` for local scan configuration. Use `workee config validate --legacy` for the historical benchmark/chat configuration, or pass the named config file via `--config-path` for an explicit check. A TOML parse error means the configuration must be corrected before the relevant operation. Do not delete someone else's repository configuration to work around it.

### `GitHub Models API HTTP 403 ... not allowed by policy`
- Your `GITHUB_TOKEN` does not have `models:read` permission or GitHub Models access is restricted by an organization policy.
- Use a personal access token with `models:read` scope, or configure `GEMINI_API_KEY` via `workee setup --backend gemini`.

### `workee` command not found

Use the direct executable from your isolated environment (Windows: `.\workee-env\Scripts\workee.exe`; Linux: `./workee-env/bin/workee`), with an absolute path when outside that directory. No security policy changes are necessary. See [Installation](docs/INSTALLATION.md#1-install-the-tested-alpha). If you installed with pipx, reopen your terminal after `pipx ensurepath`.

### Report a confusing first run

Send the installation method (release wheel or source commit), OS, Python version, Workee version, exact command, exit status and sanitized output. Include what you expected. A minimal public or fictional fixture is much safer than sharing a private repository. Report whether the operation was preview-only or applied changes. Never send passwords, tokens, environment files, or raw proprietary source.

### Windows G4 Linux Preflight Tests Skipped
- The 14 tests in `tests/unit/validation/test_g4_linux_preflight.py` target Linux Bash + Docker (`ubuntu-latest` CI) and skip cleanly on Windows when MSYS2 `bash.exe` cannot initialize. Run them on Linux or via the `G4 Linux Preflight` GitHub Actions workflow.
