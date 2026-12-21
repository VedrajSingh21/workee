# Security Policy

## 1. Scope

**Workee** (including the Coding Task Factory benchmark harness) analyzes local repositories, clones public GitHub repositories into isolated temporary sandboxes, executes generated/existing `pytest` suites, and optionally applies permission-gated edits (`workee fix`). We take the security of local workspaces, credentials, and execution sandboxes seriously.

---

## 2. Security Design Baseline

- **Local-First & Read-Only by Default:** `workee scan`, `workee explain`, `workee quality`, `workee gaps`, and `workee audience` do not modify target repositories.
- **Permission-Gated Mutations:** `workee fix` and `ActionRegistry` mutating actions (`apply_edit`, `generate_local_tests --write`) require explicit `[y/N]` confirmation (or `--yes`) and fail closed in non-interactive runs.
- **Credential Hygiene:** Tokens saved via `workee setup` are stored locally in `~/.workee/credentials.json` (`0600` on POSIX) and are never printed in CLI output or reports. `.env` and key files (`.pem`, `.key`) are skipped during scans and ignored by `.gitignore`.
- **Safe Subprocess Execution:** Git and pytest invocations use `shell=False` with bounded timeouts; GitHub sandbox clones strip `.git/hooks` and enforce HTTPS-only URLs.

---

## 3. Reporting a Vulnerability

If you discover a security vulnerability (such as path traversal outside workspace boundaries, secret leakage in logs/reports, unsafe command execution, or container breakout), **please do not disclose it publicly through GitHub issues or pull requests**.

### Reporting Channel
- **Private Vulnerability Reporting:** Check the repository's **Security** tab for GitHub Private Vulnerability Reporting.
- **Interim Contact:** If private vulnerability reporting is not yet enabled, contact the maintainer (`@VedrajSingh21`) directly via their GitHub profile rather than opening a public issue.

---

## 4. What to Include in Your Report

To help maintainers triage and reproduce the issue promptly, please include:
- A clear description of the vulnerability and its potential impact.
- Step-by-step instructions or a minimal proof-of-concept.
- Environment details (OS, Python version, and optional Docker/Harbor version).
- Any suggested mitigations if available.

---

## 5. Responsible Disclosure

Please allow reasonable time for maintainers to investigate, verify, and remediate the reported vulnerability before publishing details to third parties.
