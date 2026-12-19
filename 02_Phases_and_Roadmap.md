> [!NOTE]
> **HISTORICAL REFERENCE (SUPERSEDED):** This document belongs to the Innodata AI Hackathon Track 1 (Coding Task Factory) phase of Workee. It is preserved for historical engineering context only and is superseded by `ROADMAP.md`.

# Coding Task Factory — Phases & Execution Roadmap

This document defines what must exist at each phase, dependencies, exit criteria and fallback decisions. Do not start a later phase while the prior phase's exit criteria are unmet.

## Phase 0 — Rules, environment and feasibility

**Objective:** Remove uncertainty and prove the environment can run a minimal task.

**Work**
- Re-read latest organizer guide and task interface.
- Confirm repositories, input format, package schema, Harbor version and submission limits.
- Install Git, Docker and required Harbor version.
- Choose one permitted repository and stable commit.
- Record full 40-character SHA.
- Build environment and run original tests.

**Deliverables**
- `docs/event_constraints.md`
- `config/repository.yaml`
- pinned environment/dependency files
- baseline logs and test summary
- organizer questions list

**Exit criteria**
- Exact base commit recorded.
- Original repository builds.
- Relevant baseline tests pass.
- Harbor can run a minimal known task.

**Stop:** If baseline fails, diagnose it. A crash is not a pass.

## Phase 1 — One complete vertical-slice task

**Objective:** Prove the complete task lifecycle once before scaling.

**Work**
- Select one small but substantive feature opportunity.
- Review candidate manually.
- Write requirements, acceptance criteria and edge cases.
- Generate/write reference patch.
- Create feature tests and identify regression tests.
- Package task.
- Run baseline, NOP and Oracle through Harbor.

**Deliverables**
- one task package;
- `instruction.md`;
- reference patch;
- feature/regression tests and test lists;
- Dockerfile and `task.toml`;
- raw NOP/Oracle logs;
- failure analysis.

**Exit criteria**
- Baseline passes.
- NOP: feature tests fail for intended reason; regression tests pass.
- Oracle: feature and regression tests pass.
- No environment crash or solution/test leakage.
- Clean rerun reproduces results.

**Critical:** Do not build full generator, dashboard or multi-repository framework until this works.

## Phase 2 — Reusable factory core and first adapter

**Objective:** Turn the vertical slice into a repeatable pipeline.

**Work**
- Define base repository adapter interface.
- Implement clone/unpack, checkout, dependency setup, test discovery and patch operations.
- Build common orchestration for candidate → instruction → solution → tests → package.
- Version prompts/configuration.
- Store intermediate artifacts and logs.
- Add failure classification and workspace cleanup.

**Deliverables**
- `adapters/base_adapter.py`
- first repository adapter
- factory orchestrator
- generation config
- CLI commands
- run metadata and logs

**Exit criteria**
- Same pinned input/config can be rerun.
- Pipeline assembles package without manual file assembly.
- Repository-specific operations remain inside adapter.
- Failures are clear and traceable.

## Phase 3 — Task Quality Assurance

**Objective:** Prevent weak tasks from being accepted.

**Implementation order**
1. G0 baseline.
2. G1 NOP.
3. G2 Oracle.
4. Regression protection.
5. G5 novelty.
6. G6 distinctness.
7. G3 mutation testing.
8. G4 blind solver, only if allowed and affordable.

**Deliverables**
- gate modules and machine-readable results;
- acceptance/rejection policy;
- rejected-candidate log;
- mutation report;
- novelty evidence;
- task comparison matrix;
- blind-solver report if used.

**Exit criteria**
- Mandatory failures reject tasks.
- Infrastructure failures are classified separately.
- Accepted tasks have required evidence.
- Optional gates show `not_run` when not performed.
- Mutation report distinguishes killed, surviving, invalid and equivalent mutants.

## Phase 4 — Candidate pool and task variation

**Objective:** Generate a candidate pool and select all tasks that meet the quality bar.

**Work**
- Inspect repository for feature opportunities.
- Generate candidate specifications.
- Reject vague, trivial, duplicate, already implemented or infeasible tasks.
- Compare behaviour, requirements, modules/files and test scenarios.
- Select meaningfully different tasks.
- Generate patches/tests and run gates.

**Deliverables**
- candidate inventory;
- accepted/rejected log;
- distinctness matrix;
- all accepted task packages;
- count summary and rejection reasons.

**Exit criteria**
- At least five distinct, substantive feature-development packages pass the supplied guide's mandatory requirements.
- Every additional package passes the same gates.
- No quality threshold is lowered to increase count.
- If fewer than five pass, report shortfall and continue improving.

**Output count policy:** No arbitrary internal maximum. Generate/accept as many as practical. Five is the supplied guide's target; include more in official submission only if rules/interface permit.

## Phase 5 — Repository adaptability

**Objective:** Demonstrate the factory is reusable, not hardcoded.

**Work**
- Add second adapter for another permitted repository.
- Reuse same common factory and gate interfaces.
- Keep language-specific build/test operations in adapter.
- Run package generation and validation.
- Document differences.

**Deliverables**
- second adapter;
- adapter contract;
- second-repository run evidence;
- compatibility matrix.

**Exit criteria**
- Common orchestration reused.
- No forked factory implementation.
- Baseline and package execution work.
- Unsupported cases documented.

**Fallback:** If short on time, complete one repository strongly and show second adapter as a prototype. Do not claim working multi-repository support without a real run.

## Phase 6 — Repeatability, security and leakage

**Objective:** Make evidence trustworthy.

**Work**
- Rerun accepted packages from clean environments.
- Verify exact commit and dependency pins.
- Check evaluated agent cannot access solution/hidden tests.
- Check logs for secrets.
- Record generator/model versions and configuration.
- Separate nondeterministic generation from deterministic validation.
- Verify package paths and test lists.

**Deliverables**
- repeatability report;
- isolation/leakage checklist;
- provenance manifest;
- clean-run logs;
- known limitations.

**Exit criteria**
- Validation can be reproduced from documented steps.
- No solution/test leakage.
- No credentials in source/logs/package.
- Failures are never silently converted to passes.

## Phase 7 — Interface and reporting

**Objective:** Make the factory easy to inspect.

**Work**
- Add minimal dashboard only after CLI works.
- Show repository, commit, run ID and progress.
- Show candidate/rejected/accepted counts.
- Show gate status and raw evidence.
- Add task detail views.
- Add exports if supported.

**Deliverables**
- minimal dashboard;
- task detail view;
- validation report;
- architecture diagram.

**Exit criteria**
- Dashboard values come from real run records.
- No mock success indicators.
- Factory remains usable without dashboard.

## Phase 8 — Submission and demo

**Objective:** Present a credible, repeatable system.

**Work**
- Verify packages against organizer interface.
- Prepare README/setup.
- Prepare technical architecture/methodology.
- Use official presentation template.
- Record end-to-end demo.
- Include real logs and rejection/failure cases.
- Confirm public repo and demo links.

**Deliverables**
- runnable source;
- accepted packages;
- sample outputs;
- validation logs/metrics/failure cases/manual fixes;
- technical explanation;
- architecture diagram;
- demo video;
- official deck.

**Exit criteria**
- Reviewer can run factory from docs.
- Demo matches actual evidence.
- Claims are supported.
- Official template/interface followed.

## Critical path

```text
Phase 0: Rules + environment
        ↓
Phase 1: One Harbor task (NOP + Oracle)
        ↓
Phase 2: Reusable core + first adapter
        ↓
Phase 3: Quality gates
        ↓
Phase 4: Candidate pool + accepted tasks
        ↓
Phase 5: Second adapter (if feasible)
        ↓
Phase 6: Repeatability + isolation
        ↓
Phase 7: Minimal UI/reporting
        ↓
Phase 8: Submission + demo
```

## If time becomes limited

**Never cut:** baseline, one valid package, NOP, Oracle, regression protection, meaningful variation, honest evidence and reproducibility.

**Cut first:** dashboard polish, advanced visualizations, third adapter, automatic mutation-survivor repair, elaborate multi-agent orchestration.

The first milestone is one task that passes required validation in the real evaluation environment.
