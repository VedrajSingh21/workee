> [!NOTE]
> **HISTORICAL REFERENCE (SUPERSEDED):** This document belongs to the Innodata AI Hackathon Track 1 (Coding Task Factory) phase of Workee. It is preserved for historical engineering context only and is superseded by `PRODUCT_VISION.md`, `CURRENT_STATE_AUDIT.md`, and `ARCHITECTURE.md`.

# Project Understanding: Quality-Verified Coding Task Factory

**Event:** Innodata AI Hackathon — Track 1: Coding Task Factory  
**Role:** Senior Software Architect, AI Engineer, and Technical Lead  
**Document Status:** Complete Architecture & Requirements Audit  

---

## 1. Executive Summary & Core Mission

The objective of **Track 1: Coding Task Factory** is not to generate static coding challenges or run a one-off LLM prompt script, nor is it to deliver a cosmetic dashboard. The deliverable is an **industrial, automated, repeatable software pipeline (Factory)** that takes an approved open-source repository at a pinned Git commit, inspects its architecture, autonomously generates substantive feature-development tasks, writes production-grade reference implementations and native test suites, packages them into the standard **Harbor 0.25.x** benchmark format, and validates them through empirical execution gates.

### The Guiding Axiom
> **"A generated task is only a candidate. A validated task is an output."**
> An AI-generated task has zero intrinsic validity until empirical execution proves it satisfies baseline stability, NOP failure (fails without the feature for the exact behavioural reason), and Oracle success (passes when the reference patch is applied) without introducing any regression.

---

## 2. Requirements & Hierarchy of Truth

When conflicting directives arise across competition documentation, the following strict hierarchy governs all architectural decisions:

```
┌─────────────────────────────────────────────────────────────┐
│ 1. Latest Official Organizer Instructions & Submission Spec │
├─────────────────────────────────────────────────────────────┤
│ 2. Supplied Written Participant Guide                       │
├─────────────────────────────────────────────────────────────┤
│ 3. Track 1 Slide Deck & Speaker Transcript Statements       │
├─────────────────────────────────────────────────────────────┤
│ 4. Team Architectural Decisions & Quality Enhancements      │
└─────────────────────────────────────────────────────────────┘
```

### Key Directives & Explicit Constraints
1. **Repository Constraints:** The factory must operate on permitted public repositories. The guide explicitly lists:
   - `pallets/click` (Python, `pytest`)
   - `colinhacks/zod` (TypeScript/JavaScript, `vitest`)
   - `open-source-parsers/jsoncpp` (C++, `CMake`/`CTest`)
2. **Pinned Versioning:** Every task must record the exact 40-character commit SHA (`base_commit`). No dynamic branch heads (`main`, `master`) are permitted.
3. **Substantive Feature Development:** The written guide strictly mandates **feature-development tasks**, explicitly excluding bug fixes (unless organizers explicitly issue a revised written scope). Tasks must not be trivial cosmetic edits (e.g. altering error strings, flag renames, color changes).
4. **Target Volume:** The minimum competition requirement is **five (5) distinct, substantive, fully verified tasks**. The factory architecture must not have an arbitrary upper ceiling: it must accept and package all valid candidates that pass every mandatory gate, while rejecting defective ones with complete provenance.
5. **Native Execution:** Generated solutions and tests must use the repository's native programming language, build toolchains, dependencies, and test runners.
6. **Task Interface & Package Spec:** Task artifacts must strictly comply with the SWE-bench / Harbor standard:
   - `instruction.md`: Precise problem description, requirements, constraints, and acceptance criteria.
   - `solution/implementation.patch`: Clean, focused unified diff applying to `base_commit`.
   - `tests/`: Feature tests (`fail_to_pass.json`), regression test suite (`pass_to_pass.json`), and executable test runner (`test.sh`).
   - `environment/Dockerfile`: Container specification reproducing the exact runtime.
   - `task.toml`: Metadata specification matching Harbor 0.25.x.
   - `evidence/`: Verification dossier containing logs for baseline, NOP, Oracle, regression, novelty, and mutation results.

---

## 3. The Core Problem vs. Proposed Solution

### The Core Problem in Benchmark Task Generation
Modern coding-agent benchmarks (such as SWE-bench, HumanEval, and repo-level evaluations) suffer from severe limitations:
1. **Static Datasets & Contamination:** Static tasks quickly leak into LLM training sets, invalidating benchmark scores.
2. **High Human Authoring Cost:** Crafting high-quality software engineering tasks with isolated Dockerfiles, fail-to-pass tests, and regression harnesses costs hundreds of engineering hours per task.
3. **Flimsy AI Wrappers:** Naive LLM pipelines generate code and tests that hallucinate non-existent APIs, produce syntax errors disguised as test failures, write tautological tests that pass regardless of implementation, or induce breaking regressions in existing code.

### The Solution: The Quality-Verified Coding Task Factory
Our solution is an autonomous pipeline built on a robust plug-and-play adapter architecture:

```
                                  CODING TASK FACTORY
  ┌─────────────────────────────────────────────────────────────────────────────────────────┐
  │                                                                                         │
  │  Repository Intake ──► Repo Intelligence ──► Feature Discovery ──► Specification Engine  │
  │     (Git/SHA)              (AST/APIs)         (Opportunity Pool)     (instruction.md)   │
  │                                                                             │           │
  │                                                                             ▼           │
  │  Packaging Engine  ◄── Execution Gates   ◄── Test Synthesis    ◄── Solution Synthesis   │
  │   (Harbor/TOML)       (G0,G1,G2,G5,G6)     (fail/pass_to_pass)      (implementation)    │
  │                                                                                         │
  └─────────────────────────────────────────────────────────────────────────────────────────┘
```

1. **Repository Intelligence:** Discovers modules, exported symbols, dependency graphs, and existing test suites using deterministic static analysis (AST/CST) coupled with LLM semantic reasoning.
2. **Candidate Discovery & Spec Drafting:** Generates an over-provisioned pool of candidate feature tasks (e.g., generating 10–15 candidates to yield >= 5 verified tasks) with explicit acceptance criteria, API signatures, and boundary edge cases.
3. **Dual Synthesis:** Synthesizes the reference patch (`implementation.patch`) and dedicated test cases designed to exercise the new functionality without modifying existing regression tests.
4. **Empirical Gate Verification:** A 3-state deterministic execution engine verifies:
   - **G0 (Baseline):** Unmodified repo at `base_commit` passes existing test suites.
   - **G1 (NOP):** Adding feature tests without the patch yields failures *specifically* because the feature is absent (either API-surface absence or behavioral assertion failure, not due to compile/syntax/import/fixture defects or infrastructure crashes). Regression tests pass.
   - **G2 (Oracle):** Applying the patch causes all feature tests and all regression tests to pass.
   - **G5 (Novelty):** Validates that proposed behavior does not already exist in the baseline repository.
   - **G6 (Distinctness):** Computes architectural, lexical, and structural similarity across candidates to guarantee diverse problem vectors.
   - **G3 (Mutation Testing):** Injects controlled syntactic mutations into the reference patch to verify that feature tests actually detect faulty implementations.

---

## 4. Architectural Boundaries & Module Decomposition

To prevent brittle monolithic code, the factory is decoupled into isolated layers:

```
src/task_factory/
├── adapters/                  # Repository-specific isolation layer
│   ├── base.py                # Abstract Base Class: RepoAdapter
│   ├── click_adapter.py       # Pallets/Click (Python, pytest)
│   ├── zod_adapter.py         # Colinhacks/Zod (TypeScript, vitest)
│   └── jsoncpp_adapter.py     # JsonCpp (C++, CMake)
├── intelligence/              # Static & Semantic Repo Analysis
│   ├── ast_parser.py          # Code structure, exported symbols, types
│   ├── test_collector.py      # Discovers test suites, baseline runners
│   └── feature_miner.py       # Discovers extension points & hooks
├── generator/                 # LLM Orchestration & Prompt Versioning
│   ├── prompt_manager.py      # Versioned system & user prompt templates
│   ├── spec_generator.py      # Generates structured instruction.md
│   ├── solution_generator.py  # Generates unified git diffs
│   └── test_generator.py      # Generates fail-to-pass & regression tests
├── validation/                # Empirical Execution Engine
│   ├── runner.py              # Containerized execution wrapper (Docker/Harbor/Subprocess)
│   ├── gates/
│   │   ├── baseline_gate.py   # G0
│   │   ├── nop_gate.py        # G1
│   │   ├── oracle_gate.py     # G2
│   │   ├── novelty_gate.py    # G5
│   │   ├── distinctness.py    # G6
│   │   └── mutation_gate.py   # G3
│   └── failure_classifier.py  # Distinguishes infra failures from test failures
├── packager/                  # SWE-bench & Harbor 0.25.x Exporter
│   ├── harbor_packager.py     # Builds task.toml, instruction.md, patches, tests
│   └── evidence_exporter.py   # Compiles validation dossier and JSON logs
└── cli/                       # Operator CLI Entrypoints
    └── main.py                # CLI commands for discover, generate, validate, package
```

---

## 5. Definition of Done for a Competition-Ready Submission

A task is officially complete and eligible for final packaging when:
1. It originates from an approved repository and recorded 40-char SHA.
2. All baseline tests pass on clean checkout.
3. It represents a non-trivial, distinct feature addition.
4. It compiles and applies cleanly without merge conflicts or whitespace corruption.
5. It fails NOP cleanly with assertions proving absent functionality.
6. It passes Oracle cleanly with 100% feature test pass rate and 0% regression failures.
7. Its task package complies strictly with Harbor 0.25.x file hierarchy and schema.
8. A complete evidence dossier containing machine-readable execution logs is packaged alongside the task.
