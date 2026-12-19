# Workee — System Architecture

**Document Status:** Active Source of Truth  
**Architecture Style:** Modular Monolithic Python CLI (evolving `src/task_factory/`)

---

## 1. Architectural Principles

1. **Modular Monolith First:** All capabilities run inside a cohesive Python CLI package without microservices, external vector databases, or multi-agent sprawl.
2. **Local-First & Extensible:** Operate directly on any local project directory without requiring an approved-repository registry. Language and framework support uses pluggable adapters.
3. **Deterministic Core + Optional AI Reasoning:** Static AST parsing, file/git inspection, tech-version detection, and test execution are deterministic and offline-capable. LLM reasoning (`GeminiProvider` or `MockProvider`) builds on top of deterministic evidence.
4. **Strict Epistemic Separation:** Verified tool outputs (`CONFIRMED`) are kept separate from AI inferences (`INFERRED`) and AI-simulated audience opinions (`SIMULATED`).
5. **Permission-Controlled Execution:** Workspace path confinement, no unrestricted shell execution, secret redaction, prompt-injection sanitization, and explicit `[y/N]` confirmation for state-modifying actions.

---

## 2. Nine Conceptual Architectural Layers

```
+-----------------------------------------------------------------------+
|  CLI & Conversational Terminal Interface (cli.py + agent/agent.py)    |
+-----------------------------------------------------------------------+
   |                    |                           |
   v                    v                           v
[Layer 4]            [Layer 9]                  [Layer 1]
AI Reasoning &       Reporting, Knowledge &     Local Project Access &
Conversational CTO   Context Management         Environment Detection
(providers, intent)  (knowledge*, retrieval)    (workspace, git, env)
   |                                                |
   +--------------------+---------------------------+
                        |
                        v
   +------------------------------------------------+
   | [Layer 2] Repository Understanding & AST Intel |
   | (analyzers/, repo_intelligence.py)             |
   +------------------------------------------------+
          |                  |                  |
          v                  v                  v
     [Layer 3]          [Layer 5]          [Layer 6]
   Deterministic      Testing &          Simulated Audience
   Code Analysis      Execution Engine   Intelligence
   (quality/smells)   (pytest, mutation) (personas, UX eval)
          |                  |                  |
          +------------------+------------------+
                             |
                             v
   +------------------------------------------------+
   | [Layer 7] Feature Discovery & Technical Gaps   |
   +------------------------------------------------+
                             |
                             v
   +------------------------------------------------+
   | [Layer 8] Development Task Generation &        |
   |           Reproducible Task Packages           |
   +------------------------------------------------+
```

### Layer Responsibilities & Codebase Mapping

1. **Local Project Access & Environment Detection**
   - *Responsibilities:* Safe local directory traversal, git metadata (`git.py`), runtime/tool/package-manager detection (Python, Node, git, test runners, etc.), and workspace path confinement (`_resolve_permitted_workspace_path`).
   - *Existing Assets:* `src/task_factory/git.py`, `src/task_factory/agent/workspace.py`, `src/task_factory/agent/actions.py`, `src/task_factory/intelligence/filesystem.py`, `src/task_factory/intelligence/tech_detector.py`.
   - *Implemented in Phase 1:* `FilesystemScanner` and `TechDetector` inspect local directories, manifests, and installed tool versions safely without hardcoded registry checks.

2. **Repository Understanding & AST Intelligence**
   - *Responsibilities:* Language-agnostic repository inventory + pluggable AST parsers extracting symbols, signatures, imports, call/dependency graphs, and module summaries.
   - *Existing Assets:* `src/task_factory/analyzers/python_ast.py`, `analyzers/models.py`, `analyzers/base.py`, `agent/repo_intelligence.py` (`RepositoryIndex`), `src/task_factory/intelligence/analyzers.py`, `src/task_factory/intelligence/scanner.py`, `src/task_factory/intelligence/explainer.py`.
   - *Implemented in Phase 1:* `ProjectScanner`, `PythonLanguageAnalyzer`, and `ProjectExplainer` provide arbitrary local Python repo scanning and explanation (`workee scan`, `workee explain`), while marking non-Python languages honestly as AST-unsupported.

3. **Deterministic Code Analysis**
   - *Responsibilities:* Complexity metrics, code smells, duplication, bare `except:`, dead code, missing docstrings/typing, and severity-ranked findings with exact file/line citations.
   - *Existing Assets:* `analyze_repository_improvements` in `agent/repo_intelligence.py`.
   - *Planned Evolution:* Expand into a dedicated `CodeQualityAnalyzer` producing structured, deterministic quality reports.

4. **AI Reasoning & Conversational CTO**
   - *Responsibilities:* Interactive REPL (`workee` / `workee chat`), architectural Q&A, prioritization, tech-stack recommendations, and tool-calling orchestration.
   - *Existing Assets:* `AgentSession` (`agent/agent.py`), `GeminiProvider` / `MockProvider` (`agent/providers.py`), `ActionRegistry` (`agent/actions.py`), `IntentAnalyzer` (`agent/intent.py`).
   - *Planned Evolution:* Refactor system prompts, `MockProvider`, and `IntentAnalyzer` around the AI CTO persona and local-repo tools while preserving strict safety/confirmation gates.

5. **Testing & Execution Engine**
   - *Responsibilities:* Discovering project test suites, generating unit/integration/edge/negative tests, running tests safely (`shell=False`, isolated temp/worktree or local venv), classifying failures, and optional diff-scoped mutation testing.
   - *Existing Assets:* `validation/taxonomy.py`, `validation/mutation.py` (`DiffScopedMutationEngine`), `solutions/patch_builder.py`, `feature_tests/`.
   - *Planned Evolution:* Unify duplicated worktree/pytest runners and support arbitrary local `pytest` projects.

6. **Simulated Audience Intelligence**
   - *Responsibilities:* Inferring product purpose and target users from repo context, generating AI user personas, evaluating UX/workflow friction and adoption barriers, and producing consolidated, clearly labeled *simulated* feedback.
   - *Existing Assets:* None (new module).
   - *Planned Evolution:* Build as a structured reasoning workflow grounded in Layer 2/3 repo evidence, with mandatory `[SIMULATED]` labeling.

7. **Feature Discovery & Technical Gap Analysis**
   - *Responsibilities:* Comparing existing implementation against intended product goals, identifying missing capabilities, architectural bottlenecks, integration gaps, and prioritizing real-world features by impact, feasibility, and complexity.
   - *Existing Assets:* `discovery/models.py` (scoring/evidence structures); existing `Click` rules remain isolated to legacy benchmark mode.
   - *Planned Evolution:* Generalize discovery and gap analysis to combine Layer 2 AST/dependency signals with Layer 4 AI CTO reasoning.

8. **Development Task Generation & Packaging**
   - *Responsibilities:* Producing complete, reproducible task packages (`instruction.md`, `solution/`, `tests/`, `environment/`, `task.toml` / metadata, acceptance criteria, source references, provenance).
   - *Existing Assets:* `specification/`, `solutions/`, `feature_tests/`, `tasks/click_*` (Harbor 0.25.x format).
   - *Planned Evolution:* Support general local-project task packages alongside existing Harbor 0.25.x benchmark compatibility.

9. **Reporting, Knowledge & Context Management**
   - *Responsibilities:* Layered knowledge persistence, secret/injection sanitization, epistemic status tracking (`CONFIRMED`, `INFERRED`, `UNKNOWN`), hybrid retrieval, and terminal/JSON/Markdown reporting.
   - *Existing Assets:* `agent/knowledge.py`, `agent/knowledge_models.py`, `agent/knowledge_packs.py`, `agent/retrieval.py`.
   - *Planned Evolution:* Update built-in `Product` and `Engineering` knowledge packs (`knowledge_packs.py`) to reflect Workee's new developer-intelligence direction.

---

## 3. Data Flow (Local Developer Workflow)

```
Developer runs `workee` (or `workee analyze` / `workee chat`) in local repo
  │
  ▼
[1] Local Project & Env Detection
    Detects git root, files, Python/Node/tool versions, test framework
  │
  ▼
[2] AST & Repo Indexing (Deterministic)
    Parses ASTs -> builds RepositoryIndex (symbols, imports, complexity)
  │
  ├──► [3] Code Quality & Gap Signals (Deterministic)
  │        Flags smells, untested modules, structural bottlenecks
  │
  └──► [4] Conversational AI CTO / Analysis Engine
           Combines [1]+[2]+[3] + KnowledgeBase + Retrieval
           │
           ├──► Explains architecture & answers CTO questions
           ├──► [6] Runs AI-Simulated Audience evaluation (labeled SIMULATED)
           ├──► [7] Recommends prioritized features & technical gaps
           └──► [5]+[8] Generates tests & reproducible task packages
                        (requires [y/N] confirmation before writing files)
```

---

## 4. Safety & Permission Model

- **Path Confinement:** All agent file inspections resolve paths against `workspace_root` / `git_root`, rejecting `..` traversal, null bytes, and symlinks escaping the project.
- **Confirmation Gate:** Any state-modifying action (`requires_confirmation=True` in `ActionRegistry`) requires interactive `[y/N]` approval; non-interactive `-p` mode fails closed (`confirm_callback=None`).
- **No Arbitrary Shell:** `ActionRegistry` exposes only registered, schema-validated tools. Subprocess calls (`git`, `pytest`) use `shell=False` and explicit timeouts.
- **Secret & Injection Hygiene:** `.env`, keys, and credentials are excluded from indexing (`is_sensitive_path`); `contains_secret` blocks secret persistence; `sanitize_untrusted_text` neutralizes prompt-injection patterns in repo files.
