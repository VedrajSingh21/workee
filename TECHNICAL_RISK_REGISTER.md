# Workee — Technical Risk Register

**Document Status:** Active Source of Truth (Updated for Developer Intelligence CLI)  
**Note:** Historical hackathon-era risks (`TR-01`–`TR-10`) are preserved below for continuity alongside new risks introduced by local-first Developer Intelligence (`TR-11`–`TR-16`).

---

## 1. Active Product & Engineering Risks (Developer Intelligence CLI)

| ID | Category | Risk Description | Severity | Status | Concrete Mitigation Strategy |
|---|---|---|---|---|---|
| **TR-11** | **Epistemic Confusion (Simulated vs. Verified)** | Users may mistake AI-generated CTO opinions or AI-simulated audience feedback for deterministic static analysis or real customer research. | **CRITICAL** | **DESIGNED / ENFORCE** | 1. Enforce `EpistemicStatus` tags (`CONFIRMED`, `INFERRED`, `SIMULATED`, `UNKNOWN`) in all reports and agent responses.<br>2. Keep deterministic AST/test results in separate sections from AI hypotheses and simulated personas. |
| **TR-12** | **Language & Framework Over-Claiming** | Currently only Python AST parsing (`ast` stdlib) is implemented. Claiming multi-language support without real parsers would produce shallow or broken analysis. | **HIGH** | **ACTIVE** | 1. Build an extensible parser-adapter interface (`analyzers/base.py`).<br>2. Explicitly report supported vs. unsupported languages per scan.<br>3. Never claim language support without dedicated parser + unit tests. |
| **TR-13** | **Unsafe Local Execution & File Mutation** | Operating on arbitrary local developer repos increases risk of unintended file overwrites, secret leakage, or dangerous command execution. | **CRITICAL** | **PARTIALLY MITIGATED** | 1. Preserve `ActionRegistry` `[y/N]` confirmation gate and fail-closed `-p` mode.<br>2. Enforce `_resolve_permitted_workspace_path` confinement and `shell=False`.<br>3. Exclude `.env`, keys, and credentials via `is_sensitive_path` and `contains_secret`. |
| **TR-14** | **Legacy Click/Benchmark Coupling** | `cli.py`, `config.py`, `discovery/`, `specification/`, `solutions/`, `validation/gates/`, and `agent/progress.py` contain hardcoded `click` and `934813e4...` assumptions. | **HIGH** | **CONFIRMED IN AUDIT** | 1. Refactor incrementally: extract local-project services without deleting working benchmark modules.<br>2. Isolate legacy benchmark-factory commands/tools behind explicit benchmark mode. |
| **TR-15** | **Large Repository Scaling** | `repo_intelligence.py` currently caps indexing at `MAX_INDEXED_MODULES = 120` and `256 KB` per file; large real-world monorepos may be truncated silently. | **MEDIUM** | **CONFIRMED IN AUDIT** | 1. Surface explicit truncation/coverage metadata in every `RepositoryIndex` report.<br>2. Add entrypoint/changed-file prioritization and configurable limits. |
| **TR-16** | **Generated Test Quality & Flakiness** | Automatically generated tests may pass vacuously, test implementation details, or fail due to missing local environment dependencies. | **HIGH** | **ACTIVE** | 1. Run generated tests against real local environment (`LocalTestRunner`) and report exact exit codes/output.<br>2. Reuse `validation/taxonomy.py` and `DiffScopedMutationEngine` (`G3`) to verify test strength. |

---

## 2. Historical Hackathon & Environment Risks (Preserved)

| ID | Category | Risk Description | Severity | Empirical Status | Mitigation Strategy |
|---|---|---|---|---|---|
| **TR-01** | **Host Environment (Windows / Docker)** | Windows 11 host without Docker/WSL blocks native Linux Harbor 0.25.x container runs. | **CRITICAL** | **CONFIRMED** | Dual-mode execution: local Python subprocess/worktree runner for dev + Linux Docker/CI for Harbor verification. |
| **TR-02** | **Python 3.14 Incompatibility** | Click baseline fails 2 tests on Python 3.14.0a6. | **CRITICAL** | **MITIGATED** | Target CPython 3.12+ (`pyproject.toml` requires `>=3.12`). |
| **TR-03** | **Windows Application Control (WDAC)** | AppLocker/sandbox policies may block `.venv` trampolines or MSYS2 `bash.exe` (`0xC0000022` observed in `test_g4_linux_preflight.py`). | **HIGH** | **CONFIRMED** | Invoke authorized CPython 3.12 binary directly; guard POSIX-only bash preflight tests on Windows. |
| **TR-04** | **Invalid Commit SHA in Old Brief** | Historical prompt SHA `0f45447b...` did not exist in `pallets/click`. | **HIGH** | **MITIGATED** | Pinned verified Click 8.1.8 commit `934813e4d421071a1b3db3973c02fe2721359a6e`. |
| **TR-05** | **NOP Classification & Failure Taxonomy** | Feature tests failing due to syntax/import defects vs. genuine missing behavior. | **CRITICAL** | **MITIGATED** | 4-way `classify_test_failure` in `src/task_factory/validation/taxonomy.py`. |
| **TR-06** | **Solution / Test Leakage** | `instruction.md` leaking reference patch details. | **HIGH** | **MITIGATED** | Anti-leakage checks in `FeatureTestValidator`. |
| **TR-07** | **Superficial / Trivial Tasks** | Generated tasks lacking substantive complexity. | **HIGH** | **MITIGATED** | Complexity & AST node heuristics. |
| **TR-08** | **Task Redundancy / Duplicate Drift** | Multiple tasks overlapping the same subsystem. | **HIGH** | **MITIGATED** | `DistinctnessAnalyzer` & `G6` semantic profiles. |
| **TR-09** | **Patch Drift & Line Endings** | CRLF/LF issues breaking `git apply` on Windows. | **HIGH** | **MITIGATED** | Force LF normalization in `PatchBuilder` and ephemeral `git worktree`s. |
| **TR-10** | **Harbor 0.25.x Interface Schema** | `task.toml` schema `1.4` compliance for benchmark packages. | **HIGH** | **VERIFIED** | Maintained for legacy/benchmark task packages under `tasks/`. |
