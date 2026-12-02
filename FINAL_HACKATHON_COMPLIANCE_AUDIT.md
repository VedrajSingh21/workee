# Final Hackathon Compliance Audit — Coding Task Factory (Track 1)

**Repository:** `VedrajSingh21/coding-task-factory` (`origin/main`: `22e9fffa4e87ade3d51bd773efc2712dd21f150b`)  
**Repository Visibility (GitHub API):** `PRIVATE` (`isPrivate = true`)  
**Pinned Target Baseline:** `pallets/click` at `934813e4d421071a1b3db3973c02fe2721359a6e` (`8.1.8`)  
**Audit Date:** `2026-12-02`  
**Audit Scope:** Full read-only inspection of `origin/main` source, Harbor packages, CI workflows, certification artifacts, working-tree delta, and documented hackathon requirements.

> **Historical Point-in-Time Snapshot Notice:** This compliance audit evaluates remote `origin/main` at commit `22e9fffa4e87ade3d51bd773efc2712dd21f150b` on `2026-12-02` (prior to local Group A `workspace/*.gitkeep` + `pytest>=9.0.3` changes, Agent Phase 3 safety fixes, and Phase 5 `README.md` reconciliation expanding the local delta from `50` to `57` entries). Original findings and blocker assessments for `origin/main` below are preserved verbatim.

---

## 1. Executive Verdict

### **Final Verdict: `NOT READY — MANDATORY FIXES REQUIRED`**

**Summary Judgment:**  
While the technical engineering, standard Ubuntu CI (`Harbor 0.25 Smoke Test Runner`, Run `46853108215`), and live Linux Docker G4 certification (`G4 Live Linux Docker Certification`, Run `46854964373`, `11/11 PASS`, `execution_mode = LIVE_DOCKER`, `live_certification_verified = true`) are **verified and passing**, **technical certification does not equal hackathon submission readiness**.

This audit identified **three mandatory blockers (`P0`)** preventing immediate submission, alongside important `origin/main` synchronization and documentation gaps (`P1`):

1. **Repository is `PRIVATE` on GitHub (`P0`):** Evaluators/judges cannot clone or inspect `https://github.com/VedrajSingh21/coding-task-factory` unless visibility is switched to `PUBLIC` (or explicit judge access is granted per official portal rules).
2. **Submission Deliverables Missing (`P0`):** No **demo video** (or video link) and no **presentation deck** exist in the repository or workspace despite being designated `P0` submission deliverables in `03_Feature_Inventory.md`, `02_Phases_and_Roadmap.md`, `01_Complete_Project_Plan.md`, and `IMPLEMENTATION_PLAN.md`.
3. **Primary Official Organizer Documents & Portal Rules `NOT VERIFIED` (`P0`):** Original verbatim organizer instructions, official rubric PDF/markdown, submission form/link requirements, and written resolutions for the open organizer questions in `01_Complete_Project_Plan.md` (§3, lines 84–94) are not stored in the repository; all requirements in this audit are traced through team-authored synthesis docs (`01_Complete_Project_Plan.md`, `PROJECT_UNDERSTANDING.md`, `04_Rules_Do_and_Donts.md`).
4. **Local vs. `origin/main` Split (`P1`):** `50` modified/untracked files exist only locally (not pushed to `origin/main`), including `FINAL_PROJECT_CLOSURE_REPORT.md`, the AST mutation engine (`src/task_factory/validation/mutation.py`, local G3 `ALL_PASSED`), enhanced task tests (`86` on `origin/main` vs `97` local), and `docs/reports/phase_10..16`. On `origin/main` alone, `G3` reports `NOT_RUN` (`BLOCKED` if enabled via CLI), `README.md` omits `g4-linux-certification.yml` and recent CI/G4 runs, and `repomind config validate` exits `1` on a fresh clone before `repomind intake`.

---

## 2. Original Official Requirements and Sources

Following the required evidence priority order:

| Priority Tier | Source Status in Workspace / Repository | What Was Located |
|---|---|---|
| **1. Official Organizer Documentation** | **`NOT FOUND VERBATIM`** | No primary organizer PDF, portal export, or official rulebook file is committed in the repository or parent workspace. |
| **2. Official Hackathon Submission Instructions & Evaluation Rubric** | **`PARTIALLY RECORDED` (Synthesis Only)** | Recorded indirectly via team-authored planning files: `01_Complete_Project_Plan.md` (lines 52–95, 230–241), `PROJECT_UNDERSTANDING.md` (lines 19–51), `02_Phases_and_Roadmap.md`, `03_Feature_Inventory.md`, `04_Rules_Do_and_Donts.md`. |
| **3. Explicitly Recorded Organizer Clarifications** | **`UNRESOLVED / NOT VERIFIED`** | `01_Complete_Project_Plan.md` lines 69–94 record Track 1 interaction-session statements and **9 unresolved organizer questions** (single vs multi-repo requirement, exact organizer `task.toml`/schema revisions, >5 packages allowed, blind-solver rules, upstream novelty). No written organizer answers exist in the repo. |
| **4. Repository Documentation & Implementation Evidence** | **`VERIFIED DIRECTLY`** | Full source tree on `origin/main` (`222` tracked files), 5 Click Harbor packages + smoke test, `.github/workflows/*.yml`, GitHub API metadata, CI logs, and downloaded live G4 certification artifacts. |

**Synthesized Official Requirements Extracted from `01_Complete_Project_Plan.md`, `PROJECT_UNDERSTANDING.md`, `03_Feature_Inventory.md`, and `04_Rules_Do_and_Donts.md`:**
1. Build a **reusable coding-task factory** (CLI/pipeline, not a static script or dashboard).
2. Operate only on **permitted public repositories** (`pallets/click`, `colinhacks/zod`, `open-source-parsers/jsoncpp`) at an immutable 40-char `base_commit` SHA.
3. Verify **original repository baseline tests** cleanly (`G0`) before task generation.
4. Generate at least **five (5) distinct, substantive feature-development tasks** (no bug fixes unless revised; no trivial cosmetic/text/color edits) using native language, dependencies, and test runners.
5. Package every task in **Harbor `0.25.x`** layout (`instruction.md`, `solution/`, `tests/`, `environment/Dockerfile`, `task.toml`) keeping hidden solutions/tests isolated from evaluated agents.
6. Validate empirically through **NOP** (`G1`: feature tests fail due to absent feature while regression passes) and **Oracle** (`G2`: feature + regression pass) without infrastructure/import errors masquerading as feature failures, plus **novelty** (`G5`) and **meaningful variation / distinctness** (`G6`).
7. Provide optional test-strength / solvability evidence cleanly labeled as optional or `not_run` (`G3` mutation testing, `G4` blind solver if permitted).
8. Maintain **security & reproducibility**: no hardcoded secrets, isolated container execution, pinned dependencies, raw logs/evidence, failure/rejection cases.
9. Deliver **hackathon submission package**: public accessible GitHub repo, runnable source & installation docs, sample outputs + evidence dossier, technical methodology, **presentation deck**, **end-to-end demo video**, and verified **submission form/portal compliance**.

---

## 3. Requirement-by-Requirement Compliance Matrix (Evaluated on `origin/main` `22e9fffa4e87ade3d51bd773efc2712dd21f150b`)

| Requirement | Repository Evidence (`origin/main`) | Verification Method | Status | Gap | Action | Priority |
|---|---|---|---|---|---|---|
| **Original organizer guide, rubric & portal spec preserved/verified** | Team syntheses in `01_Complete_Project_Plan.md`, `PROJECT_UNDERSTANDING.md`, `04_Rules_Do_and_Donts.md` | Searched workspace, parent dir, `docs/`, `docs/reports/` | **NOT VERIFIED** | Primary verbatim organizer spec, submission portal rules, and answers to `01_Complete_Project_Plan.md` §3 questions absent | Attach/verify official portal guidelines and confirm multi-repo & format rules against latest organizer portal | **Submission blocker** |
| **Public repository access for judges** | `VedrajSingh21/coding-task-factory` (`gh repo view`) | `gh repo view --json visibility,isPrivate` | **FAIL** | GitHub repository is **`PRIVATE`** (`isPrivate: true`), blocking unauthenticated clone/inspection | Switch repo visibility to `PUBLIC` (or confirm official private judge collaborator protocol) and verify fresh `git clone` | **Submission blocker** |
| **Demo video & presentation deck deliverables** | `03_Feature_Inventory.md` §L, `02_Phases_and_Roadmap.md` Phase 8 | Inspected all `222` files on `origin/main` and workspace | **FAIL** | Neither a demo video (file or URL) nor an official presentation deck exists in repo/workspace | Record reproducible end-to-end CLI + Harbor/G4 demo video and finalize presentation deck using organizer template | **Submission blocker** |
| **Reusable factory pipeline (CLI & architecture)** | `src/task_factory/cli.py` (`repomind` / `task-factory`), `intake.py`, `analyzers/`, `discovery/`, `specification/`, `solutions/`, `feature_tests/`, `validation/` | Clean-clone test of `origin/main`: `intake -> analyze -> discover -> generate-specs -> generate-solutions -> generate-tests` all exited `0` | **PARTIAL** | Automated `generate-specs/solutions/tests` only emits `3` spec/solution/test bundles under `workspace/` and has **no `package`/`export` CLI command** emitting complete Harbor `tasks/<id>/` dirs (`task.toml`, `Dockerfile`, `test.sh`, `solve.sh`) | Add Harbor packager export command (`repomind package`) or explicitly document curated `tasks/` assembly + 3-vs-5 automated scope in `README.md` | **Important** |
| **Approved repo intake & 40-char commit pinning** | `src/task_factory/registry.py` (`click`, `zod`, `jsoncpp`), `intake.py`, `config/repository.yaml`, `config/task_factory.toml` | Inspected `registry.py` and executed `intake --repo click --commit 934813e4...` on clean clone (`RC: 0`) | **PASS** | Rejects arbitrary URLs/paths and unpinned SHAs | None | — |
| **Multi-repository adapter support (`click`, `zod`, `jsoncpp`)** | `registry.py` defines all 3; `analyzers/click_analyzer.py`, `specification/click_adapter.py`, `solutions/click_adapter.py`, `feature_tests/click_adapter.py` | Code inspection (`specification/generator.py:98`, `solutions/generator.py:71`) | **PARTIAL** | Only `click` (Python) is implemented end-to-end; `zod` and `jsoncpp` fail/not implemented past intake. (Whether >=2 repos are required by organizers is `NOT VERIFIED`.) | Confirm organizer rule; if 1 repo suffices, keep honest scope disclosure; if 2nd repo required, implement `zod` or `jsoncpp` adapter | **Important** |
| **Baseline verification (`G0`) on real pinned commit** | `src/task_factory/validation/gates/g0_baseline.py`, `evidence/baseline.log`, `evidence/baseline_click.json`, `config/repository.yaml` | Inspected `g0_baseline.py` + Ubuntu CI `46853108215` `task_factory validate` (`5/5 PASS`) | **PASS** | None (`650` collected: `637 passed, 12 skipped, 1 xfailed`) | None | — |
| **At least 5 distinct, substantive feature tasks** | `tasks/click_mutually_exclusive_options` (40), `click_option_dependent` (12), `click_deprecation_metadata` (7), `click_group_fuzzy_suggestion` (7), `click_duration_type` (20) (`86` tests on `origin/main`) | Inspected all 5 `instruction.md`, `implementation.patch`, `test_*.py` via `git show origin/main:...` | **PASS** | Uncommitted local tree expands to `97` tests + patch refine on `click_duration_type` not yet on `origin/main` | Decide whether to merge local test enhancements cleanly to `main` | **Optional** |
| **Harbor `0.25.x` package compliance & smoke test** | `tasks/click_*` + `tasks/harbor_smoke_test/` (`task.toml`, `instruction.md`, `solution/`, `tests/`, `environment/Dockerfile`) | Inspected all 6 packages + Ubuntu CI `46853108215` (`6/6 harbor lint`, `6/6 harbor run --agent oracle` with `reward=1.0`) | **PARTIAL** | (1) `task.toml` uses generic placeholder author `participant@innodata.com`. (2) Container `test.sh` runs only feature tests, relying on `repomind validate` G2/G4-2B for baseline regression. | Optionally update `task.toml` author metadata and/or run regression inside `test.sh` if organizer runner inspects container `test.sh` alone | **Important** |
| **NOP (`G1`), Oracle (`G2`), Novelty (`G5`), Distinctness (`G6`) gates** | `src/task_factory/validation/engine.py`, `gates/g1_nop.py`, `g2_oracle.py`, `g5_novelty.py`, `g6_distinctness.py` | Inspected gate implementations; Ubuntu CI `46853108215` `task_factory validate` (`ALL_PASSED`, `5/5`); local `148` validation/integration tests on `22e9fff` | **PASS** *(heuristic G5/G6)* | `g5_novelty.py` relies on Click-specific string checks (noted as Click-scoped heuristic); `g6_distinctness.py` uses lexical/module overlap | Keep Click heuristic caveat transparent; generalize if adding `zod`/`jsoncpp` | **Optional** |
| **G3 Diff-Scoped Mutation Testing** | On `origin/main`: `gates/g3_mutation.py` returns `NOT_RUN` (`BLOCKED` if enabled). Locally uncommitted: `mutation.py` + `val_20261202_g3_remediation` (`0.8333`–`1.0000`) | Inspected `origin/main:src/task_factory/validation/gates/g3_mutation.py` and local `validation_report.json` | **PARTIAL** | `origin/main` lacks the local AST mutation engine (`mutation.py`) and local `86 -> 97` test strengthenings; `G3` is optional per `01_Complete_Project_Plan.md` | Merge local G3 AST mutation engine (`mutation.py` + task test updates) to `main` if presenting G3 scores as repository capability | **Important** |
| **G4 Blind Solver & Live Linux Docker Certification** | `blind_*.py`, `g4_certification.py`, `docker/g4/Dockerfile.g4`, `.github/workflows/g4-linux-certification.yml` | Verified GitHub Actions Run `46854964373` on `22e9fff`: `status=PASS`, `execution_mode=LIVE_DOCKER`, `live_certification_verified=true`, `11/11` checks `PASS`; local & CI EPERM tests pass | **PASS** *(harness)* / **NOT VERIFIED** *(live LLM)* | Harness certified with `MockBlindSolver`; **no live `GEMINI_API_KEY` blind-solve benchmark run** executed across the 5 Click tasks | Optionally run `repomind validate --enable-blind-solver` with `GEMINI_API_KEY` on a Linux Docker host | **Optional** |
| **Installation & fresh-environment reproducibility** | `pyproject.toml`, `requirements-ci.txt`, `docs/INSTALLATION.md`, `docs/CLI_REFERENCE.md` | Clean clone test on `22e9fff`; Ubuntu CI `46853108215` fresh runner (`python 3.12.16`, `harbor==0.25.0`) | **PARTIAL** | (1) `docs/INSTALLATION.md` recommends `repomind config validate` before `intake`, which fails (`RC=1`, `Workspace directory does not exist`) on a fresh clone because `workspace/` is gitignored. (2) Repo is `PRIVATE`, so `pipx install git+...` fails externally. | Fix `config validate` fresh-clone UX (or reorder doc step after `intake`); publish/open repo | **Important** |
| **Security & dependency hygiene** | `SECURITY.md`, `.gitignore`, `blind_sandbox.py`, secret scan of `origin/main` | `git grep` secret scan (`0` leaked secrets); `gh api .../dependabot/alerts` | **PARTIAL** | `requirements-ci.txt` pins `pytest==8.3.4`, triggering open Dependabot moderate alert `GHSA-6w46-j5rx-g56g` (`CVE-2025-71176`, pytest `< 9.0.3`), plus 6 open Dependabot PRs | Review/test Dependabot pytest bump (`>=9.0.3`) across `requirements-ci.txt` & Dockerfiles (or document sandbox containment) | **Important** |
| **Documentation & closure parity on `origin/main`** | `README.md`, `FINAL_PROJECT_CLOSURE_REPORT.md` (local only) | Inspected `origin/main:README.md` vs actual `.github/workflows/` and local working tree | **PARTIAL** | `README.md` on `origin/main` still mentions a `"9-step pipeline"`, omits `g4-linux-certification.yml` / `certify-g4` / Run `46854964373`, and `FINAL_PROJECT_CLOSURE_REPORT.md` is not committed to `main` | Sync `README.md` and commit `FINAL_PROJECT_CLOSURE_REPORT.md` (and selected audit docs) to `main` | **Important** |

---

## 4. Verified Implementation Evidence (`origin/main`)

Direct source and execution inspection on `origin/main` (`22e9fffa4e87ade3d51bd773efc2712dd21f150b`) confirmed:

1. **CLI Entrypoints (`src/task_factory/cli.py`, `pyproject.toml`):**
   - Exposes `repomind` and `task-factory` console scripts with subcommands: `intake`, `analyze`, `discover`, `generate-specs`, `generate-solutions`, `generate-tests`, `validate`, `certify-g4`, `tasks (list|info)`, `config (show|validate)`, `chat`, `agent`, `help`.
   - Clean-clone smoke execution on `22e9fff` confirmed `intake -> analyze -> discover -> generate-specs -> generate-solutions -> generate-tests` all complete with exit code `0` (`Specs Evaluated: 3`).
2. **Offline vs. LLM Separation (`src/task_factory/agent/providers.py`):**
   - Deterministic `MockProvider` works offline with confirmation guards (`[y/N]`) on state-modifying actions; `GeminiProvider` (`google-genai`) is optional (`GEMINI_API_KEY`).
   - Zero hardcoded real secrets across all `222` tracked files (only test canary `"AIzaSecretCanaryKey_00112233"` in `test_validation_g4_blind_solver.py:434`).
3. **5 Substantive Click Tasks + Smoke Test (`tasks/` on `origin/main`):**
   - `click_mutually_exclusive_options` (`40` tests, modifies `src/click/core.py`)
   - `click_option_dependent` (`12` tests, modifies `src/click/core.py`)
   - `click_deprecation_metadata` (`7` tests, modifies `src/click/core.py`)
   - `click_group_fuzzy_suggestion` (`7` tests, modifies `src/click/core.py`)
   - `click_duration_type` (`20` tests, modifies `src/click/__init__.py` & `src/click/types.py`)
   - `harbor_smoke_test` (`innodata/smoke-test`, infrastructure smoke test)
   - All 6 Harbor packages pin Click `934813e4d421071a1b3db3973c02fe2721359a6e`, `python:3.12-slim`, and `pytest==8.3.4`.
4. **Validation Engine & G4 Sandbox (`src/task_factory/validation/`):**
   - Fail-closed gate orchestration (`G0`–`G6`); G3 and G4 fail overall validation if enabled without real engines/sandboxes.
   - G4 Docker sandbox enforces `--network=none`, `--cap-drop=ALL`, `--security-opt=no-new-privileges:true`, `--user 65534:65534`, `/verifier_tests:ro`, scrubbed image without `.git`, `sha256:...` digest pinning, separated Phase 1 / Phase 2A / Phase 2B containers, `python -I -B` bytecode suppression, and `managed_g4_temp_dir` container-safe teardown.

---

## 5. CI and Certification Evidence

### A. Standard Ubuntu CI — `Harbor 0.25 Smoke Test Runner` (Run `46853108215`)
- **Commit:** `22e9fffa4e87ade3d51bd773efc2712dd21f150b`
- **URL:** `https://github.com/VedrajSingh21/coding-task-factory/actions/runs/46853108215`
- **Conclusion:** `success` (`ubuntu-latest`, Python `3.12.16`, `harbor==0.25.0`)
- **Verified Steps:**
  - `tests/ci/test_workflow_verifier.py`: **31/31 passed** (`ALL 6 CHECKS PASSED`)
  - `python -m pytest tests/unit -v`: **390 passed, 2 skipped** (`test_generator.py` skipped in CI)
  - `python -m task_factory validate`: **`ALL_PASSED` (5 tasks: G0, G1, G2, G5, G6 PASS; G3/G4 NOT_RUN)**
  - `harbor lint`: **6/6 tasks passed**
  - `harbor run --agent oracle`: **6/6 tasks passed** (`reward = 1.0` verified in both `result.json` and `reward.txt`)

### B. Live G4 Linux Docker Certification — `G4 Live Linux Docker Certification` (Run `46854964373`)
- **Commit:** `22e9fffa4e87ade3d51bd773efc2712dd21f150b` (following EPERM fix in `30f36ea` and test mock fix in `22e9fff` after prior Run `46845221649` failed check #9)
- **URL:** `https://github.com/VedrajSingh21/coding-task-factory/actions/runs/46854964373`
- **Conclusion:** `success` (`47s`, Job `143369061335`)
- **Certification Report (`g4_certification_report.json`):**
  - `cert_run_id`: `g4cert_20261202_095041_ec1fb7`
  - `status`: `PASS`
  - `execution_mode`: `LIVE_DOCKER`
  - `live_certification_verified`: `true`
  - `docker_os_type`: `linux` (`Docker version 29.4.2, build 055a478`)
  - `image_digest`: `sha256:377b0a338d6ef4d669f36e8afada1c70b6034677e2397cefb355e411471d0aa7`
  - **All 11/11 Checks `PASS`:** `docker_cli_available`, `docker_daemon_linux`, `image_provenance_and_digest`, `git_scrub`, `container_uid_65534`, `mount_permissions`, `verifier_tests_readonly`, `network_isolation`, `phase2a_phase2b_separation`, `timeout_forced_cleanup`, `live_execution_authenticity`.

### C. Local Working-Tree Verification (Includes Uncommitted G3/Agent Files)
- On `22e9fff` working tree: `tests/unit/validation` + `tests/integration/test_factory_pipeline_integration.py` -> **148 passed** (`67.82s`); `tests/ci/test_workflow_verifier.py` -> **31/31**.
- Local G3 remediation artifact (`workspace/validation/click/934813e4d421071a1b3db3973c02fe2721359a6e/runs/val_20261202_g3_remediation/validation_report.json`): **`ALL_PASSED` across 5 tasks** (`0.8333`, `0.9020`, `1.0000`, `0.9020`, `0.8947`), backed by uncommitted `src/task_factory/validation/mutation.py`.

---

## 6. Missing or Unverified Requirements

1. **Primary Organizer Specification & Clarifications (`NOT VERIFIED`):** Original organizer PDF/doc, judging rubric sheet, submission portal URL/form fields, and answers to the 9 questions in `01_Complete_Project_Plan.md` lines 84–94 (`single vs. multi-repo mandatory?`, `>5 tasks permitted?`, `exact organizer task.toml extensions?`).
2. **Demo Video & Official Presentation Deck (`MISSING`):** Required per `01_Complete_Project_Plan.md` §3, `02_Phases_and_Roadmap.md` Phase 8, and `03_Feature_Inventory.md` §L; absent from repository and workspace.
3. **Public Judge Access (`FAIL` while `PRIVATE`):** `VedrajSingh21/coding-task-factory` is `PRIVATE`.
4. **Live LLM Blind-Solve Benchmark Run (`NOT VERIFIED`):** G4 certification used `MockBlindSolver`; real `GEMINI_API_KEY` evaluation on the 5 tasks has not been run.
5. **Automated Generation of All 5 Tasks & Cross-Repo Execution (`PARTIAL` / `NOT VERIFIED`):** CLI `generate-specs` / `generate-solutions` / `generate-tests` evaluates 3 Click specs into `workspace/` without a `package` command to emit Harbor `tasks/`, and `zod`/`jsoncpp` lack generation/validation adapters.

---

## 7. Mandatory Submission Blockers (P0)

1. **P0-1 — Repository Privacy (`PRIVATE`):** External evaluators cannot access a private GitHub repo without public visibility or explicit collaborator invites.
2. **P0-2 — Missing Demo Video & Presentation Deck:** Required deliverables for hackathon evaluation (`Practical impact & communication: 15%` + Phase 8 deliverables) do not yet exist in the repo or linked docs.
3. **P0-3 — Unverified Official Organizer Submission Portal / Final Requirements Check:** Must cross-check final submission form requirements (required links, repo visibility rule, single vs. multi-repo confirmation, `task.toml` fields, video format) directly against the organizer portal before submitting.

---

## 8. Optional Improvements & Important Non-Blocking Items

- **Important (`P1`):**
  1. Synchronize `origin/main` with the completed local work you want judged (`FINAL_PROJECT_CLOSURE_REPORT.md`, G3 AST mutation engine `mutation.py` + `g3_mutation.py` + `86 -> 97` task tests, or explicitly freeze without them).
  2. Update `README.md` on `main` to reflect all current workflows (`harbor_smoke_test.yml` full pipeline + `g4-linux-certification.yml`), `certify-g4`, verified CI (`46853108215`), and G4 certification (`46854964373`).
  3. Fix fresh-clone `repomind config validate` UX (either create/allow missing `workspace/` on pre-intake check or reorder `docs/INSTALLATION.md` so `intake` runs before `config validate`).
  4. Review Dependabot moderate alert (`GHSA-6w46-j5rx-g56g` / `pytest==8.3.4` in `requirements-ci.txt`).
  5. Replace placeholder `participant@innodata.com` in `tasks/click_*/task.toml` if team author attribution is expected.
- **Optional (`P2`):**
  - Add a `repomind package` CLI command so `generate-specs/solutions/tests` automatically writes complete Harbor `tasks/<id>/` bundles (and include Click specs 4–5 in the automated adapter path).
  - Run an optional `GEMINI_API_KEY` live blind-solve pass on Linux Docker to benchmark `Pass@1` on the 5 Click tasks.
  - Implement a second repository adapter (`zod` or `jsoncpp`) **only if** organizer rules require multi-repo demonstration.

---

## 9. Prioritized Implementation Plan (Read-Only Recommendation; Zero Changes Made)

| Priority | Item | Exact Target Files / Surface | Expected Outcome | Verification Method |
|---|---|---|---|---|
| **P0-1** | Verify official organizer rules & portal checklist | Organizer portal / written prompt vs `01_Complete_Project_Plan.md` §3 | Confirm single-repo (`click`) acceptance, `PUBLIC` vs private invite, deck/video format, and submission form fields | Manual organizer rule check + checklist sign-off |
| **P0-2** | Make repo accessible (`PUBLIC` or confirmed invite) | GitHub Repo Settings (`VedrajSingh21/coding-task-factory`) | Evaluators can clone `origin/main` and run `pip install -e ".[dev]"` | Fresh anonymous `git clone` check (if public) |
| **P0-3** | Produce Demo Video & Presentation Deck | External deck/video + link in `README.md` (or `docs/`) | Complete submission narrative showing real CLI, `tasks/click_*`, Harbor CI `46853108215`, G4 `46854964373`, and local G3 if merged | Review video/deck against actual CI logs & commands |
| **P1-1** | Decide & commit desired closure/G3 state to `main` | `FINAL_PROJECT_CLOSURE_REPORT.md`, `README.md`, and optionally `src/task_factory/validation/mutation.py`, `gates/g3_mutation.py`, `tasks/click_*/tests/` | Evaluators cloning `main` receive accurate closure docs (and G3 engine if merged) | Re-run `pytest tests/unit`, `test_workflow_verifier.py`, `task_factory validate`, and CI after push |
| **P1-2** | Fix fresh-clone `config validate` ordering / handling | `docs/INSTALLATION.md` and/or `src/task_factory/cli.py` (`_handle_config_validate`) | Running quickstart verification on a fresh clone succeeds cleanly without `RC=1` | Clean temporary `git clone` running quickstart commands verbatim |
| **P1-3** | Triage `pytest==8.3.4` Dependabot alert | `requirements-ci.txt` (and Harbor/G4 `Dockerfile`s if aligned) | Resolves `CVE-2025-71176` (`GHSA-6w46-j5rx-g56g`) without breaking Harbor or `pytest_node_driver` | Run full unit suite + `harbor_smoke_test.yml` + `g4-linux-certification.yml` |
| **P2-1** | Optional `task.toml` author polish / `repomind package` / live `GEMINI_API_KEY` run | `tasks/click_*/task.toml`, `src/task_factory/cli.py` | Cleaner metadata and end-to-end automated Harbor export | `harbor lint` across all 5 tasks + `tests/unit/test_cli.py` |

---

## 10. Final Submission-Readiness Verdict & Owner Action Summary

- **Technical Certification:** **COMPLETE (`PASS`)** — Standard CI (`46853108215`) and Live Linux Docker G4 Certification (`46854964373`) both passed on `22e9fffa4e87ade3d51bd773efc2712dd21f150b`.
- **Hackathon Submission Readiness Verdict:** **`NOT READY — MANDATORY FIXES REQUIRED`**

### What the Owner Must Do Before Submission
1. **Verify official organizer submission portal rules** (confirm whether single-repo `click` is sufficient, exact submission form fields, video/deck requirements, and repository visibility rules).
2. **Resolve repository access (`P0`):** Switch `VedrajSingh21/coding-task-factory` from `PRIVATE` to `PUBLIC` (or confirm official private collaborator access for judges).
3. **Prepare and attach Demo Video & Presentation Deck (`P0`):** Record an authentic end-to-end demonstration backed by real CLI outputs, Harbor CI (`46853108215`), and G4 live certification (`46854964373`), and prepare the slide deck.
4. **Decide `main` documentation/G3 synchronization (`P1`):** Commit `FINAL_PROJECT_CLOSURE_REPORT.md` and an updated `README.md` (and optionally the local G3 `mutation.py` + `86 -> 97` task test updates), and fix the fresh-clone `config validate` quickstart sequence.

### What Can Safely Be Left Unchanged
- Core G4 isolation/sandbox/certification architecture (`blind_*.py`, `g4_certification.py`, `docker/g4/Dockerfile.g4`) — already certified live (`46854964373`).
- The 5 substantive Click Harbor packages (`tasks/click_*`) and `tasks/harbor_smoke_test` — already passing `harbor lint` and `reward = 1.0` Oracle runs (`46853108215`).
- `zod` and `jsoncpp` full generation adapters (unless official organizer instructions explicitly mandate multi-repo execution).
- Historical reports in `docs/reports/` and `evidence/` artifacts.
