# Third-Party Notices and Dependencies

Workee is licensed under the [MIT License](LICENSE) (`Copyright (c) 2026 Vedraj Singh`).

This document summarizes the third-party packages declared in `pyproject.toml` and `requirements-ci.txt`. No incompatible copyleft code is bundled into `src/task_factory/`.

| Package | Role | Declared Specifier | License |
|---|---|---|---|
| `pytest` | Core test runner | `>=8.0.0` (CI: `>=9.0.3`) | MIT |
| `PyYAML` | YAML parsing for config/Harbor tasks | `>=6.0` (CI: `==6.0.2`) | MIT |
| `google-genai` | Optional Gemini AI provider (`[agent]`, `[dev]`) | `>=1.0.0` | Apache-2.0 |
| `ruff` | Optional linter/formatter (`[dev]`) | `>=0.3.0` | MIT |
| `mypy` | Optional static type checker (`[dev]`) | `>=1.9.0` | MIT |
| `harbor` | Optional container benchmark runner (CI only) | `==0.25.0` | Apache-2.0 |

When using the optional `github` / `copilot` AI provider (`GitHubModelsProvider`), requests are sent via Python's standard library `urllib.request` to the user-configured GitHub Models API endpoint using the user's own `GITHUB_TOKEN`.
