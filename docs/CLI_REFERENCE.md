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
workee improve [target] [--provider ...] [--max-changes N] [--apply] [--yes] [--run-tests] [--json]
workee pr-review [path] [--base-ref REF] [--head-ref REF] [--fail-on CRITICAL|HIGH|MEDIUM|LOW] [--provider ...] [--json]
workee setup [--token TOKEN] [--backend copilot|github|gemini|openai|openrouter|ollama] [--clear]
```

- `workee scan`: Inspects a local project directory, detects languages, manifests, dependencies, entry points, Git state, and host tool versions, and runs Python AST analysis with explicit `CONFIRMED` / `INFERRED` / `UNKNOWN` boundaries.
- `workee explain`: Synthesizes an evidence-backed explanation of purpose, technologies, architecture, directory organization, dependencies, likely execution flow, testing structure, and uncertainties.
- `workee quality`: Runs report-only hygiene/unusual-file detection, Python AST + JS/TS static checks, and sandbox-verified fix diffs on a local path or `https://github.com/<owner>/<repo>` URL. Optional `--provider gemini` / `copilot` / `github` adds `INFERRED` semantic findings.
- `workee test-gen`: Generates `pytest` unit, signature-contract, and negative tests for local Python modules (preview/sandbox-only by default; `--write` writes files, `--run` executes `pytest` and reports real results).
- `workee gaps`: Runs technical gap analysis (`CONFIRMED`) and prioritized real-world feature discovery (`INFERRED`) on a local folder or GitHub URL.
- `workee audience`: Generates AI-simulated user personas (`[SIMULATED]`) to evaluate UX, workflows, and adoption barriers on a local folder or GitHub URL.
- `workee cto`: Runs the four-specialist team on a local folder or GitHub URL once, prints an executive `[CTO Brief]`, and caches project, quality, test and gap evidence for follow-up Q&A. The selected local path is the tool boundary; a remote session cannot mutate local files.
- `workee package`: Emits a complete, reproducible development task package (`instruction.md`, `task.toml`, `solution/`, `tests/`, `environment/`, `provenance.json`) from prioritized quality findings or technical gaps without modifying the target repo.
- `workee fix`: Runs a permission-gated Plan -> Diff -> Confirm -> Apply -> Verify loop on a local project, automatically rolling back edits if existing `pytest` checks fail.
- `workee team`: Orchestrates Architect, Security & Quality, Test Engineer, and Product/Gap agents and a separate CTO coordinator. JSON includes `agent_reports`, `evidence`, `cto_agent` and prioritized actions.
- `workee improve`: Read-only plan preview for the supplied project. Use `--apply` on a trusted local checkout to review and confirm exact diffs and optionally execute pytest via `--run-tests`; otherwise status is static-only, not behavior-verified. `--yes` explicitly authorizes the whole local plan for noninteractive application. GitHub URLs are never applied or executed.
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

### Agentic CTO workflow

```bash
workee cto /path/to/your/local/repo --provider mock
# At workee>:
# team audit
# plan improvements
# apply improvement <EXACT_PLAN_ID> with tests
```

The CTO may call `team_audit` for the complete specialist report and `plan_improvement` for a concrete read-only plan. With an actual configured model, it may use `stage_project_change` to propose a new file or exact snippet replacement in the selected local project. Staged changes are marked inferred; they are not written or assumed correct. The plan ID binds the exact target, original and replacement bytes. `apply_improvement` displays the complete plan for interactive approval, rejects stale files and confines edits to the selected project. Optional pytest executes real local code, so run it only for a trusted checkout. Failed tests roll back only the planned files (conflicts are surfaced); temporary clones are not an OS security sandbox.

The direct `improve` command automatically proposes only bounded deterministic Python fixes and safe missing-project scaffolds, not arbitrary unreviewed feature development. Other recommendations remain manual until a reviewed implementation is staged. `--provider mock` is deterministic/offline, not live model inference; configured Gemini, GitHub Models, OpenAI, OpenRouter and Ollama providers can supply inferred review, feature and simulated-audience reasoning. Their availability/cost depends on the user's own configuration.

### Local learned model

```bash
workee model report
workee model route "<request>" [--artifact PATH]
workee model evaluate [--artifact PATH]
workee model train --output PATH
workee cto [target] --provider workee-core
workee chat --provider workee-core
workee model neural-report
workee model neural-route "<request>" --base LOCAL_MODEL_DIRECTORY [--adapter PATH]
workee model neural-evaluate --base LOCAL_MODEL_DIRECTORY [--adapter PATH]
workee cto [target] --provider workee-neural --model LOCAL_MODEL_DIRECTORY
```

The Core classifier uses a shipped trained artifact (no new runtime dependencies). The neural route uses an optional local LoRA adapter with separately supplied pinned base weights. Neither assigns execution authority or general coding capability; the model's output is constrained to a fixed read-only role mapping, with abstention when uncertain. See [model card](model/MODEL_CARD.md).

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
