# RepoMind (Coding Task Factory)

A unified repository intelligence, feature discovery, task engineering, and verification-first benchmark task factory framework.

Primary Executable: `repomind`<br>
Backward-Compatible Alias: `task-factory`

---

## 1. Overview & Problem Statement

Modern coding-agent benchmarks (such as SWE-bench, HumanEval, and synthetic problem sets) face three critical bottlenecks:
1. **Benchmark Data Contamination:** Public training datasets frequently memorize existing evaluation sets, inflating reported model reasoning abilities.
2. **Brittle Synthetic Problems:** Synthetic puzzles fail to replicate the architectural depth, multi-file interactions, and backwards-compatibility constraints of mature codebases.
3. **Flawed Evaluation Harnesses:** Many benchmark tasks suffer from underspecified instructions, weak test suites that allow vacuous passes, or unpinned dependencies that break over time.

**Coding Task Factory** addresses these limitations by establishing a reproducible, verification-first pipeline. Rather than generating static puzzle tasks, the factory anchors on established open-source repositories at exact, pinned Git commits. It identifies substantive, previously unimplemented feature opportunities, develops reference solutions and comprehensive regression suites, packages them into standard [Harbor 0.25.x](https://github.com/laude-institute/harbor) benchmark containers, and verifies task integrity through multi-stage empirical execution gates.

---

## 2. Verification-First Pipeline Architecture

Every candidate task created by Coding Task Factory progresses through a sequential, gated validation pipeline:

```
Target Repository (Pinned SHA)
  │
  ▼
[Stage 1] Repository Intake & Baseline Verification (Gate G0)
  │       Confirm clean checkout and 100% native test pass
  ▼
[Stage 2] Architecture Analysis & Feature Discovery
  │       AST inspection, public API review, candidate inventory
  ▼
[Stage 3] Candidate Specification & Scope Freeze
  │       Technical specification, non-transitivity & conflict semantics
  ▼
[Stage 4] Reference Solution & Feature Test Authoring
  │       Unified patch generation and comprehensive test suite
  ▼
[Stage 5] Empirical Verification Gates
  │       ├── Gate G1 (Negative / NOP Check): Unpatched code fails tests (API-surface absence or behavioral failure)
  │       ├── Gate G2 (Positive / Oracle Check): Patched code passes tests
  │       └── Gate G3 (Regression Check): Full existing test suite passes
  ▼
[Stage 6] Harbor Task Packaging & CI Validation
          Packaging task.toml, Docker environment, tests, and verifier
```

---

## 3. Current Implementation Status

To maintain technical credibility, all capabilities are explicitly classified into three operational tiers:

### VERIFIED (Implemented, Tested & Empirically Validated)
- **Repository Intake Engine:** Reusable production service (`src/task_factory/`) for immutable commit checkout, approved repository registry enforcement (`click`, `zod`, `jsoncpp`), strict 40-character hexadecimal commit validation, detached HEAD checkout verification, safe non-destructive workspace handling, atomic provenance emission, and CLI (`task-factory intake`). Validated by a deterministic unit test suite (`tests/unit/`).
- **Repository AST & Public API Analyzer (Python / Click):** Dedicated structural and API intelligence component (`src/task_factory/analyzers/`) providing standard-library Python AST parsing, symbol visibility resolution corroborated against `click/__init__.py` package exports, inheritance and decorator extraction, test file mapping, 7 cataloged extension points (Option, Parameter, Command, Group, Context, ParamType, OptionParser), prohibited-path assertion, atomic serialization to `workspace/analysis/click/<commit_sha>/analysis.json`, and CLI integration (`task-factory analyze`). Validated with 100% pass rate across dedicated unit tests and verified deterministic byte-for-byte serialization.
- **Feature Opportunity Discovery Engine (Python / Click):** Deterministic, evidence-backed capability gap discovery pipeline (`src/task_factory/discovery/`) consuming Phase 5A intake provenance and Phase 5B AST analysis. Extracts architectural signals, generates hypotheses, verifies baseline novelty against the clean pinned Click checkout, strictly rejects Candidate 1 overlaps (`CANDIDATE_1_OVERLAP`), already implemented features (`ALREADY_IMPLEMENTED`), cosmetic aliases (`NOT_SUBSTANTIVE`), and unbounded scopes (`UNBOUNDED_IMPLEMENTATION`). Computes an explainable 0–100 ranking score across 6 dimensions, serializes atomic JSON to `workspace/discovery/click/<commit_sha>/opportunities.json`, and integrates via CLI (`task-factory discover`).
- **Task Specification Generator (Python / Click):** Deterministic blueprint generation engine (`src/task_factory/specification/`) that converts validated Phase 5C feature opportunities into comprehensive, evidence-backed coding task specifications. Features strict input validation and provenance verification, stable fingerprint-based task IDs (zero timestamps, zero randomness), distinctness auditing against Candidate 1 and sibling specifications, and structured Click specification building (problem statements, limitations, expected behavior, requirements, verifiable acceptance criteria, grounded edge cases, scope boundaries, and risk reviews). Serializes atomic JSON to `workspace/task_specs/click/<commit_sha>/task_specs.json` and integrates via CLI (`task-factory generate-specs`). Validated across 130 comprehensive task factory unit tests.
- **Reference Solution Generator (Python / Click):** Modular engine (`src/task_factory/solutions/`) producing minimal, surgical, reproducible reference implementation patches against the pinned repository baseline (`934813e4d421071a1b3db3973c02fe2721359a6e`). Features pluggable repository adapters (`ClickSolutionAdapter`), strict input provenance validation, prohibited host path assertions, deterministic diff generation via `difflib.unified_diff`, and isolated patch application verification via disposable Git worktrees without touching the baseline intake checkout. Generates solution bundles (`implementation.patch`, `solution.json`, `validation.json`) and run reports (`solutions_report.json`) under `workspace/solutions/click/<commit_sha>/<task_id>/`. Integrates via CLI (`task-factory generate-solutions`). Validated across 175 comprehensive task factory unit tests.
- **Harbor 0.25.0 CI Smoke Test:** Automated GitHub Actions workflow (`.github/workflows/harbor_smoke_test.yml`) running a containerized Harbor 0.25.0 smoke-test task (`tasks/harbor_smoke_test/`) under Docker with an oracle agent (`harbor_smoke_test__U2EN3eE`), passing with reward `1.0`.
- **Click Candidate 1 Task Packaging & Remote CI Verification:** Fully packaged Harbor 0.25.x task (`tasks/click_mutually_exclusive_options/`) for Click 8.1.8 declarative `mutually_exclusive` option feature. Includes unified reference patch (`solution/implementation.patch`), 40-test regression and feature suite (`tests/test_mutually_exclusive.py`), zero Harbor lint findings, empirical G1 NOP classification (`API_SURFACE_ABSENCE`: 40 tests fail against unpatched Click baseline with `TypeError: Parameter.__init__() got an unexpected keyword argument 'mutually_exclusive'`), local Python 3.12 test validation (40 feature tests passed and 637 baseline regression tests passed against patched workspace), and containerized remote Harbor 0.25.0 Oracle validation in GitHub Actions (workflow run `46153522871` on `ubuntu-latest` using Docker; tested commit `650a1559d4790a65444e9e53e8aa921221edbaa8`, ancestor of `d8a342b`; trial `click_mutually_exclusive_options__xEM5uyy`; reward `1.0` in both `result.json` and raw verifier `reward.txt`; all 40 tests passed in 0.15s; smoke task Oracle also passed with reward `1.0`).
- **Workflow Verifier Test Harness:** Dedicated CI test harness (`tests/ci/test_workflow_verifier.py`) providing 31 positive and negative test cases verifying ISO-8601 UTC timestamp ordering, single-directory discovery, and strict reward extraction.
- **Click 8.1.8 Baseline Reproducibility:** Exact test collection of 650 items (637 passed, 12 skipped, 1 xfailed, 0 failed) verified against pinned commit `934813e4d421071a1b3db3973c02fe2721359a6e` under Python 3.12 (documented in `evidence/baseline.log` and `evidence/baseline_click.json`).
- **Target Repository Pinning:** Strict repository configuration schema (`config/repository.yaml`) enforcing 40-character commit SHAs, test framework specifications, and environment dependencies.

### ANALYZED (Researched, Specified & Documented)
- **Click Feature Opportunities:** Source-level architectural analysis of Click 8.1.8 (`03_Feature_Inventory.md`), identifying 4 candidates:
  - *Candidate 1:* Declarative Mutually Exclusive Options (`click.Option`).
  - *Candidate 2:* Mutually Inclusive / Dependent Options.
  - *Candidate 3:* Negatable Flags with Explicit Values.
  - *Candidate 4:* Deprecation Warning Lifecycle Metadata.
- **Candidate 1 Technical Specification:** Full architectural specification covering two-tier validation, non-transitive conflict graph semantics, `ParameterSource` presence detection, pre-prompt inspection, and error formatting contracts.
- **Local Candidate 1 Exploration:** Manual exploration of Candidate 1 conducted in local development workspace (`workspace/click/`, ignored from version control).

### PLANNED (Roadmap Architecture)
- **Automated Repository Intelligence Engine:** Automatic AST-based parsing and feature opportunity extraction without manual source inspection.
- **Automated Task Generator Pipeline:** End-to-end automated generation of reference patches, test suites, and task instructions from raw repository commits.
- **Multi-Repository Adapter Expansion:** Adapters for additional permitted competition repositories beyond Click.
- **Automated Harbor Packaging Engine:** Command-line exporter transforming verified local task artifacts into distributable Harbor packages.
- **Operator Metrics Dashboard:** Interactive user interface for inspecting task validation status, gate outcomes, and candidate inventories.

---

## 4. Repository Structure

```
coding-task-factory/
├── .github/
│   ├── workflows/
│   │   └── harbor_smoke_test.yml       # GitHub Actions CI workflow (9-step pipeline)
│   ├── ISSUE_TEMPLATE/                 # Structured bug and feature request templates
│   └── PULL_REQUEST_TEMPLATE.md        # Pull request verification checklist
├── config/
│   └── repository.yaml                 # Pinned target repository metadata and commit SHA
├── evidence/
│   ├── baseline.log                    # Verifiable raw test execution log for baseline Click
│   ├── baseline_click.json             # Structured pytest test collection inventory
│   └── click_mutually_exclusive_options_validation.json # Packaging & validation audit log
├── pyproject.toml                      # Standard packaging configuration and pytest options
├── src/
│   └── task_factory/                   # Core task factory engine
│       ├── __init__.py                 # Package exports
│       ├── __main__.py                 # CLI execution entry point
│       ├── analyzers/                  # Repository Intelligence AST & API analyzers
│       │   ├── __init__.py             # Analyzer exports
│       │   ├── base.py                 # BaseRepositoryAnalyzer ABC interface
│       │   ├── click_analyzer.py       # Click-specific AST & extension point analyzer
│       │   ├── models.py               # AST symbol and analysis inventory dataclasses
│       │   ├── python_ast.py           # Standard library AST file parser
│       │   └── serialization.py        # Deterministic JSON serialization and atomic writer
│       ├── discovery/                  # Feature Opportunity Discovery Engine
│       │   ├── __init__.py             # Discovery exports
│       │   ├── engine.py               # DiscoveryEngine pipeline orchestrator
│       │   ├── evidence.py             # Source and test evidence models
│       │   ├── models.py               # Discovery signals, opportunities, and reports
│       │   ├── novelty.py              # Baseline novelty verification and overlap rejection
│       │   ├── rules.py                # Deterministic capability hypothesis rules
│       │   ├── scoring.py              # Transparent 6-dimensional scoring model
│       │   ├── serialization.py        # Atomic report writer and JSON serializer
│       │   └── signals.py              # AST signal extractor
│       ├── specification/              # Phase 5D Task Specification Generator
│       │   ├── __init__.py             # Specification exports
│       │   ├── click_adapter.py        # Click-specific specification builder
│       │   ├── distinctness.py         # Distinctness analyzer & duplicate prevention
│       │   ├── fingerprint.py          # Deterministic task ID computation
│       │   ├── generator.py            # TaskSpecificationEngine orchestrator
│       │   ├── models.py               # Task specification schemas and dataclasses
│       │   ├── serialization.py        # Atomic specification writer & host-path protection
│       │   └── validator.py            # Strict input validation & provenance checker
│       ├── solutions/                  # Phase 5E Reference Solution Generator
│       │   ├── __init__.py             # Solution exports
│       │   ├── click_adapter.py        # Click-specific reference solution patch generator
│       │   ├── generator.py            # ReferenceSolutionEngine orchestrator
│       │   ├── models.py               # Solution schemas, metadata, and status dataclasses
│       │   ├── patch_builder.py        # Patch normalization, diff parsing, and SHA-256
│       │   ├── serialization.py        # Atomic bundle writer (implementation.patch, solution.json, validation.json)
│       │   └── validator.py            # Isolated worktree application & unauthorized file checker
│       ├── agent/                      # Phase 6D Conversational Terminal Agent
│       │   ├── __init__.py             # Agent exports
│       │   ├── actions.py              # Deterministic Action Registry & safety boundaries
│       │   ├── agent.py                # AgentSession and interactive REPL loop
│       │   └── providers.py            # Model provider interface (Mock & Gemini adapters)
│       ├── cli.py                      # task-factory command-line interface
│       ├── errors.py                   # Domain exceptions
│       ├── git.py                      # Isolated Git subprocess operations
│       ├── intake.py                   # Repository intake service and atomic provenance
│       ├── models.py                   # Data models and commit SHA validation
│       └── registry.py                 # Centralized approved repository registry
├── tasks/
│   ├── click_mutually_exclusive_options/ # Packaged Click 8.1.8 feature task (Candidate 1)
│   │   ├── environment/Dockerfile      # Container definition with pinned pytest==8.3.4
│   │   ├── solution/implementation.patch # Unified reference implementation patch
│   │   ├── solution/solve.sh           # Oracle reference solution applier
│   │   ├── tests/test_mutually_exclusive.py # 40-test feature and regression test suite
│   │   ├── tests/test.sh               # Harbor test verification script
│   │   ├── instruction.md              # Evaluated agent task instruction
│   │   └── task.toml                   # Harbor 0.25.x task definition (schema 1.4)
│   └── harbor_smoke_test/              # Minimal working Harbor 0.25.0 task package
│       ├── environment/Dockerfile      # Container definition
│       ├── solution/solve.sh           # Oracle reference solution
│       ├── tests/test.sh               # Task test verification script
│       ├── instruction.md              # Task instruction
│       └── task.toml                   # Harbor task definition
├── tests/
│   ├── ci/
│   │   └── test_workflow_verifier.py   # 31-case test harness for CI workflow verifier
│   └── unit/                           # 175 deterministic unit tests for task factory core
│       ├── test_cli.py
│       ├── test_commit_validation.py
│       ├── test_git_operations.py
│       ├── test_intake_service.py
│       ├── test_registry.py
│       ├── analyzers/                  # 18 unit tests for Phase 5B AST & API analyzer
│       │   ├── test_click_analyzer.py
│       │   ├── test_models.py
│       │   ├── test_python_ast.py
│       │   └── test_serialization.py
│       ├── discovery/                  # 27 unit tests for Phase 5C & 5C.1 Discovery Engine
│       │   ├── test_audit.py
│       │   ├── test_engine.py
│       │   ├── test_models.py
│       │   ├── test_novelty.py
│       │   ├── test_rules.py
│       │   ├── test_scoring.py
│       │   ├── test_serialization.py
│       │   └── test_signals.py
│       ├── specification/              # 34 unit tests for Phase 5D Specification Generator
│       │   ├── test_distinctness.py
│       │   ├── test_fingerprint.py
│       │   ├── test_generator.py
│       │   ├── test_serialization.py
│       │   └── test_validator.py
│       └── solutions/                  # 34 unit tests for Phase 5E Reference Solution Generator
│           ├── test_click_adapter.py
│           ├── test_generator.py
│           ├── test_models.py
│           ├── test_patch_builder.py
│           ├── test_serialization.py
│           └── test_validator.py
├── .gitignore                          # Excludes virtual environments, workspaces, and caches
├── requirements-ci.txt                 # Pinned dependencies for CI verifier (pyyaml==6.0.2)
├── 01_Complete_Project_Plan.md         # Internal architectural specification
├── 02_Phases_and_Roadmap.md            # Project milestone roadmap
├── 03_Feature_Inventory.md             # Click 8.1.8 candidate feature inventory
├── 04_Rules_Do_and_Donts.md            # Engineering invariants and strict rules
├── IMPLEMENTATION_PLAN.md              # Phase 0 implementation specification
├── PHASE_0_FINAL_VERIFICATION.md       # Empirical verification record for Phase 0
├── PROJECT_UNDERSTANDING.md            # Problem analysis and benchmark requirements
└── TECHNICAL_RISK_REGISTER.md          # 10 identified technical risks and mitigations
```

---

## 5. Technology Stack & Prerequisites

Supported and verified on the following toolchain:
- **Python:** 3.12 (CPython 3.12.14 verified)
- **Package Management:** `pip` or `uv`
- **Container Runtime:** Docker (required for Harbor containerized execution)
- **Benchmark Platform:** [Harbor 0.25.0](https://github.com/laude-institute/harbor)
- **Test Runner:** `pytest` (8.3.x)
- **Continuous Integration:** GitHub Actions (`ubuntu-latest`)

---

## 6. Installation & Local Verification

### Step 1: Clone Repository
```bash
git clone https://github.com/VedrajSingh21/coding-task-factory.git
cd coding-task-factory
```

### Step 2: Set Up Python Environment
```bash
python3.12 -m venv .venv
source .venv/bin/activate  # On Linux/macOS
```
*Note on Windows:* If script execution policy or Application Control restricts `.venv\Scripts\Activate.ps1`, you can invoke the virtual environment's Python executable directly:
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ci.txt
```
Otherwise, activate the environment and install dependencies:
```bash
pip install -r requirements-ci.txt
```

### Step 3: Run RepoMind Commands
Run repository intake, repository intelligence AST analysis, feature discovery, task specification generation, and quality validation orchestration directly through the console command `repomind` (or the backward-compatible alias `task-factory`). Commands automatically inherit settings from `config/task_factory.toml` (such as `default_repo`, workspace roots, tasks directories, and execution timeouts), which can be overridden with explicit CLI arguments or `--config-path`:
```bash
# 0. Conversational Terminal Agent (interactive REPL)
repomind
repomind chat

# 1. Take in an approved repository at an immutable commit (repo defaults to configured default_repo)
repomind intake --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 2. Analyze repository AST, public API surface, and extension points
repomind analyze --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 3. Discover substantive feature development opportunities
repomind discover --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 4. Generate structured, evidence-backed task specifications
repomind generate-specs --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 5. Generate minimal, reproducible reference implementation patches
repomind generate-solutions --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 6. Generate independent behavioral test suites
repomind generate-tests --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 7. List and inspect packaged benchmark tasks
repomind tasks list
repomind tasks info click_option_dependent

# 8. Execute unified quality gates across benchmark tasks
repomind validate

# 9. Inspect and validate configuration settings
repomind config show
repomind config validate

# 10. Self-documenting help system
repomind --help
repomind help intake
```

> **Full Documentation:** For detailed options, exit codes, and configuration schemas, refer to the [CLI Reference Guide](docs/CLI_REFERENCE.md).

> **Note on Task Specification Status:** Task specifications are generated blueprints. They are not verified benchmark tasks and have not passed reference-solution, feature-test, NOP/Oracle, regression, mutation, or blind-solver validation. Those validations occur in subsequent pipeline phases (Phase 5E Reference Solutions, Phase 5F Feature Tests, and Phase 6 Harbor Packaging).
>
> **Distinction Between Patch Generation and Behavioral Validation:** Clean patch application (`APPLIED_CLEANLY`) in an isolated temporary worktree verifies that a patch is structurally sound, conforms to allowed source file boundaries, and merges into the clean baseline without conflict. It does **not** prove behavioral correctness, feature test pass rates, regression avoidance, or benchmark gate passage. Behavioral feature test execution and Oracle validation are evaluated in Phase 5F and Phase 6.

### Step 4: Run the Workflow Verifier Harness
The repository includes a dedicated harness that validates the exact verification logic executed in GitHub Actions:
```bash
python tests/ci/test_workflow_verifier.py
```
*Expected Output:*
```
============================================================
Running Workflow Verifier Test Suite (31 cases)
============================================================
PASS: test_01_valid_trial_success
...
PASS: test_31_non_dir_child_rejected
============================================================
Ran 31 tests: 31 passed, 0 failed
Workflow verification logic verified against all cases.
============================================================
```

### Step 5: Run Harbor Smoke Test (Requires Docker)
If Docker is running locally and you wish to run the containerized Harbor smoke test, install Harbor alongside the pinned CI requirements to preserve `pyyaml==6.0.2` dependency integrity:
```bash
pip install harbor==0.25.0 -r requirements-ci.txt
harbor lint tasks/harbor_smoke_test
harbor run --agent oracle tasks/harbor_smoke_test
```

---

## 7. Community & Contribution

We welcome contributions focused on task verification methodology, repository adapters, and robust test harnesses.
- **Contributing Guidelines:** See [CONTRIBUTING.md](CONTRIBUTING.md).
- **Code of Conduct:** See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- **Security Policy:** See [SECURITY.md](SECURITY.md).
- **Change History:** See [CHANGELOG.md](CHANGELOG.md).

---

## 8. License

MIT License — see [LICENSE](LICENSE).
