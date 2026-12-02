# RepoMind Conversational Agent Architecture — Gemini Production Integration Specification (v3.0)

**Project:** RepoMind CLI  
**Document Type:** Technical Architecture Specification & Production Integration Design  
**Revision:** v3.0 (Production Architecture: Gemini Primary, GGUF Deferred)  
**Status:** REVISED ARCHITECTURAL SPECIFICATION — PENDING USER REVIEW  
**Roadmap Scope:** Post-Phase-16 Maintenance & AI Integration (Phase 16 remains the FINAL submission roadmap phase; no Phase 17 created)  
**Date:** 2026-12-01  

---

## 1. Executive Summary & Strategic Decision

Following architectural review and technical evaluation, the conversational architecture of RepoMind CLI (`repomind chat` / `repomind agent`) is established under **one unified production architecture**:

1. **Google Gemini as Primary Production AI Provider:**
   - Production conversational intelligence is powered by Google Gemini using the official `google-genai` Python SDK (`from google import genai; from google.genai import types`).
   - Default model: `gemini-2.5-flash`, configurable via `--model` or `GEMINI_MODEL`.
   - Dynamic capabilities: High-quality natural language understanding, general software engineering reasoning, multi-turn dialogue retention, and structured function calling.
2. **RepoMind-Owned Control, Safety, and Execution Layers:**
   - **Session & Memory:** Managed entirely by RepoMind (`AgentSession`), maintaining working memory (`active_repo`, `active_task`, dialogue history).
   - **Tool Registry & Execution:** Deterministic factory actions (`intake_repo`, `inspect_repo`, `discover_features`, `generate_*`, `validate_tasks`, `show_config`, `list_tasks`) executed locally in pure Python via `ActionRegistry`.
   - **Policy Enforcement & Security Gatekeeping:** RepoMind validates all tool calls, enforces argument schemas, requires interactive confirmation (`[y/N]`) for mutating actions, and fails closed in non-interactive modes.
   - **Maximum Tool-Round Limit:** Strictly caps autonomous function-calling cycles at 5 rounds per turn to prevent runaway loops.
3. **MOCK Strictly Reserved for Automated Testing:**
   - `MockProvider` is exclusively a test simulator for automated CI and regression suites.
   - Accessible only via explicit flags (`--mock-agent`, `--provider mock`, or `REPOMIND_PROVIDER=mock`).
   - **Zero Silent Fallback:** Missing API keys, network outages, or API errors immediately surface structured, actionable troubleshooting guidance and terminate with exit code 1. RepoMind **never silently falls back to MOCK**.
4. **Local GGUF Offline Engine Formally Deferred:**
   - Local GGUF/SLM offline execution is **not implemented** in the current production release.
   - Prior feasibility research on GGUF models, RAM accounting, and CPU latency is preserved in **Appendix A** as an architectural reference, but is decoupled from production paths.
5. **Deterministic Factory Core Invariant:**
   - All standard CLI commands (`intake`, `analyze`, `discover`, `generate-specs`, `generate-solutions`, `generate-tests`, `validate`, `tasks`, `config`) operate 100% locally and offline without requiring API keys or network access.

---

## 2. Production System Architecture

The RepoMind conversational system enforces strict boundaries between cognitive reasoning (delegated to Gemini) and deterministic control/execution (owned by RepoMind):

```mermaid
flowchart TD
    subgraph Client [User Interface & CLI Entry Points]
        CLI[repomind chat / agent / main]
    end

    subgraph RepoMindCore [RepoMind Deterministic Controller]
        SM[Session & Dialogue Manager\n(AgentSession)]
        WM[Working Memory & Entity Tracker\n(active_repo, active_task)]
        PE[Policy Enforcer & Security Gatekeeper\n(Schema Validation & Confirmation Gate)]
        AR[Action Registry & Tool Executor\n(Deterministic Python Factory Tools)]
    end

    subgraph ProviderLayer [Cognitive Inference Layer]
        GP[GeminiProvider\n(google-genai SDK)]
        MP[MockProvider\n(Explicit Testing Simulator Only)]
    end

    subgraph ExternalCloud [Google Cloud]
        API[(Google Gemini API\ngemini-2.5-flash)]
    end

    CLI -->|User Input| SM
    SM <-->|Entity & History Context| WM
    SM -->|Prompt + Tool Declarations| GP
    GP <-->|HTTPS API Calls| API
    GP -->|Function Call Proposal| PE
    PE -->|Interactive [y/N] Check| CLI
    PE -->|Authorized Tool Call| AR
    AR -->|Structured ActionResult| SM
    SM -->|Tool Response (role=tool)| GP
    GP -->|Synthesized Response| SM
    SM -->|Rendered Markdown| CLI

    CLI -.->|Explicit --mock-agent Flag Only| MP
```

### Component Responsibilities & Boundaries:

| Component | Owner | Responsibilities & Invariants |
| :--- | :--- | :--- |
| **`GeminiProvider`** | RepoMind / `google-genai` | Formats conversation history into Gemini `Content` objects; converts `ToolDefinition` schemas into Gemini `FunctionDeclaration`; executes API calls; traps and classifies API errors (429, 401/403, network, timeouts); masks credentials. |
| **`AgentSession`** | RepoMind | Maintains conversation messages; tracks active entities (`active_repo`, `active_task`); manages interactive confirmation callbacks; enforces 5-round cycle breaker; coordinates the REPL loop. |
| **`PolicyEnforcer`** | RepoMind | Validates that proposed tool names exist in the registry; validates arguments against JSON schemas; intercepts state-mutating actions (`intake_repo`, `generate_*`) to require explicit user confirmation; fails closed in headless/single-prompt mode. |
| **`ActionRegistry`** | RepoMind | Implements deterministic factory operations (`intake`, `analyze`, `discover`, `generate-specs`, `generate-solutions`, `generate-tests`, `validate`, `tasks`, `config`); executes tools in local Python processes; captures outputs into structured `ActionResult`. |
| **`MockProvider`** | RepoMind (Test Simulator) | Deterministic regex-based mock provider for headless CI and offline regression testing. **Never engaged automatically.** |

---

## 3. End-to-End Gemini Tool Calling Orchestration

The interaction between the user, RepoMind, and Gemini follows a strict 8-step lifecycle:

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant CLI as RepoMind CLI (REPL)
    participant Session as AgentSession
    participant Gemini as GeminiProvider (google-genai)
    participant Policy as Policy Enforcer
    participant Action as ActionRegistry

    User->>CLI: Submits natural language request
    CLI->>Session: send_user_message(prompt)
    Session->>Gemini: generate_chat_response(messages, tools)
    Gemini->>Gemini: Process conversation & select tool or direct reply
    
    alt Direct Conversational Response
        Gemini-->>Session: Returns text reply
        Session-->>CLI: Display reply
        CLI-->>User: Output markdown text
    else Structured Function Call Proposal
        Gemini-->>Session: Returns ToolCall(name, arguments, call_id)
        Session->>Policy: Validate tool name & argument schema
        alt Schema / Validation Error
            Policy-->>Session: Reject invalid call
            Session->>Gemini: Return error observation (role=tool)
        else Valid Tool Call
            alt State-Mutating Action (intake, generate_*)
                Policy->>User: Prompt confirmation: "Execute <action>? [y/N]"
                User-->>Policy: User response (y/n)
            end
            alt Confirmation Denied or Non-Interactive
                Policy-->>Session: Action cancelled by user
                Session->>Gemini: Return cancellation observation (role=tool)
            else Action Authorized
                Policy->>Action: Execute deterministic tool handler
                Action-->>Session: Return ActionResult (status, data, error)
                Session->>Gemini: Send tool result (role=tool, function_response)
                Gemini->>Gemini: Synthesize final answer from tool data
                Gemini-->>Session: Final natural language response
                Session-->>CLI: Display response
                CLI-->>User: Output synthesized answer
            end
        end
    end
```

### The 8-Step Lifecycle Invariants:
1. **Step 1 (User Input):** User submits a natural language message via interactive REPL or single-turn `--prompt`.
2. **Step 2 (Prompt & Tool Compilation):** `AgentSession` compiles conversation history and translates registered `ToolDefinition` objects into Gemini function declarations (`google.genai.types.FunctionDeclaration`).
3. **Step 3 (Gemini Inference):** Gemini evaluates the request. It returns either a direct text response or one or more structured `FunctionCall` objects with typed arguments.
4. **Step 4 (Deterministic Schema Validation):** RepoMind verifies that the tool exists in `ActionRegistry` and validates the arguments against the tool's JSON schema. Unknown arguments or malformed types are rejected.
5. **Step 5 (Authorization & Confirmation):**
   - Read-only actions (`inspect_repo`, `discover_features`, `validate_tasks`, `get_progress`, `explain_failure`, `list_tasks`, `show_config`) execute immediately.
   - Mutating actions (`intake_repo`, `generate_specs`, `generate_solutions`, `generate_tests`) require explicit user confirmation (`[y/N]`) in interactive mode.
   - In non-interactive mode (e.g. `--prompt`), mutating actions automatically fail closed without modifying disk.
6. **Step 6 (Deterministic Execution):** The approved tool is executed by `ActionRegistry` in pure Python. Gemini **never directly executes shell commands, spawns processes, or writes files**.
7. **Step 7 (Tool Result Feedback):** The tool's structured output is added to session history as a `function_response` (`role="tool"`).
8. **Step 8 (Final Synthesis):** Gemini receives the tool response and synthesizes a human-readable explanation of the results.
- **Circuit Breaker:** The loop is bounded by `max_tool_rounds = 5`. If Gemini triggers consecutive tool calls exceeding 5 rounds in a single user turn, execution halts with a protective limit error.

---

## 4. Security, Credentials & Operational Configuration

### 4.1 Configuration Precedence
RepoMind supports flexible configuration with strict precedence rules:

| Configuration Item | Precedence Hierarchy (Highest to Lowest) | Default Value |
| :--- | :--- | :--- |
| **API Key** | 1. CLI flag `--api-key <key>`<br>2. Environment variable `GEMINI_API_KEY` | None (Raises `ProviderError` if missing) |
| **Model Selection** | 1. CLI flag `--model <model>`<br>2. Environment variable `GEMINI_MODEL`<br>3. Hardcoded baseline default | `gemini-2.5-flash` |
| **Provider Selection** | 1. CLI flag `--mock-agent` (forces mock)<br>2. CLI flag `--provider <name>`<br>3. Environment variable `REPOMIND_PROVIDER`<br>4. Production default | `gemini` |

### 4.2 Credential Protection & Redaction
- **No Hardcoded Keys:** Source code, configuration files, reports, and tests contain zero hardcoded credentials.
- **Masking in Objects:** `GeminiProvider.__repr__` masks keys (e.g. `AIzaSy...ABCD`).
- **Exception Sanitization:** All caught exceptions and logging statements strip raw API keys before outputting to stderr or log files.
- **Zero Exposure in Git:** Git tracking strictly excludes `.env` and credential files via `.gitignore`.

### 4.3 Error Classification & Handling
When interacting with the Gemini API, RepoMind maps errors into structured, user-friendly messages:

| Error Category | HTTP / API Status | RepoMind Behavior & Output | Exit Code |
| :--- | :--- | :--- | :---: |
| **Missing API Key** | Missing environment/flag | Clear message instructing how to set `$env:GEMINI_API_KEY` or pass `--api-key`. Mentions `--mock-agent` for testing. | `1` |
| **Authentication Failure** | `401 UNAUTHENTICATED`, `403 PERMISSION_DENIED` | Reports invalid API key or permission failure. Advises verifying key at Google AI Studio. | `1` |
| **Rate Limit / Quota** | `429 RESOURCE_EXHAUSTED` | Reports API quota exhaustion or rate limiting. Suggests waiting or switching models. | `1` |
| **Network / Connection** | DNS resolution failure, socket error | Reports network connection error and verifies internet connectivity. | `1` |
| **Inference Timeout** | Connection / Read timeout | Reports request timeout without hanging the terminal process. | `1` |
| **Safety Block** | `FINISH_REASON_SAFETY` | Gracefully reports content flagged by Gemini safety filters without crashing. | `0` (Handled in turn) |

### 4.4 Connectivity Reality
- **Online Requirement for AI:** Gemini conversational inference **requires an active internet connection** to communicate with Google's API endpoints. It is not an offline engine.
- **Offline Guarantee for Factory Tools:** All core factory commands (`repomind intake`, `analyze`, `discover`, `validate`, `tasks`, `config`) remain 100% offline and functional without internet access or API credentials.

---

## 5. MOCK Provider Rules & Invariants

To eliminate ambiguity between test simulation and production AI:

1. **Never Automatically Selected:** Under no circumstances will RepoMind automatically select `MockProvider` when Gemini credentials are missing or when an API call fails.
2. **Actionable Termination:** When credentials are absent or invalid, RepoMind outputs an actionable remediation error and exits with code 1.
3. **Explicit Testing Mode:** `MockProvider` is only engaged when the user or test runner explicitly specifies:
   - CLI flag: `repomind chat --mock-agent`
   - CLI flag: `repomind chat --provider mock`
   - Environment variable: `REPOMIND_PROVIDER=mock`
4. **Scope of Mock:** Provides deterministic responses for automated test suites (`tests/unit/test_agent.py`, `tests/unit/test_agent_scenarios.py`) so CI runs reliably in air-gapped environments.

---

## 6. Implementation Evidence & Test Audit

This section presents the actual, verified state of implementation and test execution across the codebase:

### 6.1 Implemented & Modified Code Files
- `src/task_factory/agent/providers.py`: Implemented `GeminiProvider` using official `google-genai` SDK; added configurable model (`gemini-2.5-flash`); added comprehensive error classification (429, 401/403, timeout, network); implemented credential masking; updated `get_provider()` to default to `"gemini"`.
- `src/task_factory/agent/agent.py`: Expanded system prompt to instruct Gemini on factory tools and general conversation; updated `run_agent_repl` to default to Gemini and display active model in REPL banner; enforced 5-round circuit breaker; preserved confirmation gates.
- `src/task_factory/cli.py`: Updated `chat` and `agent` CLI parsers with `--provider` (defaults to `gemini`), `--model`, `--mock-agent`, and `--api-key`; updated root invocation dispatch.
- `src/task_factory/agent/actions.py`: Preserved structured task manifest lookups and deterministic tool execution.

### 6.2 Test Execution Results

| Test Suite | Purpose | Execution Evidence | Result |
| :--- | :--- | :--- | :---: |
| `tests/unit/test_gemini_provider_integration.py` | Unit tests for `GeminiProvider` using mocked `google-genai` SDK objects | 14 test cases covering missing key, masking, configurable model, default provider, mocked general conversation, dynamic tool calling, multi-turn follow-ups, confirmation checks, fail-closed behavior, 429 quota, 401 auth, timeouts, network errors, safety blocks. | **14 PASSED** |
| `tests/unit/test_gemini_provider_integration.py` (Live) | Live network API call against Google Gemini | `test_gemini_live_api_if_configured` automatically skips if `GEMINI_API_KEY` is not set in test environment. | **1 SKIPPED** (No live key in test runner) |
| `tests/unit/test_agent.py` | Core agent session and tool conversion tests | 30 unit tests covering session lifecycle, schema conversion, tool execution, REPL flags. | **30 PASSED** |
| `tests/unit/test_agent_provider_error.py` | Error classification and REPL builtin tests | 7 unit tests covering clean missing-key errors, REPL builtins, help dispatch. | **7 PASSED** |
| `tests/unit/test_agent_scenarios.py` | Multi-turn conversational flow tests | 7 scenario tests covering multi-turn context, entity tracking, invalid input. | **7 PASSED** |
| **Total Agent Suite** | `tests/unit/test_agent*.py` + `test_gemini_provider_integration.py` | Complete agent test coverage. | **58 PASSED, 1 SKIPPED** |
| **Total Unit Test Suite** | `pytest tests/unit` | Full project regression across analyzers, discovery, specs, solutions, feature tests, validation, agent. | **354 PASSED, 1 SKIPPED** |
| **CI Workflow Verifier** | `python tests/ci/test_workflow_verifier.py` | 31 verifier test cases across all 6 structural invariants. | **31/31 PASSED** |
| **Harbor Lint** | `harbor lint tasks/*` | Validation of all 6 task package configurations. | **6/6 PASSED** |
| **Quality Gates** | `repomind validate --task click_option_dependent` | End-to-end execution of G0, G1, G2, G5, G6. | **ALL PASSED** |

### 6.3 Tests Not Run / Pending
- **Live Automated Multi-Turn API Benchmark:** Comprehensive multi-turn conversation suite executed against live Gemini API endpoints with automated rubric scoring (pending provisioning of continuous live API evaluation key in CI).

### 6.4 Current Git Working-Tree Status
All changes remain unstaged in the local working directory. No commits, tags, pushes, or releases have been executed.

---

## 7. Compliance with Scope Restrictions

- **No Phase 17:** Phase 16 remains the final submission roadmap phase. This work constitutes post-Phase-16 maintenance and primary AI provider integration.
- **No Local GGUF Implementation:** Local GGUF model loading, GBNF grammars, and `llama-cpp-python` are not implemented.
- **No Unsanctioned Git Actions:** Zero commits, zero pushes, zero tags, zero releases.
- **Zero Credential Exposure:** No API keys are present in source files, logs, reports, or test fixtures.

---

## Appendix A: Deferred Local GGUF Engine Feasibility Study (Reference Only)

*This appendix preserves the technical feasibility analysis and resource modeling for local GGUF/SLM offline execution as a deferred architectural reference for future exploration.*

### A.1 Why Local GGUF Was Deferred
1. **Memory Overhead:** A 3B parameter model in 4-bit quantization (Q4_K_M) requires ~2.15 GB for weights, ~256 MB for KV cache, and ~350 MB for test execution subprocesses. On a modern desktop operating system (Windows 11 / macOS), this requires a minimum of **8 GB to 10 GB of total physical system RAM** to prevent memory swapping and severe latency spikes.
2. **C-Extension Portability Friction:** Distributing `llama-cpp-python` requires pre-compiled wheels for specific Python versions and OS architectures (AVX2, Metal, ARM64). Environments lacking Visual C++ build tools or running non-standard runtimes experience compilation failures.
3. **Small Model Tool Degradation:** Models $\le$ 3B parameters exhibit schema degradation when presented with more than 5–8 complex tools simultaneously, frequently hallucinating parameters not defined in the schema.
4. **Package Weight:** Distributing model weights requires users to download 1.1 GB to 2.0 GB of GGUF files, adding significant setup friction compared to a lightweight API client.

### A.2 Realistic Resource Accounting (For Reference)

$$\text{Total System RAM} = \text{OS Overhead} + \text{Python Runtime} + \text{Model Weights} + \text{KV Cache} + \text{Subprocess Buffer}$$

| Component | 1.5B Model (Q4_K_M) | 3B Model (Q4_K_M) | 7B Model (Q4_K_M) | Technical Note |
| :--- | :---: | :---: | :---: | :--- |
| **Host OS Baseline** | 2.0 – 3.5 GB | 2.0 – 3.5 GB | 2.0 – 3.5 GB | Windows 11 / macOS desktop baseline overhead |
| **Python Runtime** | 120 – 180 MB | 120 – 180 MB | 120 – 180 MB | CPython runtime + AST parser heap |
| **Model Weights (mmap)** | ~1.15 GB | ~2.15 GB | ~4.40 GB | 4-bit quantized weights mapped in RAM |
| **KV Cache (2,048 tokens)** | ~128 MB | ~256 MB | ~512 MB | Key-value attention cache (fp16/q8) |
| **Subprocess Spike** | ~350 MB | ~350 MB | ~350 MB | Headroom for pytest subprocess execution |
| **Minimum System RAM** | **6.0 – 8.0 GB** | **8.0 – 10.0 GB** | **12.0 – 16.0 GB** | **Total physical RAM needed to avoid paging** |

### A.3 CPU Latency Expectations (AVX2 8-core CPU)
- **Time-to-First-Token (TTFT):** 1.5 to 3.0 seconds for 1,000 prompt tokens.
- **Generation Speed:** 1.5B (~25–35 t/s); 3B (~12–20 t/s); 7B (~5–10 t/s).
