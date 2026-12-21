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

Workee is structured as a **modular monolithic Python CLI** (`src/task_factory/`) organized around nine conceptual layers (detailed in [ARCHITECTURE.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/ARCHITECTURE.md)):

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
- **Local Project Scanning & Understanding (`workee scan [path]`, `workee explain [path]`):** Read-only, offline-capable local repository scanner (`src/task_factory/intelligence/`) with bounded traversal, symlink/permission/secret safety, manifest/dependency/entry-point/tech-version detection, Python AST analysis, and evidence-backed project explanation (`CONFIRMED`, `INFERRED`, `UNKNOWN`).
- **Report-Only Code Quality Analysis (`workee quality [target]`):** Analyzes local directories or sandbox-cloned public GitHub URLs (`https://github.com/<owner>/<repo>`), detects unusual/binary/temp/secret files, runs deterministic Python AST + JS/TS static checks (`CONFIRMED`), supports optional `--provider gemini` / `--provider copilot` review (`INFERRED`) and sandbox-verified fix diffs, and never modifies target files.
- **Automatic Test Case Generation (`workee test-gen [path]`):** Generates `pytest` unit, signature-contract, and negative test cases for local Python modules (`--write` to save, `--run` to execute in an isolated sandbox or locally and report real pass/fail counts).
- **Technical Gap Analysis & Feature Discovery (`workee gaps [target]`):** Identifies missing tests, CI, manifests, docs, and security/error-handling gaps (`CONFIRMED`) and recommends prioritized real-world features (`INFERRED`).
- **AI-Simulated Audience (`workee audience [target]`):** Generates target user personas to evaluate UX, confusing workflows, and adoption barriers (always labeled `[SIMULATED]`, distinct from real user research).
- **Conversational AI CTO (`workee cto [target]`, `workee`, `workee chat`):** `workee cto [target]` pre-scans a local folder or GitHub URL once, prints an executive CTO Brief, and opens an interactive CTO chat with cached project/quality/gap context (auto-detects `GITHUB_TOKEN` for Copilot/GitHub Models or `GEMINI_API_KEY`; falls back to offline `MockProvider`). Enforces workspace path confinement, secret redaction, prompt-injection sanitization, `[y/N]` confirmation for mutations, and zero unrestricted shell execution.
- **Reproducible Task Packages (`workee package [target]`):** Emits a complete, reproducible development task package (`instruction.md`, `task.toml`, `solution/`, `tests/`, `environment/`, `provenance.json`) from prioritized quality findings or technical gaps without modifying the target repository.
- **Local Workspace & Python AST Indexing (`agent/repo_intelligence.py`, `analyzers/python_ast.py`):** Scans any local Git/Python workspace, parses `.py` ASTs without code execution, extracts symbols/signatures/docstrings, and surfaces initial improvement findings.
- **Layered Knowledge & Hybrid Retrieval (`agent/knowledge*.py`, `agent/retrieval.py`):** 6-layer persistent knowledge store with epistemic status tracking (`CONFIRMED`, `INFERRED`, `UNKNOWN`).
- **Python Diff-Scoped Mutation & Failure Taxonomy (`validation/mutation.py`, `validation/taxonomy.py`):** AST mutation engine and 4-way pytest failure classifier.
- **Legacy Benchmark Pipeline (`intake`, `analyze`, `discover`, `generate-*`, `validate`, `tasks/click_*`):** Operational for pinned `pallets/click` Harbor 0.25.x benchmark tasks.

### Planned / In Progress (See [ROADMAP.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/ROADMAP.md))
- Local `quality`, `test-gen`, and generalized `discover` CLI commands (Phase 2).
- Decoupling `cli.py`, `config.py`, and `agent/progress.py` from `click`-only assumptions.
- AI-Simulated Audience evaluation (`workee audience`).
- General-purpose reproducible task packaging (`workee package`).

*Audit Baseline Note:* Running `.venv\Scripts\python.exe -m pytest -q tests/unit tests/ci/test_workflow_verifier.py` on Windows during the realignment audit yielded `494 passed, 1 skipped, 18 failed` (14 MSYS2 `bash.exe` sandbox failures in `test_g4_linux_preflight.py`, 4 `G0` baseline/intake failures in `test_validation_cli.py` and `test_validation_engine.py`).

---

## 5. Installation & CLI Usage

Requires **Python >= 3.12**. See [docs/INSTALLATION.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/docs/INSTALLATION.md) and [docs/CLI_REFERENCE.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/docs/CLI_REFERENCE.md) for full details.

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

# Launch Conversational AI CTO pre-loaded with a local repo or GitHub URL
workee cto .
workee cto https://github.com/pallets/click

# Launch Conversational AI CTO (offline mock provider)
workee

# Launch with Gemini (requires GEMINI_API_KEY)
workee chat --provider gemini

# Knowledge & config inspection
workee knowledge stats
workee config validate
```

---

## 6. Key Documentation

- [PRODUCT_VISION.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/PRODUCT_VISION.md) — Product philosophy, target users, and positioning
- [PRODUCT_SCOPE.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/PRODUCT_SCOPE.md) — Detailed scope of the 9 primary capabilities
- [CURRENT_STATE_AUDIT.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/CURRENT_STATE_AUDIT.md) — Complete codebase inventory, debt, and conflicts
- [ARCHITECTURE.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/ARCHITECTURE.md) — 9-layer modular architecture and safety model
- [ROADMAP.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/ROADMAP.md) — Prioritized 5-phase engineering roadmap
- [TECHNICAL_RISK_REGISTER.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/TECHNICAL_RISK_REGISTER.md) — Active and historical technical risks
- [docs/CLI_REFERENCE.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/docs/CLI_REFERENCE.md) — Working vs. planned CLI commands

*Historical Hackathon Reference:* `01_Complete_Project_Plan.md`, `02_Phases_and_Roadmap.md`, `03_Feature_Inventory.md`, `04_Rules_Do_and_Donts.md`, `PROJECT_UNDERSTANDING.md`, and `IMPLEMENTATION_PLAN.md` are preserved for historical engineering context and are superseded by the documents above.
