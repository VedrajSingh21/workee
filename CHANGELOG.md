# Changelog

All notable changes to **Workee** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [0.1.1] — Alpha patch candidate

### Fixed
- Python entry-point detection in repository reports (external contributor's PR #28).
- Clear configuration recovery and consistent local-vs-legacy TOML selection; nested command-help typos return a failure status instead of silently showing unrelated help.
- Release wheel metadata uses SPDX licensing and includes the required original license/notice files.

### Added
- Isolated first-time installation and troubleshooting guidance.
- Installed-wheel onboarding failure checks; verify package metadata, executable aliases and help agree on the version.
- Independent authored Core routing challenge report, with separate coverage and selective-accuracy results. The shipped model and its original held-out benchmark are unchanged.

This is a local-first pre-release; it is not a production-ready autonomous coding tool. See the [release boundary](docs/RELEASE_READINESS.md) for product limits.

## Executable local-first release milestone (2026-12-24)

- Default CTO uses the trained local Core router; documented exact read-only aliases and single-prompt CTO mode.
- Optional model providers require explicit selection, including when ambient service tokens exist.
- First-run local configuration validates without historical benchmark directories; legacy validation remains available.
- Removed tautological generated tests and fake passing package placeholders; manual packages report incomplete solution/test status and refuse stale output reuse.
- Corrected JS/TS scaffold relative imports and Windows task metadata escaping; non-Python runner execution is not claimed.
- Added installed-wheel end-to-end smoke gate on Windows and Linux, including rollback, PR severity and real-repository audit evidence.

## [Unreleased]

### Added
- Workee Core trained role dispatcher: authored balanced training/validation/test corpus, inspectable JSON weights, reproducible trainer/evaluator, local specialist routing, optional experimental SmolLM2 LoRA adapter and model card.
- Unified specialist evidence and CTO coordinator output for `workee team` and interactive `workee cto`.
- `workee improve` read-only plan and reviewed bounded local application, missing test and documentation scaffolds, optional pytest verification, conflict-aware rollback.
- Conversational team audit, plan, inferred feature staging and exact-plan application actions.

### Fixed
- Preserve canonical LF model corpus and exported JSON on Windows; reproducible fingerprints and learned weights are unchanged.
- Explicit workspace confinement and invalid ancestor Git marker handling; remote CTO sessions cannot edit local projects.
- All configured model backends route through specialist inference paths with their own model defaults.
- Remote GitHub audits cannot run cloned code; inferred and sensitive/unsafe patch paths are excluded from automated deterministic application.

## [0.1.0] - 2026-12-22

### Added
- **Local-First Developer Intelligence CLI:** `workee scan`, `workee explain`, `workee quality`, `workee test-gen`, `workee gaps`, `workee audience` (`[SIMULATED]`), `workee cto`, `workee package`, `workee fix`, `workee team`, `workee pr-review`, and `workee setup`.
- **Multi-Model BYOK + Local LLM Support:** `GitHubModelsProvider` (`copilot`), `OpenAIProvider`, `OpenRouterProvider`, `GeminiProvider`, and local `OllamaProvider` (`http://localhost:11434/v1`).
- **Reusable GitHub PR Review Action:** `.github/actions/workee-pr-review/action.yml` with diff-scoped checks and auto-commenting.
- **Open-Source & CI Infrastructure:** `Workee CI` (Ubuntu + Windows, Ruff, Mypy, unit tests, CLI smoke), `THIRD_PARTY_NOTICES.md`, `SUPPORT.md`, and updated `CONTRIBUTING.md` / `SECURITY.md`.

---

## [Phase 0 Milestone] - 2026-11-28

### Added
- Initial project structure and repository configuration schema (`config/repository.yaml`).
- Minimal working Harbor 0.25.0 smoke-test task package (`tasks/harbor_smoke_test/`).
- GitHub Actions CI workflow (`.github/workflows/harbor_smoke_test.yml`) executing 9 verification steps:
  - Dependency installation with pinned `pyyaml==6.0.2` and `harbor==0.25.0`.
  - Workflow verifier harness execution with 31 positive and negative test cases.
  - Harbor task linting and execution with an oracle agent in a Docker container.
  - Strict reward extraction and ISO-8601 UTC timestamp validation.
  - Smoke-test result artifact packaging.
- Pytest baseline reproducibility evidence for `pallets/click` at commit `934813e4d421071a1b3db3973c02fe2721359a6e` (650 tests collected, 637 passed, 12 skipped, 1 xfailed).
