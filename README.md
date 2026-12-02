# Workee (Coding Task Factory)

A unified repository intelligence, feature discovery, task engineering, and verification-first benchmark task factory framework.

Primary Executable: `workee`<br>
Backward-Compatible Aliases: `repomind`, `task-factory`<br>
Python Distribution Package: `coding-task-factory` (`src/task_factory/`)

---

## 1. Overview & Problem Statement

Modern coding-agent benchmarks (such as SWE-bench, HumanEval, and synthetic problem sets) face three critical bottlenecks:
1. **Benchmark Data Contamination:** Public training datasets frequently memorize existing evaluation sets, inflating reported model reasoning abilities.
2. **Brittle Synthetic Problems:** Synthetic puzzles fail to replicate the architectural depth, multi-file interactions, and backwards-compatibility constraints of mature codebases.
3. **Flawed Evaluation Harnesses:** Many benchmark tasks suffer from underspecified instructions, weak test suites that allow vacuous passes, or unpinned dependencies that break over time.

**Workee** (originally built under Coding Task Factory / RepoMind) addresses these limitations by establishing a reproducible, verification-first pipeline. Rather than generating static puzzle tasks, the factory anchors on established open-source repositories at exact, pinned Git commits. It identifies substantive, previously unimplemented feature opportunities, develops reference solutions and comprehensive regression suites, packages them into standard [Harbor 0.25.x](https://github.com/laude-institute/harbor) benchmark containers, and verifies task integrity through multi-stage empirical execution gates.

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
[Stage 5] Empirical Verification Gates (G0–G6)
  │       ├── G0 (Baseline Integrity): Unmodified repo passes full baseline suite
  │       ├── G1 (Negative / NOP Check): Unpatched code fails feature tests behaviorally
  │       ├── G2 (Positive / Oracle Check): Patched code passes feature + regression tests
  │       ├── G3 (Diff-Scoped Mutation Testing): Optional; NOT_RUN by default; uses DiffScopedMutationEngine when enabled
  │       ├── G4 (Blind Solver Validation): Optional; fail-closed Linux Docker isolation
  │       ├── G5 (Feature Novelty): Verifies behavior is absent in baseline
  │       └── G6 (Task Distinctness): Prevents duplicate or cosmetic variants
  ▼
[Stage 6] Harbor 0.25.x Packaging & CI Certification
          Harbor task.toml, Dockerfiles, tests, CI smoke runner, and G4 Docker certification
```

---

## 3. Current Implementation Status

To maintain technical credibility, all capabilities are explicitly classified into operational tiers with precise evidence boundaries:

### VERIFIED (Implemented, Tested & Empirically Validated)
- **Repository Intake Engine:** Reusable production service (`src/task_factory/intake.py`) for immutable commit checkout, approved repository registry enforcement (`click`, `zod`, `jsoncpp`), strict 40-character hexadecimal commit validation, detached HEAD checkout verification, safe non-destructive workspace handling, atomic provenance emission, and CLI (`workee intake` / aliases `repomind intake`, `task-factory intake`).
- **Repository AST & Public API Analyzer (Python / Click):** Dedicated structural and API intelligence component (`src/task_factory/analyzers/`) providing standard-library Python AST parsing, symbol visibility resolution corroborated against `click/__init__.py` exports, inheritance/decorator extraction, test file mapping, 7 cataloged extension points, atomic serialization to `workspace/analysis/click/<commit_sha>/analysis.json`, and CLI integration (`workee analyze`).
- **Feature Opportunity Discovery Engine (Python / Click):** Deterministic capability-gap discovery (`src/task_factory/discovery/`) extracting architectural signals, verifying baseline novelty against the pinned Click checkout, rejecting overlaps/duplicates/cosmetic edits, scoring opportunities across 6 dimensions, and writing `workspace/discovery/click/<commit_sha>/opportunities.json` (`workee discover`).
- **Task Specification, Solution & Feature Test Synthesis (Python / Click):** Blueprint generation (`src/task_factory/specification/` -> `workee generate-specs`), minimal surgical diff generation (`src/task_factory/solutions/` -> `workee generate-solutions`), and behavioral test synthesis (`src/task_factory/feature_tests/` -> `workee generate-tests`) emitting structured intermediate artifacts for `3` automated Click specs under `workspace/`.
- **Substantive Benchmark Task Portfolio (5 Packaged Harbor 0.25.x Tasks — 97 Feature Tests in Local Working Tree; 86 on Remote `origin/main` `22e9fff`):**
  1. `tasks/click_mutually_exclusive_options/`: Declarative `mutually_exclusive` parameter validation across command options (`42` pytest tests locally; `40` on `origin/main`).
  2. `tasks/click_option_dependent/`: Parameter dependency validation via `depends_on` / `requires` prerequisite options (`15` pytest tests locally; `12` on `origin/main`).
  3. `tasks/click_deprecation_metadata/`: Formal `deprecated` parameter lifecycle metadata, warning emissions, and formatted help output (`9` pytest tests locally; `7` on `origin/main`).
  4. `tasks/click_group_fuzzy_suggestion/`: Intelligent did-you-mean fuzzy command suggestions upon typo invocation on `click.Group` (`8` pytest tests locally; `7` on `origin/main`).
  5. `tasks/click_duration_type/`: First-class `Duration` (`DurationParamType`) supporting ISO-8601, compound durations, and unit suffixes converting to `datetime.timedelta` (`23` pytest tests locally; `20` on `origin/main`).
  *Portfolio Status & Synchronization Distinction:* The **local working tree** contains **97 AST-discovered feature tests** across these 5 packages (not yet pushed to remote `main`). On remote `origin/main` (`22e9fffa4e87ade3d51bd773efc2712dd21f150b`), these 5 packages (`86` feature tests) plus `tasks/harbor_smoke_test` passed historical Ubuntu CI (`46853108215`: `harbor lint`, `G0`/`G1`/`G2`/`G5`/`G6`, and live containerized Harbor `oracle` runs with `reward = 1.0`).
- **Validation Gates & G4 Linux Docker Certification:**
  - Unified multi-gate validation (`workee validate`) executes mandatory gates `G0` (Baseline Integrity), `G1` (NOP), `G2` (Oracle), `G5` (Feature Novelty), and `G6` (Task Distinctness), plus optional `G3` (Diff-Scoped Mutation Testing — disabled / `NOT_RUN` by default; attaches the built-in `DiffScopedMutationEngine` from `src/task_factory/validation/mutation.py` when `--enable-mutation-testing` is passed) and `G4` (Blind Solver Validation — `--enable-blind-solver`, failing closed without Linux Docker isolation).
  - Historical G4 Live Linux Docker Certification (`workee certify-g4` / `repomind certify-g4` / `scripts/certify_g4_docker.py` / `.github/workflows/g4-linux-certification.yml`) verified **11/11 checks `PASS`** (`status = PASS`, `execution_mode = LIVE_DOCKER`, `live_certification_verified = true`, Run [`46854964373`](https://github.com/VedrajSingh21/workee/actions/runs/46854964373) on baseline commit `22e9fffa4e87ade3d51bd773efc2712dd21f150b`).
- **Conversational Agent & Layered Knowledge Extensions:**
  - Terminal agent (`workee`, `workee chat`, `workee agent`; aliases `repomind`, `task-factory`) defaults to the offline deterministic `mock` provider (`MockProvider`); explicit Gemini usage (`--provider gemini`, `WORKEE_PROVIDER=gemini`, or `REPOMIND_PROVIDER=gemini`) requires `GEMINI_API_KEY` and fails closed with no silent fallback.
  - Enforces workspace path confinement in `inspect_workspace` / `review_workspace`, overwrite protection for `validate_tasks`, `[y/N]` confirmation on state-modifying actions, layered local knowledge packs (`workee knowledge`), and AST repository indexing.
- **Infrastructure Smoke Test & Historical Remote CI (`Harbor 0.25 Smoke Test Runner`):**
  - `tasks/harbor_smoke_test/`: Minimal container verification task under Harbor 0.25.x.
  - `.github/workflows/harbor_smoke_test.yml`: Full Ubuntu CI pipeline verified historically on `22e9fff` in Run [`46853108215`](https://github.com/VedrajSingh21/workee/actions/runs/46853108215) (`31/31` workflow verifier invariants, `390 passed, 2 skipped` unit tests, `5/5` quality validation orchestration, `6/6` Harbor lints, and `6/6` containerized Harbor `oracle` executions with `reward = 1.0`).
- **Current Local Verification Status:**
  - Verified on current local working tree: `523 passed, 1 skipped` (`tests/unit`, `tests/ci/test_workflow_verifier.py`, and `tests/integration/test_factory_pipeline_integration.py` on Python 3.12 + `pytest 8.3.4`; live Gemini API turn skipped without `GEMINI_API_KEY`) and `workee config validate` (`repomind config validate`) exits `0`.
  - Isolated `pytest>=9.0.3` verification (`pytest 9.2.0` on Python 3.12.14) verified `31/31` workflow verifier checks and `5/5 ALL_PASSED` across both `validate` and `validate --enable-mutation-testing` (`G3` scores `0.8333`–`1.0000`).
  - Historical pre-Phase-3 local G3 remediation run (`val_20261202_g3_remediation`, `2026-12-01`) passed `5/5` tasks (`0.8333`–`1.0000`) with `DiffScopedMutationEngine`; remote CI/Harbor Oracle (`6/6`) and G4 Linux Docker re-runs are verified per commit SHA in GitHub Actions.
- **Click 8.1.8 Baseline Reproducibility:** Exact test collection of `650` items (`637 passed, 12 skipped, 1 xfailed, 0 failed`) verified against pinned commit `934813e4d421071a1b3db3973c02fe2721359a6e` (`evidence/baseline.log`, `evidence/baseline_click.json`).
- **Target Repository Pinning:** Repository metadata (`config/repository.yaml`) and runtime defaults (`config/task_factory.toml`) enforce 40-character commit SHAs.

### SCOPE & CAPABILITY BOUNDARIES
- **Backend Implementation Focus:** Full static AST analysis, automated opportunity discovery, specification generation, patch synthesis, and test synthesis are implemented specifically for Python (`click`). While `src/task_factory/registry.py` approves `zod` and `jsoncpp` for intake/commit-pinning rules, automated generation/validation adapters for Zod and JsonCpp are not implemented.
- **Automated Synthesis vs. Curated Packages:** `workee generate-specs`, `generate-solutions`, and `generate-tests` emit intermediate artifacts for `3` Click specs into `workspace/`; CLI does not expose an automated `package` command to assemble full Harbor `tasks/<id>/` directories directly.
- **Offline Provider & Optional Gemini Usage:** The deterministic `mock` agent provider runs completely offline as the default for `repomind`, `repomind chat`, and `repomind agent`. Explicit Gemini selection (`--provider gemini`, `REPOMIND_PROVIDER=gemini`, or live G4 blind-solver runs) requires `GEMINI_API_KEY` and fails closed without silent fallback; no live `GEMINI_API_KEY` blind-solve benchmark pass has been executed across the 5 tasks (historical G4 live Docker certification `46854964373` verified container/isolation invariants using `MockBlindSolver`).
- **G3 Mutation Testing Behavior:** `MutationTestingGate` marks `G3` as `NOT_RUN` by default. In the local working tree, passing `--enable-mutation-testing` runs the built-in AST `DiffScopedMutationEngine` (`src/task_factory/validation/mutation.py`); if no engine is attached when enabled, G3 fails closed as `BLOCKED`. (On remote `origin/main` `22e9fff`, `mutation.py` is not yet synchronized.)

---

## 4. Repository Structure

```
workee/
├── .github/
│   ├── workflows/
│   │   ├── g4-linux-certification.yml  # Manual live Linux Docker G4 certification workflow
│   │   └── harbor_smoke_test.yml       # GitHub Actions CI workflow (27-step smoke & oracle suite)
│   ├── ISSUE_TEMPLATE/                 # Structured bug and feature request templates
│   └── PULL_REQUEST_TEMPLATE.md        # Pull request verification checklist
├── config/
│   ├── repository.yaml                 # Pinned target repository metadata and commit SHA
│   └── task_factory.toml               # Default workspace, intake, tasks, and timeout config
├── docker/
│   └── g4/Dockerfile.g4                # Scrubbed UID 65534 G4 sandbox container image
├── docs/
│   ├── CLI_REFERENCE.md                # Full CLI options, flags, and configuration precedence
│   ├── G4_LINUX_CERTIFICATION_HANDOFF.md
│   ├── G4_LINUX_DOCKER_CERTIFICATION.md
│   └── INSTALLATION.md                 # Clean-environment installation & setup guide
├── scripts/
│   ├── build_g4_image.py               # Deterministic G4 image builder + digest provenance
│   ├── certify_g4_docker.py            # 11-check live Linux Docker certification runner
│   └── preflight_g4_linux.sh           # Host OS/Python/Docker/digest preflight script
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
│       ├── feature_tests/              # Phase 5F Independent Behavioral Test Synthesis
│       ├── validation/                 # G0–G6 validation engine, G4 sandbox & certification harness
│       │   ├── gates/                  # G0..G6 gate implementations
│       │   ├── blind_*.py              # Zone-0/Zone-1 G4 isolation & verification modules
│       │   ├── g4_certification.py     # 11-check live Linux Docker certification harness
│       │   └── mutation.py             # Diff-scoped AST mutation engine (local working tree)
│       ├── agent/                      # Conversational Terminal Agent & Knowledge System
│       │   ├── __init__.py             # Agent & knowledge exports
│       │   ├── actions.py              # Deterministic ActionRegistry, path confinement & overwrite guards
│       │   ├── agent.py                # AgentSession and interactive REPL loop
│       │   ├── intent.py               # Conversational intent & entity analyzer (local)
│       │   ├── knowledge.py            # Layered local KnowledgeBase manager (local)
│       │   ├── knowledge_models.py     # Knowledge records, epistemic status & redaction (local)
│       │   ├── knowledge_packs.py      # Authoritative Track 1 product & engineering packs (local)
│       │   ├── providers.py            # Model provider interface (Mock default & optional Gemini)
│       │   ├── repo_intelligence.py    # Static AST RepositoryIndex & improvement review (local)
│       │   ├── retrieval.py            # Hybrid ContextRetriever (local)
│       │   └── workspace.py            # Safe workspace state detection & inspection (local)
│       ├── cli.py                      # workee / repomind / task-factory command-line interface
│       ├── errors.py                   # Domain exceptions
│       ├── git.py                      # Isolated Git subprocess operations
│       ├── intake.py                   # Repository intake service and atomic provenance
│       ├── models.py                   # Data models and commit SHA validation
│       └── registry.py                 # Centralized approved repository registry
├── tasks/
│   ├── click_mutually_exclusive_options/ # Packaged Click feature task (42 tests local; 40 on origin/main)
│   ├── click_option_dependent/         # Packaged Click feature task (15 tests local; 12 on origin/main)
│   ├── click_deprecation_metadata/     # Packaged Click feature task (9 tests local; 7 on origin/main)
│   ├── click_group_fuzzy_suggestion/   # Packaged Click feature task (8 tests local; 7 on origin/main)
│   ├── click_duration_type/            # Packaged Click feature task (23 tests local; 20 on origin/main)
│   └── harbor_smoke_test/              # Infrastructure container smoke test package
├── tests/
│   ├── ci/
│   │   └── test_workflow_verifier.py   # 31-case test harness for CI workflow verifier
│   ├── integration/
│   │   └── test_factory_pipeline_integration.py # End-to-end factory pipeline tests
│   └── unit/                           # Unit suites (523 passed, 1 skipped locally incl. CI/integration; 390+2 in CI 46853108215)
│       ├── test_cli.py
│       ├── test_commit_validation.py
│       ├── test_git_operations.py
│       ├── test_intake_service.py
│       ├── test_registry.py
│       ├── analyzers/                  # AST & API analyzer tests
│       │   ├── test_click_analyzer.py
│       │   ├── test_models.py
│       │   ├── test_python_ast.py
│       │   └── test_serialization.py
│       ├── discovery/                  # Discovery Engine tests
│       │   ├── test_audit.py
│       │   ├── test_engine.py
│       │   ├── test_models.py
│       │   ├── test_novelty.py
│       │   ├── test_rules.py
│       │   ├── test_scoring.py
│       │   ├── test_serialization.py
│       │   └── test_signals.py
│       ├── specification/              # Task Specification Generator tests
│       │   ├── test_distinctness.py
│       │   ├── test_fingerprint.py
│       │   ├── test_generator.py
│       │   ├── test_serialization.py
│       │   └── test_validator.py
│       ├── solutions/                  # Reference Solution Generator tests
│       │   ├── test_click_adapter.py
│       │   ├── test_generator.py
│       │   ├── test_models.py
│       │   ├── test_patch_builder.py
│       │   ├── test_serialization.py
│       │   └── test_validator.py
│       ├── feature_tests/              # Behavioral feature test generator tests
│       └── validation/                 # G0–G6 gate, G4 sandbox, and Linux certification tests
├── workspace/
│   ├── .gitkeep                        # Preserves workspace root directory on fresh clone
│   └── intake/.gitkeep                 # Preserves intake directory for config validate
├── .gitignore                          # Excludes virtual environments, runtime outputs, and caches
├── requirements-ci.txt                 # CI test dependencies (PyYAML==6.0.2, pytest>=9.0.3, google-genai>=1.0.0)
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
- **Test Runner:** `pytest` (`8.3.4` verified locally and in task Dockerfiles; `requirements-ci.txt` specifies `pytest>=9.0.3` pending isolated CI/local verification)
- **Continuous Integration:** GitHub Actions (`ubuntu-latest`)

---

## 6. Installation & Local Verification

### Step 1: Clone Repository
```bash
git clone https://github.com/VedrajSingh21/workee.git
cd workee
```

### Step 2: Set Up Python Environment
```bash
python3.12 -m venv .venv
source .venv/bin/activate  # On Linux/macOS
```
*Note on Windows:* If script execution policy or Application Control restricts `.venv\Scripts\Activate.ps1`, you can invoke the virtual environment's Python executable directly:
```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```
Otherwise, activate the environment and install package dependencies:
```bash
pip install -e ".[dev]"
```

### Step 3: Run Workee Commands
Run repository intake, repository intelligence AST analysis, feature discovery, task specification generation, and quality validation orchestration directly through the primary console command `workee` (or backward-compatible aliases `repomind` and `task-factory`). Commands automatically inherit settings from `config/task_factory.toml` (such as `default_repo`, workspace roots, tasks directories, and execution timeouts), which can be overridden with explicit CLI arguments or `--config-path`:
```bash
# 0. Conversational Terminal Agent (interactive REPL)
workee
workee chat

# 1. Take in an approved repository at an immutable commit (repo defaults to configured default_repo)
workee intake --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 2. Analyze repository AST, public API surface, and extension points
workee analyze --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 3. Discover substantive feature development opportunities
workee discover --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 4. Generate structured, evidence-backed task specifications
workee generate-specs --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 5. Generate minimal, reproducible reference implementation patches
workee generate-solutions --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 6. Generate independent behavioral test suites
workee generate-tests --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 7. List and inspect packaged benchmark tasks
workee tasks list
workee tasks info click_option_dependent

# 8. Execute unified quality gates (G0, G1, G2, G5, G6; optional G3/G4) across benchmark tasks
workee validate
workee validate --enable-mutation-testing   # Enables diff-scoped G3 mutation testing

# 9. Inspect, search, and maintain the local knowledge base & repository index
workee knowledge stats
workee knowledge search "quality gates"
workee knowledge rebuild-index

# 10. Run live Linux Docker runtime certification for G4 (Linux Docker host)
workee certify-g4 --intake-dir workspace/intake/click --build-image --base-image-digest "$BASE_IMAGE_DIGEST"

# 11. Inspect and validate configuration settings
workee config show
workee config validate

# 12. Self-documenting help system
workee --help
workee help intake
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
If Docker is running locally and you wish to run the containerized Harbor smoke test, install Harbor alongside `requirements-ci.txt` (`PyYAML==6.0.2`, `pytest>=9.0.3`, `google-genai>=1.0.0`):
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
