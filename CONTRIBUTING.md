# Contributing to Coding Task Factory

Thank you for your interest in contributing to Coding Task Factory. We maintain high standards for verification, reproducibility, and automated evaluation.

---

## 1. Core Principles

1. **Verification-First:** No task or harness change is accepted without empirical verification evidence.
2. **Deterministic Reproducibility:** Every test, seed, and environment dependency must be pinned and reproducible across environments.
3. **No Fabricated Evidence:** Never report estimated, simulated, or assumed test outcomes as empirical execution proof.
4. **Clean Commits:** Do not include secrets, credentials, personal information, local machine paths, or uncommitted workspace clones in pull requests.

---

## 2. Local Development Setup

### Prerequisites
- Python 3.12 (CPython 3.12.14 recommended)
- Git 2.40+
- Optional: Docker (required for running Harbor container tasks)

### Environment Initialization
```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements-ci.txt
```

---

## 3. Pull Request & Branching Workflow

1. **Branch Naming:** Create feature branches off `main` (e.g., `feat/adapter-click`, `fix/verifier-regex`, `docs/readme-update`).
2. **Verification Before PR:**
   Always run the workflow verifier test suite locally before pushing:
   ```bash
   python tests/ci/test_workflow_verifier.py
   ```
   All test cases must pass with zero failures.
3. **Conventional Commits:** Write clear commit messages conforming to the Conventional Commits specification:
   - `feat: add repository intake validator`
   - `fix: correct UTC timestamp parsing in CI harness`
   - `docs: update pipeline architecture diagram`
   - `test: add negative verifier cases for directory traversal`
4. **Scope Control:** Keep pull requests focused on a single change. Do not bundle unrelated refactoring with feature submissions.

---

## 4. Coding Standards

- **Python Style:** Follow PEP 8 guidelines. Use static typing where applicable.
- **Dependencies:** Keep external runtime dependencies minimal. Ensure any newly added CI dependency is explicitly pinned in `requirements-ci.txt`.
- **Harbor Task Packaging:** Tasks must comply with the Harbor 0.25.x packaging schema (`task.toml`, `instruction.md`, `environment/Dockerfile`, `tests/test.sh`, and `solution/solve.sh`).
