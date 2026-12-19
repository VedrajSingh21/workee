> [!NOTE]
> **HISTORICAL REFERENCE (SUPERSEDED):** This document belongs to the Innodata AI Hackathon Track 1 (Coding Task Factory) phase of Workee. It is preserved for historical engineering context only and is superseded by `README.md`, `PRODUCT_VISION.md`, `PRODUCT_SCOPE.md`, `ARCHITECTURE.md`, and `ROADMAP.md`.

# Quality-Verified Coding Task Factory
## Complete Product & Engineering Plan

**Track:** Innodata AI Hackathon — Track 1: Coding Task Factory  
**Status:** Working plan based on the supplied written guide, Track 1 slide and interaction-session transcript. Unresolved items are marked for organizer confirmation.

## 1. Executive decision

Build a **reusable coding-task factory**, not a one-off task generator, generic repository auditor or dashboard.

The factory accepts a supported repository and pinned starting commit, inspects it, discovers candidate feature-development tasks, generates requirements, reference implementations and tests, validates packages, and produces reproducible evidence.

**Core principle:** A task is not accepted because AI generated it. It is accepted because the factory demonstrates that it is clear, solvable, testable, meaningfully distinct and regression-safe.

### Output quantity policy
- The supplied written participant guide specifies **five distinct, substantive feature-development tasks**. Treat five as the minimum required submission target unless organizers clarify otherwise.
- Generate and evaluate as many candidates as practical.
- Publish every task that passes all mandatory quality gates; there is no arbitrary internal maximum.
- Include more than five in the official submission only if the submission interface/rules allow it.
- Never lower quality thresholds to increase output count.
- Report candidate, rejected and accepted counts with reasons.

## 2. Problem understanding

The Track 1 speaker described automatically creating realistic software-development tasks from a supplied repository. Each task has:
1. Clear requirements.
2. Reference code implementing those requirements.
3. Tests proving the implementation works.

The speaker emphasized that the main deliverable is the **reusable factory/pipeline**, not merely generated tasks. It should be possible to switch repositories and reuse the same overall factory, with repository-specific handling where necessary.

The speaker's three-state validation:
- Original repository: baseline works.
- Reference implementation applied: tests pass.
- Generated feature removed: tests expecting that feature fail.

The speaker also stressed meaningful variation: changing only the text or colour of the same marquee does not create meaningfully different tasks.

### Users and value
- **Factory operator:** supplies a repository and starts generation.
- **Coding-agent evaluator / benchmark consumer:** uses generated packages to evaluate coding systems.
- **Research/engineering teams:** may use tasks as evaluation material or to track coding-agent quality. These are potential use cases described in the session, not confirmed customers.

## 3. Requirements and source-of-truth hierarchy

When sources conflict, use:
1. Latest official organizer instructions and submission interface.
2. Supplied written participant guide.
3. Official Track 1 slide and interaction-session statements.
4. Team design decisions and optional enhancements.

### Requirements from the supplied written guide
- Use only the permitted public repositories listed in that guide:
  - `pallets/click` — Python / pytest
  - `colinhacks/zod` — JavaScript/TypeScript / vitest
  - `open-source-parsers/jsoncpp` — C++ / CMake/CTest
- Select a real stable starting commit and record its full 40-character SHA as `base_commit`.
- Verify original repository tests at baseline.
- Generate five distinct, substantive feature-development tasks from the same repository.
- Bug fixes are outside the written guide's scope unless organizers explicitly revise it.
- Factory may use any language, but generated tasks use the selected repository's language, dependencies and test runner.
- Each package includes `instruction.md`, `solution/`, `tests/`, `environment/` and `task.toml`.
- Use the Harbor version and task interface specified in the guide; the supplied guide named Harbor 0.25.x.
- NOP: without reference solution, feature tests fail while regression tests pass.
- Oracle: with reference solution, feature and regression tests pass.
- Regression failure invalidates a task; environment failure is not a valid task result.
- Deliver runnable source, sample outputs, validation evidence/logs/metrics/failure cases/manual fixes, technical explanation and end-to-end demo.

### Statements from the interaction session
- The factory should be reusable, not fixed to one repository.
- Speaker said organizers expected to provide three repository choices and teams could choose one.
- A task package consists of requirements, reference code and tests, with validation evidence.
- Meaningful task variation matters.
- Judging breakdown stated in the session:
  - Working implementation & repeatability: 25%
  - Validity & validation evidence: 25%
  - Meaningful task variation: 20%
  - Originality & engineering judgment: 15%
  - Practical impact & communication: 15%
- Speaker discussed both feature changes and bug fixes generally. Follow the written guide's feature-only scope unless organizers clarify.
- Speaker said no mandatory technology or AI model in that session; check for later written constraints.
- SWE-bench was suggested as a task-package reference, while organizer interface/template details were still being finalized.

### Organizer questions to resolve
- Exact supplied repositories, versions and input format (Git URL or archive).
- Whether submission must use one repository or demonstrate switching across repositories.
- Exact task interface, `task.toml` schema and test-list format.
- Exact Harbor version/build.
- Whether more than five packages may be submitted.
- Whether external blind-solver models/APIs are permitted.
- Whether security-related task categories have restrictions.
- Whether novelty is checked against base commit, current upstream or both.

Do not invent answers.

## 4. Product scope

### In scope
Repository intake, commit pinning, adapters, baseline verification, repository understanding, candidate discovery, task specification, novelty/feasibility/clarity/diversity checks, reference patch generation, feature/regression tests, package creation, NOP/Oracle validation, additional test-strength checks, reproducible reports and a minimal operator interface.

### Out of scope for first prototype
Generic code audit, product-management reports, dummy-user simulations, production deployment, arbitrary repositories beyond event scope, multi-tenant SaaS, unsupported difficulty calibration, claims of fully autonomous correctness, and a large dashboard before the core pipeline works.

## 5. End-to-end workflow

1. Intake supported repository and selected commit.
2. Select repository adapter.
3. Clone/unpack and checkout exact commit.
4. Build and run original baseline tests.
5. Inspect modules, APIs, tests, dependencies and existing behaviour.
6. Discover feature opportunities.
7. Generate candidate tasks.
8. Reject vague, trivial, duplicate, infeasible or out-of-scope candidates.
9. Write precise `instruction.md` and acceptance criteria.
10. Generate reference implementation patch.
11. Generate feature tests and identify regression tests.
12. Package task in required interface.
13. Run baseline, NOP, Oracle and additional quality checks.
14. Accept only tasks that pass mandatory gates.
15. Store logs, metadata, rejected candidates and validity dossier.
16. Rerun from a clean environment to test repeatability.

If fewer than five valid tasks are found, report the shortfall. Do not fabricate output.

## 6. Architecture

### Repository adapter layer
Common interface for:
- clone/unpack;
- checkout commit;
- detect language/build/test tools;
- install dependencies;
- run baseline;
- discover tests;
- apply/revert patch;
- run feature/regression tests;
- package metadata.

Adapters: Click, Zod and JsonCpp. Start with one; demonstrate a second if feasible. Do not claim all adapters work until actually tested.

### Common factory engine
- Repository intelligence
- Candidate discovery
- Task specification
- Candidate quality review
- Reference patch generation
- Test generation
- Package assembly
- Run orchestration
- Evidence/report generation

### Quality engine
Mandatory: baseline, NOP, Oracle, regression protection, novelty and distinctness review.  
Additional differentiators: mutation testing, blind solver, repeatability and provenance.

### Interface
Build CLI first. Add a small dashboard only after the core works. Dashboard shows real repository/commit, run status, candidate counts, task status, logs and evidence. UI is not proof of execution.

## 7. Quality gates

### Mandatory
**G0 — Baseline:** original repository builds and relevant tests pass; record environment and logs.

**G1 — NOP:** feature tests fail without the patch due to the absence of the feature (either API-surface absence or behavioural assertion failure); regression tests pass. Separate genuine feature absence from test-code defects (syntax/import/fixture) and infrastructure failures.

**G2 — Oracle:** apply reference patch; feature and regression tests pass.

**G5 — Novelty:** intended behaviour is not already present in the pinned baseline. Inspect APIs, implementation and tests; symbol-name checks alone are insufficient. Current-upstream comparison is supplementary and must be separately defined.

**G6 — Distinctness:** compare requirements, behaviour, interactions, modules/files and test scenarios. Reject cosmetic variants and near-duplicates.

### Additional evidence
**G3 — Mutation testing:** create controlled incorrect variants; record killed, surviving, invalid and equivalent mutants separately. Surviving mutants may indicate test gaps. Mutation score is evidence, not proof of correctness.

**G4 — Blind solver:** independent model receives only task instruction and original repository, never reference patch or hidden tests. Record model, prompt, attempts and result. Success supports clarity/solvability; failure is not conclusive. Use only if organizer rules permit.

### Acceptance policy
Reject task if baseline unreliable, NOP does not demonstrate missing behaviour, Oracle fails, regression tests fail, environment crashes, instruction and tests disagree, feature already exists, or task is trivial/out-of-scope/duplicative. Report optional gates as `not_run` if not performed.

## 8. Task package

Follow the exact organizer schema. Conceptual structure:

```text
task_<id>/
├── instruction.md
├── solution/
│   └── implementation.patch
├── tests/
│   ├── feature_tests/
│   ├── test.sh
│   ├── fail_to_pass.json
│   └── pass_to_pass.json
├── environment/
│   └── Dockerfile
├── task.toml
└── evidence/
    ├── baseline.json
    ├── nop.json
    ├── oracle.json
    ├── mutation.json
    ├── blind_solver.json
    ├── novelty.json
    └── distinctness.json
```

The `evidence/` folder is a proposed addition, not a replacement for the official interface. Keep hidden solution/tests inaccessible to the evaluated agent.

Record repository URL, exact base SHA, license, language, test runner, environment/dependencies, instruction, patch hash, test commands/lists, gate outcomes, logs, prompt/config versions and run IDs.

## 9. Repository selection

Evaluate Click, Zod and JsonCpp on baseline reliability, setup, test speed/granularity, architecture clarity, feature opportunities, patch complexity, regression isolation, mutation cost and interface compatibility.

Click is only a tentative first experiment. Choose based on a clean baseline and successful one-task Harbor run, not assumption.

## 10. Technology

- Python: orchestration, adapters, generation and reports.
- Git: clone, commit pinning and patch management.
- Docker: isolated execution.
- Harbor: required event version/interface.
- Native test runners: pytest, vitest or CTest.
- Configurable LLM API: task/patch/test drafts.
- AST/static inspection: repository structure and changed-code analysis.
- Filesystem + JSON initially.
- React + Tailwind only for optional dashboard after CLI works.
- Environment variables for API keys; never commit secrets.

## 11. Judging strategy

| Criterion from session | Weight | Evidence |
|---|---:|---|
| Working implementation & repeatability | 25% | Reusable pipeline, clean reruns, adapter boundary |
| Validity & validation evidence | 25% | Baseline, NOP, Oracle, regression, raw logs |
| Meaningful task variation | 20% | Distinct tasks and comparison matrix |
| Originality & engineering judgment | 15% | Rejection gates, mutation evidence, trade-offs |
| Practical impact & communication | 15% | Coding-agent evaluation use case and clear demo |

Do not present a UI or AI-generated score as proof.

## 12. Delivery sequence

1. Confirm rules and establish baseline.
2. Build one complete task package.
3. Pass NOP and Oracle in Harbor.
4. Build reusable core and first adapter.
5. Add quality gates.
6. Generate candidate pool and select distinct tasks.
7. Scale to every task that passes gates.
8. Demonstrate second adapter if feasible.
9. Verify repeatability and isolation.
10. Prepare documentation, presentation and demo.

Detailed phase gates are in `02_Phases_and_Roadmap.md`.

## 13. Demo narrative

Show repository and commit, baseline, candidate generation, accepted/rejected candidates, multiple distinct tasks, instruction and patch, NOP, Oracle, regression, mutation result if implemented, clean rerun, evidence dossier and second adapter if working. Never fake results.

## 14. Final definition

**Quality-Verified Coding Task Factory** is a reusable, adapter-based pipeline that transforms a supported repository and pinned commit into multiple realistic feature-development task packages, each containing clear requirements, reference implementation and tests. It validates baseline, NOP, Oracle and regression behaviour, with additional checks for mutation resistance, novelty and meaningful task distinctness. It publishes every task that passes mandatory gates, targets at least five as required by the supplied written guide, and exceeds five only where submission rules permit.

**Maximize valid tasks, never merely generated tasks.**
