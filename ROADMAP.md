# Workee — Engineering Roadmap

**Document Status:** Active Source of Truth  
**Ordering Principle:** Stabilize existing core -> Local project & AST foundation -> Developer intelligence -> Conversational AI CTO -> Simulated audience -> Reproducible task packaging.

---

## Phase 1: Foundation (Stabilization, Local Access, Tech Detection & AST)

**Objective:** Enable Workee to inspect any local repository, detect its environment/tech stack/versions, and build a verified structural/AST understanding without requiring the Click-only benchmark registry.

- **Existing Reusable Components:**
  - `src/task_factory/git.py`, `errors.py`, `config.py`
  - `src/task_factory/analyzers/python_ast.py`, `analyzers/models.py`, `analyzers/base.py`
  - `src/task_factory/agent/workspace.py`, `agent/repo_intelligence.py`
- **Required Modifications:**
  - Decouple `config.py` from `is_approved_repository` requirement so local paths and arbitrary projects are valid.
  - Split `cli.py` (1,717 lines) into modular command handlers and remove duplicate `config validate` logic.
  - Consolidate duplicated path-sanitization/redaction helpers across `*/serialization.py`.
  - Generalize `BaseRepositoryAnalyzer` / `RepositoryIndex` for arbitrary local Python projects (removing the 120-module cap or prioritizing entrypoints/packages cleanly).
  - Resolve Windows/sandbox test fragility in `tests/unit/validation/test_g4_linux_preflight.py` (skip/mark POSIX-only bash checks cleanly when MSYS bash is unavailable).
- **Phase 1 Task 01 (Completed):** Implemented `src/task_factory/intelligence/` (`FilesystemScanner`, `TechDetector`, `PythonLanguageAnalyzer`, `ProjectScanner`, `ProjectExplainer`) and CLI commands `workee scan [path]` and `workee explain [path]`.
- **Phase 1 Cleanup (Completed):** Decoupled `config.py` with `WorkeeLocalConfig` / `load_workee_config()` (supporting `.workee.toml` and `require_approved_repo=False`), extracted CLI command handlers into `src/task_factory/cli_handlers.py`, and removed duplicated `config validate` logic.
- **Dependencies:** None (pure Python standard library + existing `git.py` / `tomllib`).
- **Tests:** Unit tests for arbitrary local repo scanning, tech-version detection, and non-Click Python AST analysis.
- **Acceptance Criteria:**
  - `workee analyze .` (or `workee inspect .`) runs on any local Python repository without `click` or `intake` errors.
  - Accurate detection of Python version, package manager, test framework, and module/symbol ASTs.
  - Note: Only Python AST parsing is claimed until additional language adapters are implemented and tested.

---

## Phase 2: Developer Intelligence (Code Quality, Test Generation, Gaps & Discovery)

**Objective:** Deliver deterministic code-quality checks, automated test generation/execution, technical gap analysis, and real-world feature discovery for local projects.

- **Existing Reusable Components:**
  - `analyze_repository_improvements` (`agent/repo_intelligence.py`)
  - `validation/taxonomy.py`, `validation/mutation.py` (`DiffScopedMutationEngine`)
  - `discovery/models.py`, `solutions/patch_builder.py` (ephemeral worktree pattern)
- **Required Modifications:**
  - Unify duplicated worktree + `pytest` execution logic (`feature_tests/runner.py` vs `validation/gates/g1_nop.py`, `g2_oracle.py`) into a shared local test runner.
  - Decouple `discovery/` and `validation/taxonomy.py` from Click-only rules when operating in local-project mode.
- **Phase 2 Task 01 (Completed):** Implemented `workee quality [target]` (`src/task_factory/intelligence/quality.py`, `github_ingest.py`, `js_analyzer.py`, `llm_reviewer.py`, `patch_verifier.py`) with optional Gemini & GitHub Models (`copilot`) providers.
- **Phase 2 Task 02 (Completed):** Implemented `workee test-gen [path]` (`src/task_factory/intelligence/test_gen.py`) for AST-driven `pytest` generation and sandboxed/local execution.
- **Phase 2 Task 03 (Completed):** Implemented `workee gaps [target]` (`src/task_factory/intelligence/gaps_and_features.py`) for technical gap analysis and real-world feature discovery.
- **Dependencies:** Phase 1 (`ProjectUnderstandingEngine`, `EnvironmentDetector`).
- **Tests:** Unit + integration tests against sample local Python repos (including intentional code smells and failing/passing generated tests).
- **Acceptance Criteria:**
  - Workee produces a severity-ranked code-quality & technical-gap report with verified file/line citations.
  - Generated tests execute in an isolated/local environment and report real `pytest` outcomes without fabricated results.

---

## Phase 3: Conversational Experience (AI CTO, Context & Permissions)

**Status:** Completed — Implemented `workee cto [target]` (`handle_cto`), `AgentSession` active-target session memory (`active_target_label`, `active_target_context`, `[Active Target Context]` injection into system instruction), and CTO follow-up routing in `MockProvider`.

**Objective:** Elevate the existing terminal agent into a cohesive Conversational AI CTO with rich project context, clean tool routing, and strict permission controls.

- **Existing Reusable Components:**
  - `agent/agent.py` (`AgentSession`), `agent/providers.py` (`GeminiProvider`, `MockProvider`)
  - `agent/actions.py` (`ActionRegistry`), `agent/retrieval.py` (`ContextRetriever`)
  - `agent/knowledge.py`, `knowledge_models.py`
- **Required Modifications:**
  - Update `knowledge_packs.py`, `intent.py`, and `MockProvider` to replace Track 1 / Click-factory assumptions with AI CTO & local-project intelligence.
  - Replace `agent/progress.py` (currently Click 7-stage pipeline only) with a general project-readiness/health evaluator.
  - Register Phase 1 & Phase 2 capabilities (`analyze_local`, `check_quality`, `generate_local_tests`, `gap_analysis`, `discover_features`) in `ActionRegistry`.
  - Keep legacy benchmark-factory tools isolated behind an explicit `--mode benchmark` or `tasks` namespace.
- **New Modules:** None required (refactor existing `agent/` modules).
- **Dependencies:** Phases 1 & 2.
- **Tests:** `test_agent*.py` scenarios covering CTO Q&A, tool calls, `[y/N]` confirmation gates, path confinement, and `MockProvider` + optional `GeminiProvider`.
- **Acceptance Criteria:**
  - `workee` / `workee chat` answers architecture, weakness, priority, test-failure, and feature questions grounded in the active local repo.
  - Mutating actions fail closed without interactive confirmation; secrets and host paths remain redacted.

---

## Phase 4: Product Evaluation (AI-Simulated Audience & UX Testing)

**Objective:** Enable Workee to simulate target user personas and evaluate a project's usefulness, workflows, and adoption barriers—with strict epistemic separation from real user testing.

- **Existing Reusable Components:**
  - `AgentSession` / `GeminiProvider` / `MockProvider`
  - `knowledge_models.py` (`EpistemicStatus`)
  - Phase 1 `ProjectUnderstandingEngine`
- **Required Modifications:**
  - Add `SIMULATED` epistemic classification alongside `CONFIRMED`, `INFERRED`, and `UNKNOWN`.
- **Status:** Completed — Implemented `SimulatedAudienceEngine` (`src/task_factory/intelligence/audience.py`), CLI command `workee audience [target]`, and `simulate_audience` agent tool with strict `[SIMULATED]` epistemic tagging.
- **Dependencies:** Phases 1 & 3.
- **Tests:** Schema, labeling, and epistemic-boundary tests ensuring simulated feedback is always tagged `[SIMULATED]` and never mixed with verified `pytest` results.
- **Acceptance Criteria:**
  - `workee audience` (or CTO agent invocation) generates relevant personas and actionable UX/product recommendations with explicit `[SIMULATED]` disclaimers.

---

## Phase 5: Development Automation (Reproducible Task Packages)

**Status:** Completed — Implemented `TaskPackageBuilder` (`src/task_factory/intelligence/packager.py`) and `workee package [target]` emitting `instruction.md`, `task.toml`, `solution/`, `tests/`, `environment/`, and `provenance.json`.

**Objective:** Generate complete, reproducible development task packages for any recommended improvement or fix—suitable for real-world engineering workflows as well as benchmark evaluation.

- **Existing Reusable Components:**
  - `specification/`, `solutions/patch_builder.py`, `validation/` (gate abstraction, `DiffScopedMutationEngine`), `tasks/click_*` (reference package structure).
- **Required Modifications:**
  - Generalize task package schemas (`instruction.md`, `solution/`, `tests/`, `environment/`, `task.toml` / `task.yaml`, acceptance criteria, provenance) beyond Harbor 0.25.x + Click-only constraints.
- **New Modules:**
  - `TaskPackageBuilder` (assembles reproducible task packages from Phase 2/3/4 findings and validates them in an isolated worktree or container).
- **Dependencies:** Phases 1, 2, and 3.
- **Tests:** End-to-end package generation + validation tests on a local Python repository.
- **Acceptance Criteria:**
  - Given a discovered gap or CTO recommendation, Workee can emit a self-contained task package whose `tests/` fail before `solution/` and pass after `solution/` in a reproducible environment.
