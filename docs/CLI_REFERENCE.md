# Workee CLI Reference

**Document Status:** Active Source of Truth  
**Executable:** `workee` (backward-compatible aliases: `repomind`, `task-factory`)

> [!NOTE]
> This reference clearly separates **Currently Working Commands** (verified in `src/task_factory/cli.py`) from **Planned Local-First Commands** on the [ROADMAP.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/ROADMAP.md).

---

## 1. Currently Working Commands

### Local Project Scanning & Understanding (Read-Only, Offline)
```bash
workee scan [path] [--json] [--max-files N] [--max-depth N]
workee explain [path] [--json] [--max-files N] [--max-depth N]
```

- `workee scan`: Inspects a local project directory, detects languages, manifests, dependencies, entry points, Git state, and host tool versions, and runs Python AST analysis with explicit `CONFIRMED` / `INFERRED` / `UNKNOWN` boundaries.
- `workee explain`: Synthesizes an evidence-backed explanation of purpose, technologies, architecture, directory organization, dependencies, likely execution flow, testing structure, and uncertainties.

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

---

## 2. Planned Local-First Developer Intelligence Commands (Roadmap)

The following commands are **not yet implemented** in `cli.py` and represent the target developer experience across Phases 1–5 of [ROADMAP.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/ROADMAP.md):

| Planned Command | Phase | Purpose |
|---|---|---|
| `workee quality [path]` | Phase 2 | Run deterministic code-quality & technical-gap analysis with severity and line citations |
| `workee test-gen [path]` | Phase 2 | Generate unit/integration/edge/negative tests and execute them locally |
| `workee discover [path]` | Phase 2 | Generalized feature discovery & real-world recommendations for any local project |
| `workee cto [path]` | Phase 3 | Launch conversational AI CTO pre-loaded with local repo + quality + gap context |
| `workee audience [path]` | Phase 4 | Run AI-simulated user-persona evaluation (labeled `[SIMULATED]`) |
| `workee package [target]` | Phase 5 | Emit a complete, reproducible task package (`instruction.md`, `solution/`, `tests/`, `environment/`, `task.toml`) |
