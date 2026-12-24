# Workee agentic CLI architecture and implementation audit

This document describes the developer-intelligence product (Workee), distinct from the historical Click/Harbor benchmark task factory. The initial audit was based on main at `6d25ffe4bcd16d76c47cbec5b40bad7913f7e923`: 351 repository tree entries covering application source, CLI, provider adapters, tests, workflows, contribution and security guidance, and historical benchmark fixtures. The current README and contribution rules take precedence over the older RepoMind architecture proposal.

## What already existed and what was missing

| Area | Existing implementation | Integration now added |
| --- | --- | --- |
| Project understanding | Bounded scanner, language inventory, AST/structural analysis, explainer | One shared scan feeds specialist evidence and CTO context |
| Security & quality | Static Python, JS/TS and Go checks, inferred model review and patch suggestions | Confirmed deterministic Python changes enter a bounded CTO plan; other suggestions stay marked inferred |
| Test engineer | Python and JS/TS test generation, optional pytest | Generate missing Python test scaffolds without writing; actual local execution is an opt-in |
| Product and gaps | Technical gap rules, feature suggestions and simulated personas | Factual missing README scaffold and explicit feature recommendations, with simulation labeled |
| AI CTO | Conversational tools and a team summary; standalone fixer | Structured coordinator, interactive team context, preview/apply orchestration and staged model-authored feature edits |
| Providers | BYOK Gemini, GitHub Models, OpenAI, OpenRouter, local Ollama, offline mock | Specialist inference honors configured backends rather than silently ignoring some options |
| Safety | Path checks, tool schema and confirmation policy | Explicit selected project boundary, no remote test execution, secret/path filtering, immutable exact plan, atomic edits and conflict-aware rollback |
| Legacy benchmark | Intake, discovery, specs, solutions, feature tests and G0–G6 validation | Preserved; no benchmark implementation or CI workflow changed |

The former implementation was not empty: `workee team` ran actual specialist analyzers, but its final report contained only summaries and was disconnected from the CTO's direct file-change loop. Existing exposed CLI functionality and the contribution guidelines are retained, not replaced by a second architecture.

## Agent team

```
local project OR validated public GitHub URL
  │
  ├─ bounded filesystem/technology scan
  │
  ├─ Architect Agent           → architecture and evidence
  ├─ Security & Quality Agent  → confirmed static findings + optional inferred review
  ├─ Test Engineer Agent       → generated test scaffolds and execution status
  │
  └─ Product & Gap Agent       → consumes scan + quality evidence;
                                 identifies gaps, feature ideas, optional simulated personas
                      │
               AI CTO coordinator
                      │
             prioritized plan / exact proposed diffs
                      │
             explicit review (trusted LOCAL only)
                      │
             apply → syntax check → optional pytest
                      │
                result or planned-file rollback
```

The architect, auditor and test engineer run concurrently on the shared scan. Product/gap analysis runs after its dependencies, followed by CTO synthesis. Offline mode uses actual deterministic engines, not purported LLM calls. Configured model-backed agents provide inferred quality, feature and audience reasoning, while the architect and test generator retain deterministic evidence. Every persona is simulated, never a real user's feedback.

## Usage

```bash
workee team https://github.com/owner/repo --provider mock --json
workee cto /path/to/trusted/repo --provider mock
workee improve /path/to/trusted/repo --provider mock --json
workee improve /path/to/trusted/repo --apply --run-tests
```

The CTO REPL supports `team audit`, `plan improvements`, and `apply improvement <plan-id> with tests`. With a configured real model, the tool registry additionally permits `stage_project_change` for an inferred new file or exact snippet replacement in a *previously planned local project*. It stages in memory only. A new plan ID binds the path and original/replacement bytes. The user reviews the exact full diff before application. Noninteractive conversational calls cannot approve edits. The standalone CLI supports an explicit `--apply --yes` for scripted local plans.

### Verified boundaries

- GitHub URLs are read-only. A temporary clone is a disposable directory, not an OS sandbox. Workee will not execute tests from a GitHub URL even with `--yes`. To execute code, explicitly choose a trusted local checkout.
- No GitHub write adapter, autonomous pull-request merge, arbitrary shell execution or unattended model-driven edits are added by this workflow.
- Static AST validation is **not** behavioral correctness. `APPLIED_STATIC_ONLY` is distinct from `APPLIED_AND_TESTED`. A failed optional pytest run restores the planned files unless independent changes prevent safe rollback; that conflict is surfaced instead of overwriting the changes.
- Automatic patch candidates are limited to small confirmed Python patches and missing-doc/test scaffolds. An LLM proposal is explicitly inferred and requires exact review. Existing legacy CLI commands remain available.
- The plan does not guarantee all vulnerabilities or missing features were discovered. Large or unsupported projects require further analysis, and generated test scaffolds need review. Real model inference depends on authorized provider configuration and might incur provider charges. Tests use deterministic or mocked adapters, not live services.

## Regression verification

The initial baseline revealed an invalid ancestor `.git` marker being treated as a repository and an absent pinned Click legacy fixture. The workspace indexing boundary was corrected. The legacy fixture was restored using `workee intake --repo click --commit 934813e4d421071a1b3db3973c02fe2721359a6e` in an ignored local directory. All 26 initially failing tests passed in a targeted rerun. New regression tests cover the actual team report, exact local plan, decline/stale detection, generated files, explicit plan application, test failure rollback, successful trusted-local pytest, read-only remote repository, path confinement, remote test denial, model proposal staging and mocked routing across every supported configured inference backend. No API keys or live model calls were required.

See [CLI reference](CLI_REFERENCE.md), [contribution rules](../CONTRIBUTING.md) and [regression tests](../tests/unit/intelligence/test_cto_improvement.py).

Final local verification: the full suite with pinned legacy fixture restored returned **608 passed, 3 skipped, 0 failed**. The final dedicated CTO regression suite (including an additional remote-quality `--yes` denial test) returned **14 passed**. Ruff and Mypy passed (110 source files). The workflow verifier harness passed 31/31 cases. Installed CLI `workee --version`, configuration validation, repository scan, actual GitHub Workee team audit, local improvement plan/application and rollback smoke checks passed. No live model service or protected GitHub mutations were exercised by those tests.
