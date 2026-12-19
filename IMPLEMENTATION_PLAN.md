> [!NOTE]
> **HISTORICAL REFERENCE (SUPERSEDED):** This document belongs to the Innodata AI Hackathon Track 1 (Coding Task Factory) phase of Workee. It is preserved for historical engineering context only and is superseded by `ROADMAP.md` and `ARCHITECTURE.md`.

# Detailed Implementation Plan: Coding Task Factory

**Document Status:** Approved Engineering Execution Plan  
**Target Submission:** Innodata AI Hackathon — Track 1: Coding Task Factory  

---

## 1. Phased Delivery Roadmap

```
  Phase 0: Environment & Feasibility Baseline
     │  - Setup workspace, verify tools, clone Pallets/Click, pin 40-char SHA.
     ▼  - Verify baseline tests pass natively.
  Phase 1: Vertical Slice (1 End-to-End Verified Task)
     │  - Manually craft/validate 1 complete feature task through Harbor/pytest.
     ▼  - Validate G0 (Baseline), G1 (NOP), and G2 (Oracle).
  Phase 2: Modular Factory Core & Click Adapter
     │  - Implement `BaseRepositoryAdapter`, `ClickAdapter`.
     ▼  - Build Orchestration Pipeline: Intake ➔ Spec ➔ Patch ➔ Test ➔ Package.
  Phase 3: Automated Quality & Validation Engine
     │  - Automated G0, G1, G2, G5 (Novelty), G6 (Distinctness), G3 (Mutation).
     ▼  - Failure classification & evidence logging.
  Phase 4: Candidate Pool & Scaling to >= 5 Valid Tasks
     │  - Generate 10-15 candidates; filter for diversity & substance.
     ▼  - Accept and package all tasks passing all mandatory quality gates.
  Phase 5: Reusability & Second Adapter (Zod)
     │  - Implement `ZodAdapter` (TypeScript / vitest).
     ▼  - Demonstrate engine portability across languages.
  Phase 6: Repeatability, Provenance & Evidence Dossier
     │  - Clean rerun from scratch; generate provenance manifests and JSON logs.
     ▼  - Verify complete isolation and no solution leakage.
  Phase 7: Minimal Operator UI & Reporting Dashboard
     │  - Fast, clean CLI and lightweight web dashboard for viewing evidence.
     ▼
  Phase 8: Submission Package & Final Verification
        - Harbor 0.25.x packages, README, methodology report, and demo video.
```

---

## 2. Phase Breakdown & Exit Criteria

### Phase 0: Environment, Tooling & Feasibility Baseline
- **Goal:** Eliminate environment uncertainty and prove host execution capability.
- **Actions:**
  1. Audit host environment: detected `uv` and Python `3.14.x`; setup pinned Python virtual environment (`python 3.11`/`3.12` via `uv` or installed Python).
  2. Clone primary target repository: `pallets/click`.
  3. Checkout stable release commit: e.g., Tag `8.1.7` (or `8.1.8`), record 40-character SHA.
  4. Run baseline test suite with `pytest`. Confirm 100% pass rate.
  5. Document exact test duration, test counts, and environment specifications.
- **Deliverables:**
  - `config/repository.yaml`
  - `tests/baseline_click.log`
  - Documented base commit SHA.
- **Exit Criteria:** Unmodified Click baseline passes all tests without errors.

### Phase 1: One Complete Vertical-Slice Task
- **Goal:** Prove the end-to-end task lifecycle manually and verify SWE-bench/Harbor structure before writing generator code.
- **Actions:**
  1. Select a substantive feature extension in Click (e.g., adding an `@argument` / `@option` attribute or a structured output formatting hook).
  2. Draft `instruction.md` with exact acceptance criteria and constraints.
  3. Author reference patch (`solution/implementation.patch`).
  4. Author feature tests in `tests/test_feature_slice.py`.
  5. Run G0 (Baseline), G1 (NOP without patch), and G2 (Oracle with patch).
  6. Package into candidate directory with `task.toml` and `environment/Dockerfile`.
- **Deliverables:**
  - `tasks/task_001_click_slice/` containing all required Harbor assets.
  - Raw execution logs for G0, G1, and G2.
- **Exit Criteria:** Clean NOP failure (feature tests fail due to missing feature logic/API-surface absence, regression passes); clean Oracle pass (100% pass).

### Phase 2: Reusable Factory Core & First Adapter
- **Goal:** Build the automated orchestration engine and Click adapter.
- **Actions:**
  1. Define `BaseRepositoryAdapter` interface:
     - `setup_environment()`
     - `run_baseline()`
     - `apply_patch(patch_path)`
     - `revert_patch()`
     - `run_tests(test_selector)`
     - `collect_existing_tests()`
     - `get_ast_metadata()`
  2. Implement `ClickAdapter` inheriting from `BaseRepositoryAdapter`.
  3. Build LLM-driven generation pipelines with strict JSON schemas:
     - `FeatureOpportunityMiner`
     - `TaskSpecGenerator`
     - `PatchSynthesizer`
     - `TestSynthesizer`
  4. Build `HarborPackager` to assemble compliant directory structures.
- **Deliverables:**
  - `src/task_factory/adapters/base.py`
  - `src/task_factory/adapters/click_adapter.py`
  - `src/task_factory/generator/`
  - `src/task_factory/packager/`
- **Exit Criteria:** Automated generation of 1 candidate task from CLI command.

### Phase 3: Task Quality Assurance & Execution Gates
- **Goal:** Build automated empirical verification gates.
- **Actions:**
  1. Build `ValidationEngine` orchestrating:
     - `BaselineGate` (G0)
     - `NopGate` (G1)
     - `OracleGate` (G2)
     - `RegressionGate` (pass-to-pass guarantee)
     - `NoveltyGate` (G5 - checks base commit symbols and tests)
     - `DistinctnessGate` (G6 - AST/feature distance)
     - `MutationGate` (G3 - first-order AST mutants on patch)
  2. Implement `FailureClassifier` to catch infrastructure and syntax errors.
  3. Generate machine-readable `evidence/*.json` files.
- **Deliverables:**
  - `src/task_factory/validation/`
  - Gate test suite.
- **Exit Criteria:** Injected faulty patches/tests are correctly rejected; valid slice task passes all gates.

### Phase 4: Candidate Pool & Task Variation (Target >= 5 Tasks)
- **Goal:** Generate a diverse candidate pool and produce >= 5 fully verified, distinct tasks.
- **Actions:**
  1. Run opportunity discovery across distinct Click subsystems:
     - Task 1: Command Group Filtering / Alias Extension
     - Task 2: Streaming / Paginated Output Formatter
     - Task 3: Typed Parameter Validation Hook
     - Task 4: Contextual Environment Variable Overrides
     - Task 5: Dynamic Command Autocompletion Provider
  2. Synthesize specs, patches, and tests for each candidate.
  3. Run validation gates on each candidate.
  4. Reject candidates failing any gate; record rejection reason in `evidence/rejections.json`.
  5. Calculate distinctness matrix across all accepted tasks.
- **Deliverables:**
  - 5+ verified task packages in `output/tasks/`.
  - Comprehensive distinctness comparison matrix.
- **Exit Criteria:** At least 5 distinct, substantive tasks passing G0, G1, G2, G5, G6.

### Phase 5: Repository Adaptability (Second Adapter - Zod)
- **Goal:** Prove cross-language reusability.
- **Actions:**
  1. Implement `ZodAdapter` (`colinhacks/zod`, TypeScript/Node/Vitest).
  2. Pin stable commit SHA.
  3. Run baseline vitest suite.
  4. Execute the factory pipeline to generate and validate 1 task on Zod.
- **Deliverables:**
  - `src/task_factory/adapters/zod_adapter.py`
  - 1 verified Zod task package.
- **Exit Criteria:** Reusable core generates and validates a task in a second language without core pipeline changes.

### Phase 6: Repeatability, Provenance & Evidence Dossier
- **Goal:** Ensure all tasks are reproducible from scratch in isolated clean runs.
- **Actions:**
  1. Clean all caches and temporary workspaces.
  2. Rerun validation on all accepted task packages.
  3. Generate cryptographic SHA256 hashes of all patches, instructions, and tests.
  4. Confirm zero solution leakage in `instruction.md` and test fixtures.
- **Deliverables:**
  - `reproducibility_report.json`
  - Integrity manifests.
- **Exit Criteria:** 100% of accepted packages reproduce identical gate outcomes on clean runs.

### Phase 7: Interface & Reporting Dashboard
- **Goal:** Provide clear operator visibility into factory operations.
- **Actions:**
  1. Build robust CLI: `task-factory discover`, `generate`, `validate`, `package`, `report`.
  2. Implement lightweight dashboard (FastAPI/React or Streamlit/HTML) displaying:
     - Pinned repository & base commit.
     - Candidate pipeline funnel (Discovered ➔ Generated ➔ Validated ➔ Accepted / Rejected).
     - Gate results breakdown (G0, G1, G2, G5, G6, G3).
     - Distinctness matrix and raw execution logs.
- **Deliverables:**
  - Interactive operator dashboard.
- **Exit Criteria:** Live display reflects real execution logs and artifact downloads.

### Phase 8: Final Submission & Documentation
- **Goal:** Package all deliverables according to official hackathon criteria.
- **Actions:**
  1. Finalize Harbor 0.25.x task directories.
  2. Assemble comprehensive technical architecture documentation.
  3. Prepare presentation deck following official hackathon template.
  4. Record end-to-end demonstration video.
- **Deliverables:**
  - Complete source code repository.
  - Verified task packages.
  - Video and slide deck.
