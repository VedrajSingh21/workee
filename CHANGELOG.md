# Changelog

All notable changes to **Workee** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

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
