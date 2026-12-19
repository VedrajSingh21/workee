# Workee — Current State Audit

**Audit Date:** 2026-12-18  
**Scope:** Complete local inspection of `src/task_factory/`, `config/`, `tests/`, `tasks/`, `docs/`, and root planning documents.

---

## 1. Executive Summary

Workee currently has a **well-tested, modular Python codebase** (`72` Python modules in `src/task_factory/`) originally built for the **Innodata AI Hackathon (Coding Task Factory)** targeting pinned `pallets/click` commits and Harbor 0.25.x benchmark packages.

While the **conversational agent, knowledge system, workspace indexing, Python AST parser, and validation/mutation engines** provide a strong reusable foundation, **most pipeline commands (`intake`, `analyze`, `discover`, `generate-specs`, `generate-solutions`, `generate-tests`, `validate`) are currently hardcoded to `click` and the approved benchmark registry**. Local-first arbitrary-repo workflows, multi-language AST adapters, local tech/version detection, and AI-simulated audience evaluation are not yet implemented.

### Baseline Test Run Observed During Audit
Running `.venv\Scripts\python.exe -m pytest -q tests/unit tests/ci/test_workflow_verifier.py` in this Windows environment produced:
- **494 passed, 1 skipped, 18 failed** (6m 28s).
- **14 failures** in `tests/unit/validation/test_g4_linux_preflight.py`: `bash.exe` failed with MSYS2 `NtCreateDirectoryObject` error `0xC0000022` in the Windows sandbox.
- **4 failures** in `tests/unit/validation/test_validation_cli.py` (3) and `tests/unit/validation/test_validation_engine.py` (1): Gate `G0` failed because local `workspace/intake/click` baseline state was absent/unprepared in the sandboxed run (and one test expected `DOCKER_ERROR` vs `INFRASTRUCTURE_ERROR`).
- **1 skipped**: Live Gemini API integration test (no `GEMINI_API_KEY` set).

---

## 2. Implementation Inventory

| Capability / Subsystem | Classification | Relevant Source Files | Existing Tests | Actual Functionality & Limitations | Reusability for New Workee |
|---|---|---|---|---|---|
| **CLI Entrypoint & Subcommands** | **REQUIRES REFACTORING** | `src/task_factory/cli.py` (1,717 lines), `src/task_factory/__main__.py` | `tests/unit/test_cli.py`, `test_cli_config_integration.py` | `argparse` CLI (`workee`, `repomind`, `task-factory`). Mixes parsing, orchestration, and formatting; duplicates `config validate` twice; hardcodes `click` in pipeline commands. | **High** (structure/flags), **Refactor** (split monolithic file, decouple from `click`). |
| **Config & Git Utilities** | **IMPLEMENTED & VERIFIED** (Git) / **REQUIRES REFACTORING** (Config) | `src/task_factory/config.py`, `src/task_factory/git.py`, `src/task_factory/errors.py`, `src/task_factory/models.py` | `test_config.py`, `test_git_operations.py`, `test_commit_validation.py` | `git.py` runs `shell=False` with timeouts & credential redaction. `config.py` has TOML precedence but rejects unknown keys and non-approved repo IDs. | **High** (`git.py`, `errors.py`, TOML precedence pattern). |
| **Approved Registry & Intake** | **LEGACY / NO LONGER PRIMARY** | `src/task_factory/registry.py`, `src/task_factory/intake.py` | `test_registry.py`, `test_intake_service.py` | Hardcodes 3 repos (`click`, `zod`, `jsoncpp`) and requires 40-char pinned SHA checkout into `workspace/intake/`. Rejects arbitrary local folders. | **Low** for local-first mode (keep for benchmark mode; add local folder adapter). |
| **Python AST Parser** | **IMPLEMENTED & VERIFIED** | `src/task_factory/analyzers/python_ast.py`, `analyzers/models.py`, `analyzers/base.py` | `tests/unit/analyzers/test_python_ast.py`, `test_models.py`, `test_serialization.py` | Zero-execution `ast.parse` up to 2 MB; extracts imports, classes, methods, full signatures, decorators, docstrings, `PUBLIC`/`INTERNAL` visibility. Python only. | **Very High** — core building block for Feature #6. |
| **Click Repository Analyzer** | **LEGACY / NO LONGER PRIMARY** | `src/task_factory/analyzers/click_analyzer.py` | `tests/unit/analyzers/test_click_analyzer.py` | Walks `src/click`, checks `click/__init__.py` exports, emits 7 hardcoded Click `ExtensionPointInfo` objects. | **Low** (Click-specific; replace/complement with generic local project analyzer). |
| **Feature Discovery Engine** | **LEGACY / NO LONGER PRIMARY** | `src/task_factory/discovery/` (`engine.py`, `signals.py`, `rules.py`, `novelty.py`, `scoring.py`, `models.py`) | `tests/unit/discovery/` (8 files) | Fails unless `repository_id == "click"`. Evaluates 7 hardcoded Click hypotheses with hardcoded line-range citations and scores. | **Low** as-is; scoring/novelty model patterns can inform generic Feature #7. |
| **Specification, Solution & Test Synthesis** | **LEGACY / NO LONGER PRIMARY** | `src/task_factory/specification/`, `src/task_factory/solutions/`, `src/task_factory/feature_tests/` | `tests/unit/specification/` (5), `solutions/` (6), `feature_tests/` (2) | Hardcoded to `click` (`934813e4...`) and 3 Click `opp_id`s. `PatchBuilder` / `SolutionPatchValidator` safely test patches in ephemeral `git worktree`s. | **Medium** for `PatchBuilder` / worktree patch verification; **Low** for Click templates. |
| **Validation Gates (G0–G6) & Mutation Engine** | **IMPLEMENTED BUT PARTIALLY VERIFIED** | `src/task_factory/validation/` (`engine.py`, `taxonomy.py`, `mutation.py`, `gates/*.py`, `blind_*.py`, `g4_*.py`) | `tests/unit/validation/` (12 files) | `G0`–`G2`, `G5`, `G6` are Click/Harbor-bound. `taxonomy.py` (`classify_test_failure`) and `mutation.py` (`DiffScopedMutationEngine`, 1,262 lines) are strong Python test/mutation tools. | **Medium-High** (`taxonomy.py`, `mutation.py`, gate pattern). |
| **Conversational Agent & Providers** | **IMPLEMENTED & VERIFIED** | `src/task_factory/agent/agent.py`, `providers.py` (1,690 lines), `actions.py` (937 lines) | `test_agent.py`, `test_agent_scenarios.py`, `test_agent_workflow.py`, `test_agent_provider_error.py`, `test_gemini_provider_integration.py` | `GeminiProvider` (`google.genai`) + offline `MockProvider` (~770 lines). Bounded history (`40`), tool budget (`8`/turn), `[y/N]` confirmation, workspace confinement, secret redaction. | **Very High** — core of Feature #5 (Conversational AI CTO). Needs decoupling from Track 1 / Click routing. |
| **Workspace & Repo Intelligence** | **PARTIALLY IMPLEMENTED** (for general repos) | `src/task_factory/agent/repo_intelligence.py` (823 lines), `workspace.py` (233 lines) | `test_knowledge_and_workspace_intelligence.py`, `test_workspace_paths.py` | Scans **any** local Git/Python workspace (not registry-locked!), builds incremental `RepositoryIndex` (up to 120 `.py` modules, 256 KB each), extracts `ImprovementFinding`s. Python + `pyproject.toml` only. | **Very High** — immediate foundation for Features #1, #3, #6, #8. |
| **Knowledge & Retrieval System** | **IMPLEMENTED & VERIFIED** | `src/task_factory/agent/knowledge.py`, `knowledge_models.py`, `knowledge_packs.py`, `retrieval.py` | `test_knowledge_system_evaluation.py`, `test_track1_knowledge_alignment.py` | 6-layer KB (`product`, `engineering`, `repository`, `session`, `user_retained`, `domain`), secret/injection sanitization, `EpistemicStatus`, hybrid lexical/semantic retrieval. Built-in packs are Track 1/Click-heavy. | **Very High** (architecture & safety), **Refactor** (`knowledge_packs.py` content). |
| **Pipeline Progress Evaluator** | **LEGACY / NO LONGER PRIMARY** | `src/task_factory/agent/progress.py` (686 lines) | `test_agent_progress_integrity.py` | Hardcoded to 7-stage Click benchmark pipeline (`UNSUPPORTED` for non-`click`). | **Low** — replace with local project health/readiness evaluator. |
| **Local Tech/Version Detection** | **NOT IMPLEMENTED** | — | — | Only reads `pyproject.toml` in `workspace.py` and `git --version` in `git.py`. No multi-stack runtime/package-manager/tool version detection. | **New Capability Required** (Layer 1). |
| **AI-Simulated Audience Testing** | **NOT IMPLEMENTED** | — | — | Explicitly excluded in old docs (`01_Complete_Project_Plan.md`, `04_Rules_Do_and_Donts.md`). | **New Capability Required** (Feature #4). |

---

## 3. Architectural Debt & Duplication Found

1. **Monolithic `cli.py` (1,717 lines):** Combines argument definitions, business logic, and output formatting; `config validate` is implemented twice (lines 728–752 and 1549–1572).
2. **Repeated Path-Sanitization Logic:** Host-path leakage regexes are duplicated across `analyzers/serialization.py`, `discovery/serialization.py`, `specification/serialization.py`, and `solutions/serialization.py`.
3. **Duplicated Ephemeral Worktree Test Runner:** `feature_tests/runner.py` duplicates `git worktree` + `pytest` execution/parsing from `validation/gates/g1_nop.py` and `g2_oracle.py`.
4. **Duplicated Intent/Routing Logic:** `MockProvider` (`providers.py`, ~770 lines) and `IntentAnalyzer` (`intent.py`, 655 lines) overlap heavily and are tightly coupled to Track 1 / Click terminology.
5. **Mixed Tool Surface in `actions.py`:** General developer-intelligence tools (`inspect_workspace`, `review_workspace`, `query_knowledge`) sit alongside Click-only benchmark tools (`intake_repo`, `discover_features`, `generate_specs`, etc.).

---

## 4. Major Documentation Conflicts Resolved

All 7 legacy root planning documents (`01_Complete_Project_Plan.md`, `02_Phases_and_Roadmap.md`, `03_Feature_Inventory.md`, `04_Rules_Do_and_Donts.md`, `PROJECT_UNDERSTANDING.md`, `IMPLEMENTATION_PLAN.md`, `TECHNICAL_RISK_REGISTER.md`) were authored for the **Innodata AI Hackathon — Track 1: Coding Task Factory**. Key conflicts with the new Workee vision:

- **Benchmark-only mission vs. Developer Intelligence:** `01_Complete_Project_Plan.md` (line 9) and `04_Rules_Do_and_Donts.md` (lines 206–211) explicitly forbid *"generic GitHub code auditor"*, *"dummy-user simulation"*, and *"product-management reports"*. These are now core features (#1, #4, #5, #7, #8).
- **Approved-repo restriction vs. Local-first:** `01_Complete_Project_Plan.md` (lines 53–57) and `03_Feature_Inventory.md` (lines 14–17) mandate rejecting any repo outside `click`/`zod`/`jsoncpp` and requiring a 40-char pinned SHA. Workee now targets any developer's local project folder.
- **Harbor-only packaging vs. General dev task packages:** Old docs treat Harbor 0.25.x `task.toml` + 5 Click tasks + G0–G6 competition gates as the central workflow, whereas Workee's task packages must serve real-world development tasks across local projects.
- **Outdated paths & commands:** `PROJECT_UNDERSTANDING.md` and `IMPLEMENTATION_PLAN.md` reference non-existent `adapters/`, `generator/`, `packager/` directories and unimplemented CLI commands (`package`, `report`), and `tasks/click_*` lack `fail_to_pass.json` / `pass_to_pass.json` files claimed in `01_Complete_Project_Plan.md`.
