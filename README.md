# Workee

**Workee is an AI-powered Developer Intelligence CLI with a conversational AI CTO that helps developers understand, evaluate, test, and improve their software projects.**

Workee connects to a developer's local computer, scans project folders, detects the technology stack and versions, analyzes code structure using Abstract Syntax Trees (AST), and provides actionable technical intelligence—plus complete, reproducible development task packages—through a permission-controlled conversational terminal interface and deterministic CLI commands.

---

## 1. Why Workee?

AI-assisted coding enables developers to generate code faster than they can understand, review, test, or maintain it. Workee addresses the resulting gaps:
- Developers shipping AI-generated codebases they do not fully understand.
- Hidden code-quality issues, duplication, complexity, and missing error handling.
- Missing unit, integration, edge-case, and negative tests.
- Lack of objective architectural review ("CTO") and user-perspective critique ("simulated audience") before shipping.

---

## 2. The Nine Primary Capabilities

1. **Code Quality Analysis:** Evaluate quality, bugs, code smells, duplication, and maintainability with severity and exact source references.
2. **Automatic Test Case Generation:** Generate unit, integration, edge-case, and negative tests, execute them via the project's test runner, and report real results.
3. **Codebase & Project Understanding:** Analyze project structure, modules, dependencies, frameworks, languages, package managers, and versions.
4. **AI-Simulated Audience & Project Testing:** Generate AI user personas to evaluate UX, workflows, missing functionality, and adoption barriers (strictly labeled as **AI-simulated**, never real customer research).
5. **Conversational AI CTO:** Interactive terminal agent (`workee` / `workee chat`) for architectural Q&A, prioritization, tech-stack advice, and tool-assisted inspection with strict permission controls.
6. **AST-Based Code Analysis:** Parse supported languages via ASTs to extract symbols, signatures, imports, complexity, and call/dependency relationships.
7. **Feature Discovery & Real-World Recommendations:** Identify missing capabilities and practical improvements prioritized by impact, feasibility, and complexity.
8. **Technical Gap Analysis:** Detect incomplete functionality, architectural weaknesses, integration gaps, and scalability/maintainability concerns.
9. **Complete, Reproducible Task Packages:** Emit self-contained task packages (`instruction.md`, `solution/`, `tests/`, `environment/`, `task.toml`, acceptance criteria, source references, and provenance).

---

## 3. Architecture Overview

Workee is structured as a **modular monolithic Python CLI** (`src/task_factory/`) organized around nine conceptual layers:

1. Local Project Access & Environment Detection
2. Repository Understanding & AST Intelligence
3. Deterministic Code Analysis
4. AI Reasoning & Conversational CTO
5. Testing & Execution Engine
6. Simulated Audience Intelligence
7. Feature Discovery & Technical Gap Analysis
8. Development Task Generation & Packaging
9. Reporting, Knowledge & Context Management

---

## 4. Current Verified Implementation Status

Workee is evolving from its original **Coding Task Factory** foundation (`src/task_factory/`) into the local-first Developer Intelligence CLI. To maintain strict technical accuracy:

### Implemented & Reusable Today
- **Local Project Scanning & Understanding (`workee scan [path]`, `workee explain [path]`):** Read-only, offline-capable local repository scanner (`src/task_factory/intelligence/`) with bounded traversal, symlink/permission/secret safety, manifest/dependency/entry-point/tech-version detection, Python AST analysis and structural inventories for JavaScript, TypeScript, Go, Rust and Java, plus evidence-backed project explanation (`CONFIRMED`, `INFERRED`, `UNKNOWN`).
- **Report-Only Code Quality Analysis (`workee quality [target]`):** Analyzes local directories or sandbox-cloned public GitHub URLs (`https://github.com/<owner>/<repo>`), detects unusual/binary/temp/secret files, runs deterministic Python AST + JS/TS and Go static checks (`CONFIRMED`), supports optional `--provider gemini` / `--provider copilot` review (`INFERRED`) and sandbox-verified fix diffs, and never modifies target files.
- **Automatic Test Case Generation (`workee test-gen [path]`):** Generates `pytest` unit, signature-contract, and negative test cases for local Python modules (`--write` to save, `--run` to execute in an isolated sandbox or locally and report real pass/fail counts).
- **Technical Gap Analysis & Feature Discovery (`workee gaps [target]`):** Identifies missing tests, CI, manifests, docs, and security/error-handling gaps (`CONFIRMED`) and recommends prioritized real-world features (`INFERRED`).
- **AI-Simulated Audience (`workee audience [target]`):** Generates target user personas to evaluate UX, confusing workflows, and adoption barriers (always labeled `[SIMULATED]`, distinct from real user research).
- **Conversational AI CTO (`workee cto [target]`, `workee`, `workee chat`):** `workee cto [target]` pre-scans a local folder or GitHub URL once, prints an executive CTO Brief, and opens an interactive CTO chat with cached project/quality/gap context (auto-detects `GITHUB_TOKEN` for Copilot/GitHub Models or `GEMINI_API_KEY`; falls back to offline `MockProvider`). Enforces workspace path confinement, secret redaction, prompt-injection sanitization, `[y/N]` confirmation for mutations, and zero unrestricted shell execution.
- **Reproducible Task Packages (`workee package [target]`):** Emits a complete, reproducible development task package (`instruction.md`, `task.toml`, `solution/`, `tests/`, `environment/`, `provenance.json`) from prioritized quality findings or technical gaps without modifying the target repository.
- **Multi-Agent CTO Team (`workee team [target]`):** Four specialist agents share one bounded scan, produce individual evidence reports, and hand their findings to a separate AI CTO coordinator with an actionable plan. GitHub targets are read-only.
- **Agentic Improvement Workflow (`workee improve [target]`):** Preview deterministic confirmed Python fixes and missing-test/README scaffolds. For a trusted local checkout, explicitly apply exact changes; optional pytest verifies edits and rolls back planned files on failure. In the CTO REPL, a configured model can also stage proposed edits or new feature files in memory before exact user review.
- **GitHub PR Review Mode (`workee pr-review [path]` + `.github/actions/workee-pr-review`):** Audits only files changed in a PR diff (`--base-ref`, `--fail-on`) and outputs a GitHub-ready Markdown review comment.
- **Model-Agnostic BYOK + Local LLMs (`workee setup`):** Supports `github`/`copilot` (`GITHUB_TOKEN`), `openai` (`OPENAI_API_KEY`), `openrouter` (`OPENROUTER_API_KEY`), `gemini` (`GEMINI_API_KEY`), and local `ollama` (`http://localhost:11434/v1`), with offline static fallback.
- **Local Workspace & Python AST Indexing (`agent/repo_intelligence.py`, `analyzers/python_ast.py`):** Scans any local Git/Python workspace, parses `.py` ASTs without code execution, extracts symbols/signatures/docstrings, and surfaces initial improvement findings.
- **Layered Knowledge & Hybrid Retrieval (`agent/knowledge*.py`, `agent/retrieval.py`):** 6-layer persistent knowledge store with epistemic status tracking (`CONFIRMED`, `INFERRED`, `UNKNOWN`).
- **Python Diff-Scoped Mutation & Failure Taxonomy (`validation/mutation.py`, `validation/taxonomy.py`):** AST mutation engine and 4-way pytest failure classifier.
- **Legacy Benchmark Pipeline (`intake`, `analyze`, `discover`, `generate-*`, `validate`, `tasks/click_*`):** Operational for pinned `pallets/click` Harbor 0.25.x benchmark tasks.

### Status Classification
- **Implemented & Verified (Offline + Unit Tested):** `workee scan`, `workee explain`, `workee quality` (static Python AST, JS/TS and Go checks, hygiene/unusual files, sandbox GitHub clone), `workee test-gen`, `workee gaps`, `workee audience` (`[SIMULATED]`), `workee cto`, `workee package`, `workee setup`, `workee fix` (permission-gated + rollback), `workee team`, `workee improve` (reviewed local plan/apply), `workee knowledge`, and `workee config`.
- **Implemented / Requires Live Token for Full LLM Reasoning:** `GitHubModelsProvider` (`GITHUB_TOKEN` with `models:read`) and `GeminiProvider` (`GEMINI_API_KEY`). Unit tests verify request/response handling with mocks; live API calls require your own token.
- **Legacy Benchmark Pipeline (Operational for `pallets/click` + Harbor 0.25.x):** `intake`, `analyze`, `discover`, `generate-*`, `validate` (G0–G6), `certify-g4`, `tasks`.
- **Unsupported / Deferred:** Full compiler-grade AST/type resolution beyond Python is deferred; JavaScript/TypeScript, Go, Rust and Java inventories are structural (not compiler validation). Other detected languages may have extension/manifest detection only.

---

## Workee Core model layer

Workee has a **trained local role-routing model** for the CTO and four specialist agents. It uses actual learned weights trained and evaluated on Workee-specific tasks and dispatches only bounded read-only tools; the existing deterministic engines continue providing evidence and permissions. The optional experimental neural adapter uses a pinned Apache-2.0 SmolLM2 base locally. It is specialized for routing, not a from-scratch general coding foundation model.

```bash
workee model report
workee model route "Run all the specialist agents on this repository"
workee cto . --provider workee-core
workee model evaluate
```

Read the [model card](docs/model/MODEL_CARD.md) for provenance, experimental limits, reproducible training, evaluation and local neural setup.

## 5. Installation & CLI Usage

Requires **Python >= 3.12** and **Git 2.40+**. See [docs/INSTALLATION.md](docs/INSTALLATION.md) and [docs/CLI_REFERENCE.md](docs/CLI_REFERENCE.md) for full details.

```bash
# Install in editable mode
pip install -e ".[dev]"

# Scan & explain any local project (offline, read-only)
workee scan .
workee explain .
workee scan /path/to/repo --json

# Run report-only code quality analysis (local folder or GitHub URL)
workee quality .
workee quality https://github.com/pallets/click --json

# Generate & run pytest test cases for a local Python project
workee test-gen . --run

# Run technical gap analysis & feature discovery
workee gaps .

# Run AI-simulated audience evaluation (labeled [SIMULATED])
workee audience .

# Generate a complete, reproducible task package from top findings/gaps
workee package .

# One-time AI CTO token setup (optional; offline static mode works without a key)
workee setup

# Permission-gated surgical fix + pytest verification on a local repo
workee fix .

# Run Multi-Agent CTO Team audit (Architect + Security + Test + Product agents)
workee team .

# Preview a full local improvement plan (no write or execution)
workee improve . --provider mock
# Review/apply selected bounded changes; execute tests only in trusted checkout
workee improve . --apply --run-tests

# Run diff-scoped Pull Request review
workee pr-review . --base-ref origin/main --fail-on CRITICAL
```

### What the terminal output looks like

These are real excerpts from Workee 0.1.0 (offline, Python 3.12) on a tiny, intentionally flawed Python demo. No target source code or generated tests were executed. Environment-specific paths, tool versions and some report lines are omitted for readability.

To reproduce after installing Workee, create an empty `workee-cli-demo` directory and run the following from inside it (POSIX shell):

```bash
printf '[project]\nname = "demo-app"\nversion = "0.1.0"\n' > pyproject.toml
printf 'def run_expression(expression: str):\n    return eval(expression)\n' > app.py
printf '# Demo app\n\nA tiny Python project for the Workee CLI walkthrough.\n' > README.md
```

The unsafe `eval()` is deliberate: it gives Workee a concrete security issue to detect. Do not execute the demo function.

**Understand a project — `workee scan .`**

```text
WORKEE PROJECT SCAN: demo-app
...
Files Scanned:   3 (Dirs: 0)
Git:             Not a Git repository
Package:         demo-app 0.1.0

LANGUAGES (DETECTED):
  - Python: 1 file(s) [AST: yes]
...
  AST Modules: 1 analyzed
```

**Find real code issues — `workee quality .`**

```text
WORKEE CODE QUALITY REPORT: demo-app
...
Report-Only:  True (no source files modified)
LLM Review:   SKIPPED_OFFLINE (deterministic checks only; set GITHUB_TOKEN or GEMINI_API_KEY for AI review)
Test Run:     NOT_RUN (Test execution not requested (use --run-tests to opt in).)
Summary:      CRITICAL=1 | HIGH=1 | MEDIUM=0 | LOW=0 | UNUSUAL_FILES=0 | VERIFIED_FIXES=0

FINDINGS:
  [CRITICAL] (CONFIRMED) QUAL-001 app.py:2 - Dynamic code execution via 'eval()'
      Fix: Replace with safe parsing (e.g. ast.literal_eval or explicit dispatch).
  [HIGH] (CONFIRMED) QUAL-002 (repository):1 - No automated test files detected
      Fix: Add a tests/ directory with pytest unit tests for core modules.
```

**Get a multi-agent CTO action plan — `workee team .`**

```text
Workee Multi-Agent CTO Report: demo-app
  Target: . (local)
  Summary: Multi-agent CTO audit of 'demo-app' (local): 2 quality finding(s), 3 gap(s), 1 generated test suite(s).

[Architect Agent — Codebase & AST Understanding] (CONFIRMED)
  Stack: Python (1). A tiny Python project for the Workee CLI walkthrough.
...
[Security & Quality Agent — Bug, Secret & Complexity Audit] (CONFIRMED)
  2 finding(s) (CRITICAL=1, HIGH=1, MEDIUM=0, LOW=0), unusual files=0.
...
[Test Engineer Agent — Automated Test Generation & Execution] (CONFIRMED)
  Synthesized 1 test file(s); execution status: NOT_RUN (Test execution not requested (use --run to execute pytest).).
    * test_generated_app.py (4 test(s) for app)

[Product & Gap Agent — Technical Gaps, Features & Simulated Audience] (MIXED)
  Identified 3 technical gap(s) and 1 feature recommendation(s).
...
    * [SIMULATED] First-Time User: Found 0 entry point(s) and 1 doc file(s).

Prioritized CTO Action Plan:
  1. [CRITICAL] Fix app.py:2 (Dynamic code execution via 'eval()') -> Replace with safe parsing (e.g. ast.literal_eval or explicit dispatch).
  2. [HIGH] Fix (repository):1 (No automated test files detected) -> Add a tests/ directory with pytest unit tests for core modules.
...
```

Results depend on the scanned project; AI-assisted review can differ when a live provider is configured.

Add Workee's reusable PR review bot to any GitHub repository in `.github/workflows/workee-review.yml`:
```yaml
name: Workee PR Review
on: [pull_request]
permissions:
  contents: read
  pull-requests: write
jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - run: pip install git+https://github.com/VedrajSingh21/workee.git
      - uses: VedrajSingh21/workee/.github/actions/workee-pr-review@main
        with:
          fail-on: 'CRITICAL'
```

```bash

# Launch Conversational AI CTO pre-loaded with a local repo or GitHub URL
workee cto .
workee cto https://github.com/pallets/click

# Launch Conversational AI CTO directly
workee

# Knowledge & config inspection
workee knowledge stats
workee config validate
```

---

## 6. Testing & Verification

Run the linter, static type checker, and Workee developer-intelligence + agent test suite:
```bash
python -m ruff check src/task_factory/intelligence tests/unit/intelligence
python -m mypy
python -m pytest -v tests/unit/intelligence/ tests/unit/test_agent.py tests/unit/test_agent_provider_error.py
```

Run the Harbor / workflow verifier harness (Linux or CI):
```bash
python tests/ci/test_workflow_verifier.py
```

---

## 7. Contributing, Security, Support & License

- **Contributing:** See [CONTRIBUTING.md](CONTRIBUTING.md) for fork/PR workflow, branch naming, Conventional Commits, and analyzer extension guides.
- **Code of Conduct:** See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- **Support & Troubleshooting:** See [SUPPORT.md](SUPPORT.md).
- **Security Policy:** **Never** report vulnerabilities in public issues. See [SECURITY.md](SECURITY.md).
- **License & Third-Party Notices:** Licensed under the [MIT License](LICENSE). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

---

## 8. Key Documentation

- [docs/INSTALLATION.md](docs/INSTALLATION.md) — Installation & environment setup
- [docs/CLI_REFERENCE.md](docs/CLI_REFERENCE.md) — Full CLI reference
- [CONTRIBUTING.md](CONTRIBUTING.md) — Contributor guide & extension points
- [SUPPORT.md](SUPPORT.md) — Support & troubleshooting
- [SECURITY.md](SECURITY.md) — Security policy & disclosure
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) — Dependency licenses & notices
- [CHANGELOG.md](CHANGELOG.md) — Release and change history
