> [!NOTE]
> **HISTORICAL REFERENCE (SUPERSEDED):** This document belongs to the Innodata AI Hackathon Track 1 (Coding Task Factory) phase of Workee. It is preserved for historical engineering context only and is superseded by `PRODUCT_SCOPE.md` and `CURRENT_STATE_AUDIT.md`.

# Coding Task Factory — Complete Feature Inventory

Feature priorities:
- **P0 — Core/mandatory:** needed for event compliance or a usable factory.
- **P1 — High-value:** strengthens validity, repeatability or differentiation.
- **P2 — Optional:** only after core works.
- **Future:** not part of the first prototype.

## A. Repository intake and management

| Feature | Priority | Description |
|---|---|---|
| Repository source input | P0 | Accept organizer-provided input format. |
| Supported repository validation | P0 | Reject unsupported/disallowed repositories. |
| Adapter selection | P0 | Select matching repository adapter. |
| Commit selection | P0 | Choose stable starting version. |
| Full SHA capture | P0 | Record exact 40-character base commit. |
| License metadata | P0 | Record license details. |
| Clone/unpack | P0 | Prepare source repository. |
| Clean workspace | P0 | Isolate task/run state. |
| Repository cache | P2 | Reuse clones safely. |
| Multiple adapters | P1 | Reuse common engine across permitted repos. |
| Support diagnostics | P1 | Explain why input cannot be processed. |

## B. Repository intelligence

| Feature | Priority | Description |
|---|---|---|
| Language/toolchain detection | P0 | Detect language, build system and test runner. |
| Project structure inspection | P0 | Map modules and important directories. |
| Dependency inspection | P0 | Identify environment requirements. |
| Test discovery | P0 | Find test suites and commands. |
| Baseline test execution | P0 | Run original tests. |
| Public API inspection | P1 | Identify exported interfaces. |
| AST/symbol inspection | P1 | Understand code structure. |
| Existing behaviour mapping | P1 | Connect APIs, implementation and tests. |
| Change-history inspection | P2 | Use commit history as context. |
| Feature opportunity discovery | P0 | Find plausible feature extensions. |
| Repository report | P2 | Summarize repository context. |

## C. Candidate task generation

| Feature | Priority | Description |
|---|---|---|
| Candidate generation | P0 | Generate more candidates than final target. |
| Feature-development focus | P0 | Follow written guide scope. |
| Structured task specification | P0 | Requirements, acceptance criteria, edge cases. |
| Scope constraints | P0 | Define what must/must not change. |
| Behavioural requirements | P0 | Describe observable behaviour. |
| Candidate regeneration | P1 | Retry weak candidates. |
| Candidate provenance | P1 | Record model, prompt and source context. |
| Human review | P1 | Review candidates before expensive generation. |
| Candidate ranking | P2 | Prioritize candidates; never replace hard gates. |

## D. Task quality and selection

| Feature | Priority | Description |
|---|---|---|
| Clarity check | P0 | Detect vague/contradictory requirements. |
| Feasibility check | P0 | Check fit with repo and scope. |
| Non-triviality check | P0 | Reject cosmetic/trivial tasks. |
| Base-commit novelty | P0 | Check behaviour absent from baseline. |
| Meaningful distinctness | P0 | Prevent superficial task variations. |
| Rejection reasons | P0 | Explain candidate rejection. |
| Task comparison matrix | P1 | Compare behaviour, files, modules, APIs and tests. |
| Duplicate detection | P1 | Find overlapping requirements. |
| Current-upstream comparison | P2 | Supplement base-commit novelty. |
| Human adjudication | P1 | Resolve uncertain cases. |
| Output count management | P0 | Accept all valid tasks; target at least five. |

## E. Reference solution generation

| Feature | Priority | Description |
|---|---|---|
| Reference patch generation | P0 | Implement task requirements. |
| Patch application check | P0 | Verify clean application to pinned commit. |
| Build/compile check | P0 | Confirm modified repo builds. |
| Requirement-to-code traceability | P1 | Link criteria to implementation. |
| Patch review | P1 | Detect unrelated changes/scope creep. |
| Patch hash/provenance | P1 | Record artifact identity. |
| Manual correction log | P0 | Transparently record human fixes. |
| Automatic patch repair | P2 | Retry after diagnosable failures. |

## F. Tests and regression protection

| Feature | Priority | Description |
|---|---|---|
| Feature test generation | P0 | Test new behaviour. |
| Positive tests | P0 | Verify expected behaviour. |
| Negative tests | P0 | Verify invalid cases. |
| Boundary/edge tests | P0 | Test limits and edge conditions. |
| Regression selection | P0 | Protect existing behaviour. |
| Test runner generation | P0 | Use repository-native commands. |
| `fail_to_pass.json` | P0 | Feature tests expected to fail before patch. |
| `pass_to_pass.json` | P0 | Regression tests expected to keep passing. |
| Test isolation | P0 | Avoid masking infra errors. |
| Test leakage checks | P1 | Hide tests from evaluated agent. |
| Test-to-requirement mapping | P1 | Link tests to acceptance criteria. |
| Test adequacy review | P1 | Identify untested behaviours. |

## G. Required validation

| Feature | Priority | Description |
|---|---|---|
| Baseline (G0) | P0 | Original repository tests pass. |
| NOP (G1) | P0 | Feature tests fail without patch; regression passes. |
| Oracle (G2) | P0 | Feature and regression tests pass with patch. |
| Regression protection | P0 | Preserve existing behaviour. |
| Harbor integration | P0 | Use required version/interface. |
| Environment failure classification | P0 | Separate infra crashes from test outcomes. |
| Raw validation logs | P0 | Preserve evidence. |
| Result/reward capture | P0 | Record actual outputs. |

## H. Additional verification

| Feature | Priority | Description |
|---|---|---|
| Mutation testing (G3) | P1 | Test whether tests catch controlled incorrect variants. |
| Mutant classification | P1 | Killed, surviving, invalid, equivalent. |
| Survivor analysis | P1 | Identify possible test gaps. |
| Test improvement loop | P2 | Add tests for surviving mutants and rerun. |
| Blind solver (G4) | P1 | Independent model sees instruction and original repo only. |
| Solver isolation | P1 | Hide patch and hidden tests. |
| Solver attempt log | P1 | Record model, prompt, attempts and outcome. |
| Repeatability reruns | P1 | Clean-environment reruns. |
| Deterministic validation | P1 | Keep validation repeatable despite AI variability. |
| Provenance manifest | P1 | Record commit, environment, prompts/config and hashes. |
| Difficulty calibration | Future | Only with defensible measurement. |
| Multi-model consensus | P2 | Review signal, not correctness proof. |

## I. Packaging

| Feature | Priority | Description |
|---|---|---|
| `instruction.md` generation | P0 | Evaluator-facing requirements. |
| `solution/` output | P0 | Reference patch. |
| `tests/` output | P0 | Tests and runners. |
| `environment/` output | P0 | Dockerfile/setup. |
| `task.toml` generation | P0 | Repository/version/license metadata per schema. |
| Organizer interface compliance | P0 | Match exact package schema. |
| Evidence dossier | P1 | Store gate results and logs. |
| Package integrity check | P0 | Verify required files/paths. |
| Package export | P0 | Produce complete task directories. |
| Package versioning | P1 | Track revisions and validation state. |

## J. Reporting and interface

| Feature | Priority | Description |
|---|---|---|
| CLI run command | P0 | Operate factory without dashboard. |
| Run status/logging | P0 | Show stage and failures. |
| Candidate summary | P1 | Generated/rejected/accepted counts. |
| Rejection report | P1 | Explain why candidates failed. |
| Task detail report | P1 | Instruction, patch, tests and evidence. |
| Validity dossier | P1 | Gate outcomes and raw log locations. |
| Repository dashboard | P2 | Visual run overview. |
| Task comparison UI | P2 | Show task diversity. |
| Downloadable report | P2 | Export evidence. |
| Live progress UI | P2 | Optional long-run progress. |

## K. Security and operations

| Feature | Priority | Description |
|---|---|---|
| API keys in environment | P0 | Keep secrets out of source. |
| Secret-safe logging | P0 | Prevent credential leaks. |
| Isolated execution | P0 | Run repo code/tests in containers. |
| Resource/time limits | P1 | Prevent runaway execution. |
| Workspace cleanup | P1 | Remove temporary state safely. |
| Network restrictions | P1 | Limit execution network where feasible. |
| Failure recovery | P1 | Retry transient infra failures safely. |
| Run IDs | P1 | Trace artifacts to a run. |
| Audit trail | P1 | Preserve manual edits/decisions. |
| Reproducible setup | P0 | Pin and document tools/dependencies. |

## L. Demo and submission

| Feature | Priority | Description |
|---|---|---|
| End-to-end demo | P0 | Repository to accepted packages. |
| Real validation evidence | P0 | Show actual logs/results. |
| Architecture diagram | P0 | Explain engine and adapters. |
| Methodology document | P0 | Explain generation and gates. |
| Sample outputs | P0 | Include real task examples. |
| Failure/rejection examples | P0 | Demonstrate engineering judgment. |
| Official presentation deck | P0 | Use organizer template. |
| Demo video | P0 | Show reproducible workflow. |

## Recommended build order

1. Repository intake, commit pinning and baseline.
2. One complete task package.
3. NOP, Oracle and regression through Harbor.
4. Common factory engine and first adapter.
5. Candidate generation and selection.
6. Novelty and meaningful distinctness.
7. Mutation testing.
8. Blind solver if permitted.
9. Scale to all tasks that pass.
10. Second adapter and dashboard only after core works.

## Explicitly avoid

- Generic GitHub code audit as main product.
- AI quality scores presented as proof.
- Cosmetic task variations.
- Hardcoded outputs presented as reusable factory.
- Mock validation indicators.
- Multi-repository claims without a second real adapter run.
- Claims of 100% accuracy or fully autonomous correctness.
