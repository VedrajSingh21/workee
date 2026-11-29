# Task Factory CLI Reference Guide

The `task-factory` command-line interface provides deterministic, local-first workflows for benchmark task generation, packaging, and quality validation.

> **Zero Cloud / LLM Independence:**  
> The `task-factory` CLI operates 100% locally using static analysis, deterministic template generation, and local test runners. It does **not** require any LLM provider, cloud account, remote API key, or graphical interface.

---

## 1. Installation

### Development Environment (pip / uv):
```bash
# Clone the repository
git clone https://github.com/VedrajSingh21/coding-task-factory.git
cd coding-task-factory

# Install in editable mode with console script entry point
uv pip install -e . --no-deps
```

Verify that the CLI console script entry point is active:
```bash
task-factory --version
# Output: task-factory 0.1.0

task-factory --help
```

---

## 2. Configuration & Precedence

`task-factory` evaluates configuration settings with strict, predictable precedence:
$$\text{Explicit CLI Arguments} > \text{Project Configuration TOML} > \text{Documented Defaults}$$

### Configuration Search Order:
1. `--config-path <path>` (explicit CLI flag; accepted globally before or after subcommands)
2. `.taskfactory.toml` in current working directory
3. `config/task_factory.toml`
4. Default built-in settings

### Configuration Schema (`config/task_factory.toml`):
```toml
[task_factory]
workspace_root = "workspace"
tasks_dir = "tasks"
intake_dir = "workspace/intake"
default_repo = "click"
python_bin = "python"
timeout_seconds = 180.0

[task_factory.pinned_commits]
click = "934813e4d421071a1b3db3973c02fe2721359a6e"
```

### Configuration Field Status:
| Field | Status | Runtime Operational Consumption |
| :--- | :--- | :--- |
| `default_repo` | **Operational** | Default repository ID when `--repo` is omitted across commands |
| `pinned_commits` | **Operational** | Default repository commit SHA when `--commit` is omitted |
| `workspace_root` | **Operational** | Base directory for analysis, discovery, specs, solutions, test outputs |
| `tasks_dir` | **Operational** | Path for benchmark task packages discovery and validation |
| `intake_dir` | **Operational** | Base checkout directory for intake and worktree validation |
| `python_bin` | **Operational** | Executable passed to `QualityValidationEngine`, `FeatureTestRunner`, and gate subprocesses |
| `timeout_seconds` | **Operational** | Subprocess execution timeout passed to `RepositoryIntakeService.intake`, `QualityValidationEngine`, and gates |

### Inspecting & Validating Configuration:
```bash
# Display resolved configuration
task-factory config show

# Output structured JSON
task-factory config show --json

# Validate configuration structure, directory existence, approved repos, commit SHAs, python executable, and timeouts
task-factory config validate

# Output validation status and any diagnostic errors as JSON
task-factory config validate --json
```

---

## 3. Command Reference

All operational commands automatically inherit configured defaults (`default_repo`, `intake_dir`, `workspace_root`, `tasks_dir`, `pinned_commits`, and `timeout_seconds`). Any explicit CLI flag overrides the configuration.

### `task-factory intake`
Fetches and clones an approved repository at an immutable Git commit SHA.
```bash
task-factory intake
```
- **Optional:** `--commit <sha40>` (defaults to `config.pinned_commits[repo]`), `--repo <id>` (defaults to `config.default_repo`, e.g. `click`), `--workspace <dir>` (defaults to `config.intake_dir`), `--config-path <path>`, `--json`

---

### `task-factory analyze`
Statically inspects repository AST and extracts public API inventory and extension points.
```bash
task-factory analyze
```
- **Optional:** `--commit <sha40>` (defaults to `config.pinned_commits[repo]`), `--repo <id>` (defaults to `config.default_repo`), `--workspace <dir>` (defaults to `config.intake_dir`), `--output <path>`, `--config-path <path>`, `--json`

---

### `task-factory discover`
Identifies candidate feature opportunities and capability gaps against the clean baseline.
```bash
task-factory discover
```
- **Optional:** `--commit <sha40>` (defaults to `config.pinned_commits[repo]`), `--repo <id>` (defaults to `config.default_repo`), `--workspace <dir>` (defaults to `config.intake_dir`), `--output <path>`, `--overwrite`, `--config-path <path>`, `--json`

---

### `task-factory generate-specs`
Translates accepted feature opportunities into structured, evidence-backed task specifications.
```bash
task-factory generate-specs
```
- **Optional:** `--commit <sha40>` (defaults to `config.pinned_commits[repo]`), `--repo <id>` (defaults to `config.default_repo`), `--workspace <dir>` (defaults to `config.intake_dir`), `--discovery <path>`, `--output <path>`, `--overwrite`, `--config-path <path>`, `--json`

---

### `task-factory generate-solutions`
Generates minimal, surgical reference implementation patches against the pinned repository baseline.
```bash
task-factory generate-solutions
```
- **Optional:** `--commit <sha40>` (defaults to `config.pinned_commits[repo]`), `--repo <id>` (defaults to `config.default_repo`), `--workspace <dir>` (defaults to `config.intake_dir`), `--spec-path <path>`, `--output-dir <dir>`, `--overwrite`, `--config-path <path>`, `--json`

---

### `task-factory generate-tests`
Builds independent behavioral test suites from validated task specifications.
```bash
task-factory generate-tests
```
- **Optional:** `--commit <sha40>` (defaults to `config.pinned_commits[repo]`), `--repo <id>` (defaults to `config.default_repo`), `--workspace <dir>` (defaults to `config.intake_dir`), `--spec-path <path>`, `--solutions-dir <dir>`, `--output-dir <dir>`, `--skip-validation`, `--overwrite`, `--config-path <path>`, `--json`

---

### `task-factory tasks`
Lists and inspects packaged benchmark tasks.
```bash
# List all discovered benchmark tasks (defaults to config.tasks_dir)
task-factory tasks list

# Inspect detailed metadata for a task package
task-factory tasks info click_option_dependent

# Specify custom tasks directory or config path
task-factory tasks list --tasks-dir custom_tasks --config-path custom.toml

# JSON output
task-factory tasks list --json
task-factory tasks info click_option_dependent --json
```

---

### `task-factory validate`
Executes unified quality gates across benchmark tasks with deterministic fail-closed semantics.
```bash
# Execute full quality validation on all benchmark tasks
task-factory validate

# Validate a specific task package
task-factory validate --task click_option_dependent

# Diagnostic fast subset (strictly cannot produce an overall task PASS)
task-factory validate --fast-baseline

# Custom tasks directory or config path
task-factory validate --tasks-dir custom_tasks --config-path custom.toml
```

#### Quality Gates Evaluated:
- **G0 (Baseline Integrity):** Verifies pristine checkout and runs full baseline regression.
- **G1 (NOP Validation):** Verifies all feature test files fail on unpatched baseline.
- **G2 (Oracle Validation):** Applies reference patch and verifies 100% of feature tests pass.
- **G3 (Mutation Testing):** Returns `NOT_RUN` when disabled; fails if enabled without mutation engine.
- **G4 (Blind Solver Validation):** Returns `NOT_RUN` when disabled; fails if enabled without solver agent.
- **G5 (Feature Novelty):** AST analysis confirms feature is absent from baseline.
- **G6 (Task Distinctness):** Confirms distinct symbols, non-trivial test counts ($\ge 3$), and unique patches.

---

### `task-factory agent`
Launches the optional conversational terminal AI agent atop the factory core.
```bash
# Launch interactive conversational terminal session (defaults to mock provider)
task-factory agent

# Execute a single-turn natural language prompt without entering REPL
task-factory agent --prompt "Inspect the Click repository"

# Connect with live Gemini model provider (requires GEMINI_API_KEY environment variable)
task-factory agent --provider gemini
```

#### Key Capabilities & Safety Controls:
- **Zero Arbitrary Execution:** Operates strictly via an action registry; the model never executes arbitrary shell commands.
- **Confirmation Boundary:** Read-only inspections run immediately; state-modifying mutations (`generate_specs`, `generate_solutions`, `generate_tests`) require explicit interactive user confirmation (`[y/N]`).
- **Non-Interactive Safety:** In single-prompt mode (`--prompt "..."`), mutation operations are safely rejected with a clear explanation rather than automatically approved.
- **Repeated Tool-Call Cycles:** Supports multi-round autonomous tool calling within a single user turn, continuing until the model responds with plain text or reaches `max_tool_rounds` (default 5).
- **Infinite Loop Prevention:** `max_tool_rounds: int = 5` strictly caps consecutive function-call rounds and emits an explanatory warning if the model loops without terminating.
- **Full Gemini History Conversion:** Translates conversation history into standard Gemini `Content` objects containing text, structured `function_call` parts, and structured `function_response` parts rather than flattening into text strings.
- **Fail-Closed Malformed Call Handling:** Malformed JSON arguments, non-dict parameters, or missing function names are intercepted before execution and reported back as structured tool errors without crashing the session.
- **Provider Decoupling:** Supports `mock` (deterministic, zero cloud dependence) and `gemini` (canonical `google-genai` SDK with credentials via `GEMINI_API_KEY`).
- **System Instruction Propagation:** System instructions are passed cleanly via the canonical SDK's `types.GenerateContentConfig(system_instruction=...)` across all initial and multi-round requests.
- **API Key Protection:** API keys are never leaked in logs, `__repr__`, `__str__`, or exception traces (`***REDACTED***`).
- **Session Continuity:** Maintains multi-turn conversation context across interactions.

---

## 4. Exit Code Semantics

The CLI adheres to strict POSIX exit code conventions:
- `0`: Success (All operations or mandatory validation gates passed).
- `1`: Validation Failure, Configuration Error, or Rejected Operation.
- `2`: Command-line syntax error or invalid argument.
