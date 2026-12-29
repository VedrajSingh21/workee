# Third-Party Notices and Dependencies

Workee-authored source code and Core routing assets are licensed under the [MIT License](LICENSE) (`Copyright (c) 2026 Vedraj Singh`). The distributed experimental neural adapter is separately licensed under Apache-2.0, as documented below. Package metadata describes the combined distribution as `MIT AND Apache-2.0`; this does not relicense the Workee core or the adapter.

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

## Optional local neural model

The optional `[neural]` extra uses PyTorch (BSD-style), Transformers (Apache-2.0), PEFT (Apache-2.0), and Safetensors (Apache-2.0); these are not imported by default Workee Core routing. The experimental adapter is derived from [HuggingFaceTB/SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct), revision `12fd25f77366fa6b3b4b768ec3050bf629380bac` (Apache-2.0). Base weights are not distributed here. Adapter-specific license and provenance are in the adapter directory; the Workee-authored Core router code/data remain MIT. No hosted inference calls are needed.
