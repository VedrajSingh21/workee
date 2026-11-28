# Changelog

All notable changes to the Coding Task Factory project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased]

### Added
- Open-source repository documentation (`README.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md`).
- Structured GitHub issue templates for bug reporting and feature requests.
- Standardized pull request template with verification checklists.
- Architectural specifications and lifecycle review for Click 8.1.8 Candidate 1 (declarative mutually exclusive options).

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
