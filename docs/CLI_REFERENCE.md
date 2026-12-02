# RepoMind CLI Reference Guide

**RepoMind** (`repomind`) is a unified repository intelligence, feature discovery, task engineering, and benchmark validation developer tool.

Primary Command: `repomind`<br>
Backward-Compatible Alias: `task-factory`

---

## 1. Product Modes

RepoMind provides two unified interaction modes using the exact same factory engine, configuration, and action registry:

1. **Interactive Conversational Mode:** Launch by typing `repomind` or `repomind chat` to start the interactive AI terminal agent.
2. **Direct Command Mode:** Execute explicit deterministic subcommands such as `repomind analyze`, `repomind discover`, `repomind validate`.

> **Zero Cloud / LLM Independence for Deterministic Workflows:**
> All deterministic commands (`intake`, `analyze`, `discover`, `generate-specs`, `generate-solutions`, `generate-tests`, `validate`, `tasks`, `config`) operate 100% locally without requiring any cloud account, LLM API key, or internet connection.
> The conversational AI agent operates fully offline using the built-in deterministic `mock` provider, with optional Google Gemini integration (`--provider gemini`).

---

## 2. Global Options & Help System

RepoMind features a complete, self-documenting help system accessible without an API key or internet access:

```bash
# Main help (lists all commands, options, and practical examples)
repomind --help
repomind -h
repomind help

# Command-specific detailed help
repomind help intake
repomind help analyze
repomind help discover
repomind help validate
repomind help tasks
repomind help config
repomind help chat

# Standard flag-based help also fully supported
repomind validate --help
repomind chat --help

# Version output
repomind --version
task-factory --version
```

### Global Options:
- `-h, --help`: Show help text and exit.
- `-v, --version`: Show program version and exit (`repomind 0.1.0`).
- `--config-path <path>`: Custom configuration TOML file path (optional; defaults to `config/task_factory.toml` or `.taskfactory.toml`).

---

## 3. Conversational Mode (`repomind` / `repomind chat`)

Running `repomind` without arguments, or `repomind chat`, launches the interactive terminal agent session:

```bash
# Interactive session (offline mock provider)
repomind

# Interactive session with Gemini
repomind chat --provider gemini

# Non-interactive single prompt execution
repomind chat --prompt "inspect repository click"
```

### Interactive REPL Welcome Interface:
```text
╭──────────────────────────────────────────────╮
│                  RepoMind                    │
│       Repository Intelligence & Task Factory │
╰──────────────────────────────────────────────╯

Welcome to RepoMind!

I can help you inspect repositories, analyze code,
discover opportunities, generate benchmark tasks,
and validate results.

Type 'help' for commands or 'exit' to close.

repomind>
```

### Built-in REPL Commands:
- `help`: Display conversational guidance and session options.
- `commands`: List all available factory actions and operations.
- `status`: Display active session state, loaded configuration, and message count.
- `clear`: Clear the console screen.
- `exit` or `quit`: Terminate the conversational session.

### Safety & Confirmation Controls:
- **Confirmation Invariant:** Any state-modifying action (e.g. `generate_specs`, `generate_solutions`, `generate_tests`) requires explicit user confirmation `[y/N]` before execution.
- **Non-Interactive Protection:** When running single-prompt mode (`--prompt "..."`), actions requiring confirmation fail closed and safely reject execution rather than bypassing approval.
- **Shell Sandbox:** Arbitrary shell execution through the model is strictly disallowed; the agent only executes tools mapped to registered factory services.

---

## 4. Configuration & Precedence

RepoMind evaluates configuration settings with strict, predictable precedence:
$$\text{Explicit CLI Arguments} > \text{Project Configuration TOML} > \text{Documented Defaults}$$

### Configuration Search Order:
1. `--config-path <path>` (explicit CLI flag; accepted globally)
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

### Inspecting & Validating Configuration:
```bash
# Display resolved active configuration
repomind config show

# Display configuration as structured JSON
repomind config show --json

# Validate configuration paths and integrity
repomind config validate
```

---

## 5. Direct Command Reference

### `repomind intake`
Fetches and clones an approved repository at an immutable Git commit SHA.
```bash
repomind intake --repo click --commit 934813e4d421071a1b3db3973c02fe2721359a6e
```
- **Options:** `--repo <id>`, `--commit <sha40>`, `--workspace <dir>`, `--json`.

---

### `repomind analyze`
Statically inspects repository AST, modules, classes, functions, and extracts public API inventory and extension points.
```bash
repomind analyze --repo click --workspace workspace/intake
```
- **Options:** `--repo <id>`, `--commit <sha40>`, `--workspace <dir>`, `--output <path>`, `--json`.
- **Note:** Supports both relative and absolute workspace paths (DEF-01 fix).

---

### `repomind discover`
Executes heuristic hypothesis testing against repository AST to identify substantive capability gaps and novel feature opportunities.
```bash
repomind discover --repo click --workspace workspace/intake --overwrite
```
- **Options:** `--repo <id>`, `--commit <sha40>`, `--workspace <dir>`, `--output <path>`, `--overwrite`, `--json`.

---

### `repomind generate-specs`
Synthesizes structured, evidence-backed task specifications from accepted discovery opportunities.
```bash
repomind generate-specs --repo click --workspace workspace/intake --overwrite
```
- **Options:** `--repo <id>`, `--commit <sha40>`, `--discovery <path>`, `--workspace <dir>`, `--output <path>`, `--overwrite`, `--json`.

---

### `repomind generate-solutions`
Synthesizes minimal unified patch reference solutions for validated task specifications.
```bash
repomind generate-solutions --repo click --workspace workspace/intake --overwrite
```
- **Options:** `--repo <id>`, `--commit <sha40>`, `--spec-path <path>`, `--workspace <dir>`, `--output-dir <path>`, `--overwrite`, `--json`.

---

### `repomind generate-tests`
Synthesizes independent behavioral test suites and executes NOP (negative baseline) and Oracle (positive patch) empirical verification.
```bash
repomind generate-tests --repo click --workspace workspace/intake --overwrite
```
- **Options:** `--repo <id>`, `--commit <sha40>`, `--spec-path <path>`, `--solutions-dir <dir>`, `--workspace <dir>`, `--output-dir <path>`, `--overwrite`, `--skip-validation`, `--json`.

---

### `repomind validate`
Orchestrates multi-gate empirical quality validation across benchmark tasks.
```bash
# Validate all benchmark tasks
repomind validate

# Validate specific task
repomind validate --task click_option_dependent

# Fast baseline diagnostic mode (DIAGNOSTIC ONLY; never passes G0)
repomind validate --task click_option_dependent --fast-baseline
```
- **Options:** `--task <id>`, `--tasks-dir <dir>`, `--workspace <dir>`, `--output <path>`, `--fast-baseline`, `--skip-baseline-regression`, `--enable-mutation-testing`, `--enable-blind-solver`, `--g4-private-dir <dir>`, `--g4-image-digest <sha256:...>`, `--overwrite`, `--json`.

> **G4 Blind Solver Isolation Policy:** Enabling `--enable-blind-solver` executes G4 in single-attempt `Pass@1` (`temperature=0.0`) mode requiring a verified digest-pinned Linux Docker image (`scripts/build_g4_image.py`, zero `.git`, `/verifier_tests:ro` separate from baseline Phase 2B). If Linux Docker isolation or credentials are unavailable, G4 fails closed (`BLOCKED`) and prevents an overall `PASS`. Raw patches, transcripts, and feature failure logs are written exclusively to `--g4-private-dir` (defaulting to `<workspace_root>/validation/private/g4/`).
>
> **Linux Docker Certification:** See [G4_LINUX_DOCKER_CERTIFICATION.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Innodata%20hackthon/docs/G4_LINUX_DOCKER_CERTIFICATION.md) or run `repomind certify-g4` / `python scripts/certify_g4_docker.py` on a Linux Docker host before claiming live container certification.

---

### `repomind tasks`
List and inspect packaged benchmark tasks.
```bash
# List all packaged benchmark tasks
repomind tasks list

# Inspect detailed metadata and test breakdown for a task
repomind tasks info click_option_dependent
```
- **Options:** `--tasks-dir <dir>`, `--json`.

---

## 6. Backward-Compatibility (`task-factory`)

All commands, subcommands, and flags function identically when invoked via the legacy alias:
```bash
task-factory --version
task-factory intake
task-factory analyze
task-factory discover
task-factory validate
task-factory tasks list
task-factory config show
task-factory agent
```
