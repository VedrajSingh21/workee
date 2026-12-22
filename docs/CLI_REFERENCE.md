# Workee CLI Reference

**Document Status:** Active Source of Truth  
**Executable:** `workee` (backward-compatible aliases: `repomind`, `task-factory`)

> [!NOTE]
> All commands below are verified against `src/task_factory/cli.py`. For setup and troubleshooting, see [SUPPORT.md](../SUPPORT.md).

---

## 1. Currently Working Commands

### Local Project Scanning, Quality & Understanding (Read-Only, Offline)
```bash
workee scan [path] [--json] [--max-files N] [--max-depth N]
workee explain [path] [--json] [--max-files N] [--max-depth N]
workee quality [target] [--json] [--provider mock|gemini|github|copilot] [--run-tests] [--yes] [--output PATH]
workee test-gen [path] [--output-dir DIR] [--write] [--run] [--max-targets N] [--json]
workee gaps [target] [--provider mock|gemini|github|copilot] [--json]
workee audience [target] [--provider mock|gemini|github|copilot] [--json]
workee cto [target] [--provider mock|gemini|github|copilot] [--model MODEL]
workee package [target] [--output-dir DIR] [--finding-index N] [--provider mock|gemini|github|copilot] [--json]
workee fix [path] [--issue KEYWORD] [--yes] [--provider mock|gemini|github|copilot|openai|openrouter|ollama] [--json]
workee team [target] [--provider ...] [--run-tests] [--no-audience] [--json]
workee pr-review [path] [--base-ref REF] [--head-ref REF] [--fail-on CRITICAL|HIGH|MEDIUM|LOW] [--provider ...] [--json]
workee setup [--token TOKEN] [--backend copilot|github|gemini|openai|openrouter|ollama] [--clear]
```

- `workee scan`: Inspects a local project directory, detects languages, manifests, dependencies, entry points, Git state, and host tool versions, and runs Python AST analysis with explicit `CONFIRMED` / `INFERRED` / `UNKNOWN` boundaries.
- `workee explain`: Synthesizes an evidence-backed explanation of purpose, technologies, architecture, directory organization, dependencies, likely execution flow, testing structure, and uncertainties.
- `workee quality`: Runs report-only hygiene/unusual-file detection, Python AST + JS/TS static checks, and sandbox-verified fix diffs on a local path or `https://github.com/<owner>/<repo>` URL. Optional `--provider gemini` / `copilot` / `github` adds `INFERRED` semantic findings.
- `workee test-gen`: Generates `pytest` unit, signature-contract, and negative tests for local Python modules (preview/sandbox-only by default; `--write` writes files, `--run` executes `pytest` and reports real results).
- `workee gaps`: Runs technical gap analysis (`CONFIRMED`) and prioritized real-world feature discovery (`INFERRED`) on a local folder or GitHub URL.
- `workee audience`: Generates AI-simulated user personas (`[SIMULATED]`) to evaluate UX, workflows, and adoption barriers on a local folder or GitHub URL.
- `workee cto`: Pre-scans a local folder or GitHub URL once, prints an executive `[CTO Brief]`, and launches an interactive AI CTO session with cached project, quality, and gap context for follow-up Q&A.
- `workee package`: Emits a complete, reproducible development task package (`instruction.md`, `task.toml`, `solution/`, `tests/`, `environment/`, `provenance.json`) from prioritized quality findings or technical gaps without modifying the target repo.
- `workee fix`: Runs a permission-gated Plan -> Diff -> Confirm -> Apply -> Verify loop on a local project, automatically rolling back edits if existing `pytest` checks fail.
- `workee team`: Orchestrates Architect, Security & Quality, Test Engineer, and Product/Gap agents in parallel to produce a unified CTO action plan.
- `workee pr-review`: Audits changed files in a git diff (`--base-ref`, `--fail-on`) and emits a GitHub-ready PR review comment (paired with `.github/actions/workee-pr-review`).
- `workee setup`: Saves your AI CTO token (`copilot`, `openai`, `openrouter`, `gemini`) or local `ollama` model once to `~/.workee/credentials.json` (`--clear` removes it).

### Conversational Agent (Default Entrypoint)
Running `workee` with no arguments launches the interactive conversational terminal session (`MockProvider` offline by default; `GeminiProvider` when `--provider gemini` or `WORKEE_PROVIDER=gemini` with `GEMINI_API_KEY` set).

```bash
workee
workee chat
workee chat --provider gemini
workee agent -p "Inspect this workspace and summarize architecture risks"
```

*Important:* Non-interactive single-prompt mode (`-p`) disables interactive `[y/N]` confirmation, so state-modifying tools fail closed.

### Workspace & Knowledge Commands
```bash
workee knowledge stats
workee knowledge list
workee knowledge search "<query>"
workee knowledge inspect <key>
workee knowledge rebuild-index
workee knowledge check-stale
workee knowledge export
```

### Configuration & Help
```bash
workee --version
workee config show
workee config validate
workee help [command]
```

### Legacy Benchmark Task-Factory Commands (Click-Scoped)
These commands remain operational for the historical Harbor 0.25.x `click` benchmark pipeline:
```bash
workee intake [--repo click] [--commit <sha40>] [--workspace <dir>] [--json]
workee analyze [--repo click] [--commit <sha40>] [--json]
workee discover [--repo click] [--commit <sha40>] [--json]
workee generate-specs [--repo click] [--commit <sha40>] [--json]
workee generate-solutions [--repo click] [--commit <sha40>] [--json]
workee generate-tests [--repo click] [--commit <sha40>] [--json]
workee validate [--task <task_id>] [--enable-mutation-testing] [--enable-blind-solver] [--json]
workee certify-g4
workee tasks list
workee tasks info <task_id>
```

## 2. Legacy & Future Extensions

All nine primary developer-intelligence capabilities (`scan`, `explain`, `quality`, `test-gen`, `gaps`, `audience`, `cto`, `package`, and `chat`) are now implemented in `cli.py`.
