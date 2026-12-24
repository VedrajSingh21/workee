# Contributing to Workee

Thank you for your interest in contributing to **Workee**! We maintain high standards for verification, safety boundaries, and clear documentation.

---

## 1. Core Principles

1. **Verification-First:** Every bug fix or feature must include automated tests and real execution evidence.
2. **Epistemic Honesty:** Never present guesses, simulated audience feedback (`[SIMULATED]`), or unexecuted tests as verified facts (`CONFIRMED`).
3. **Safety & Read-Only Defaults:** Analysis commands must never mutate target repositories; mutating actions must stay behind explicit `[y/N]` confirmation gates and workspace path confinement.
4. **Clean Commits:** Never commit API keys, tokens, `.env` files, local machine paths, or generated `workee_packages/` directories.

---

## 2. Local Development Setup

### Prerequisites
- Python **3.12+** (CPython 3.12 recommended)
- Git **2.40+**
- Optional: Docker (required only for Harbor container benchmarks and G4 Linux certification)

### Fork, Clone, and Initialize
1. **Fork** `https://github.com/VedrajSingh21/workee` on GitHub.
2. **Clone** your fork and configure the `upstream` remote:
   ```bash
   git clone https://github.com/<your-username>/workee.git
   cd workee
   git remote add upstream https://github.com/VedrajSingh21/workee.git
   ```
3. **Create a virtual environment and install dependencies:**
   ```bash
   python -m venv .venv
   source .venv/bin/activate  # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   pip install -e ".[dev]"
   ```
4. **Run the test suite, linter, and type checker to verify your baseline:**
   ```bash
   python -m ruff check src/task_factory/intelligence tests/unit/intelligence
   python -m mypy
   python -m pytest -v tests/unit/intelligence/ tests/unit/test_agent.py tests/unit/test_agent_provider_error.py
   ```
   *(Note: `mypy` is scoped via `pyproject.toml` to `src/task_factory/intelligence` while legacy modules are incrementally typed.)*

---

## 3. Git Workflow & Conventions

We use a lightweight **GitHub Flow** off `main`:
- **`main` branch policy:** Always kept green and releasable. Direct pushes by external contributors are not used; all changes arrive via Pull Requests.
- **Branch naming conventions:**
  - `feature/<short-name>` (new capability or analyzer)
  - `fix/<short-name>` (bug fix)
  - `docs/<short-name>` (documentation improvements)
  - `test/<short-name>` (test coverage or fixtures)
  - `refactor/<short-name>` (internal cleanup without behavior change)
- **Commit messages:** Follow [Conventional Commits](https://www.conventionalcommits.org/):
  - `feat: add Go manifest detector to TechDetector`
  - `fix: handle malformed TOML in pyproject scanner`
  - `docs: clarify workee setup token instructions`
  - `test: add rollback regression test for workee fix`
- **Merge strategy & releases:** Prefer squash-and-merge (or clean rebase) with passing CI checks. Releases are tagged as semantic versions (`v0.1.0`, `v0.2.0`, etc.) from `main` and recorded in `CHANGELOG.md`.

### Step-by-Step PR Workflow
1. Sync with upstream: `git fetch upstream && git checkout main && git merge upstream/main`
2. Create a focused branch: `git checkout -b feature/my-change`
3. Make small, reviewable edits and add unit tests.
4. Run tests locally and verify CLI smoke behavior (`workee --version`, `workee scan . --json`).
5. Commit your changes and push to your fork: `git push -u origin feature/my-change`
6. Open a Pull Request using `.github/PULL_REQUEST_TEMPLATE.md`.

---

## 4. Extending Workee Safely

- **Adding a Language Analyzer:** Implement `BaseLanguageAnalyzer` in `src/task_factory/intelligence/analyzers.py` and register it in `get_language_analyzer()`. Only claim support in docs after adding unit tests.
- **Adding a Quality / Gap Rule:** Add deterministic checks in `CodeQualityAnalyzer` (`quality.py`) or `GapAndFeatureAnalyzer` (`gaps_and_features.py`) with exact `file_path` / `line_start` evidence and `CONFIRMED` status.
- **Adding an Agent Tool:** Register schema and handler in `ActionRegistry`, enforce the selected project path boundary, and gate edits and executing project tests with confirmation. Model-authored code should be staged in memory with an exact plan ID rather than written directly; add stale-plan, denial, remote read-only and rollback tests.
- **CTO orchestration:** Preserve the four specialist evidence records and separate CTO coordination. Use `tests/unit/intelligence/test_cto_improvement.py` to exercise actual local plans and deterministic application without live AI credentials.
- **Harbor Benchmark Tasks:** Changes touching `tasks/`, `validation/`, or CI harnesses must also pass `python tests/ci/test_workflow_verifier.py` and preserve Harbor 0.25.x + G0–G6 / G4 Linux certification invariants.

---

## 5. Pull Request & Code Review Checklist

- [ ] Scope is focused on one logical change.
- [ ] All relevant unit tests pass with zero skipped/weakened assertions.
- [ ] No new runtime dependencies added without justification and `THIRD_PARTY_NOTICES.md` update.
- [ ] Documentation (`README.md`, `docs/CLI_REFERENCE.md`) updated if CLI flags or capabilities changed.
- [ ] No secrets, tokens, or local host paths in code, tests, or logs.

---

## 6. Good First Issues & Maintainer Responsibilities

- Look for issues labeled `good first issue` or `help wanted` (such as new language manifest detectors, static quality rules, or test fixtures).
- **Maintainers** review PRs for correctness, test evidence, and security boundaries, triage issues using standard labels (`bug`, `enhancement`, `documentation`, `testing`, `security`, `dependencies`), and keep `CHANGELOG.md` and releases up to date.
