"""
Modular Knowledge Packs for RepoMind's Layered Knowledge Architecture:
- Layer A: Product Knowledge (RepoMind Identity, Internals, Workflows, Boundaries)
- Layer B: Engineering Knowledge (Languages, Software Engineering, Dev Infrastructure)
- Layer E: Domain Expansion Packs (AI/ML, LLM Apps, Agentic Systems, Benchmark Engineering)
"""

from __future__ import annotations

from typing import List, Tuple

from .knowledge_models import KnowledgeLayer, KnowledgePack, KnowledgeRecord


def _rec(
    key: str,
    layer: KnowledgeLayer,
    category: str,
    domain: str,
    title: str,
    summary: str,
    details: str,
    keywords: List[str],
    source: str,
    pack_id: str,
) -> KnowledgeRecord:
    return KnowledgeRecord(
        key=key,
        layer=layer,
        category=category,
        domain=domain,
        title=title,
        summary=summary,
        details=details,
        keywords=keywords,
        source=source,
        version="2.0.0",
        confidence=1.0,
        is_verified=True,
        provenance="builtin_pack",
        pack_id=pack_id,
    )


def build_product_knowledge_pack() -> KnowledgePack:
    """Layer A: Authoritative, verified knowledge about RepoMind itself."""
    pack_id = "repomind_product_v2"
    L = KnowledgeLayer.PRODUCT
    entries: List[KnowledgeRecord] = [
        _rec(
            "repomind_identity", L, "identity", "repomind",
            "RepoMind Identity and Mission",
            "RepoMind (coding-task-factory) is a local-first repository intelligence and benchmark task factory.",
            (
                "Workee (RepoMind; package 'coding-task-factory', CLI 'workee' / aliases 'repomind', 'task-factory') is a local-first "
                "software engineering intelligence tool and autonomous coding benchmark factory. It combines conversational "
                "assistance (built-in offline 'mock' provider by default, with optional 'gemini' provider) with deterministic static AST analysis, capability gap discovery, "
                "benchmark specification synthesis, minimal reference patch generation, behavioral test authoring, and "
                "G0–G6 quality validation gates packaged under Harbor format."
            ),
            ["workee", "what is workee", "repomind", "what is repomind", "identity", "mission", "purpose", "coding-task-factory", "overview"],
            "pyproject.toml", pack_id,
        ),
        _rec(
            "repomind_capabilities", L, "identity", "repomind",
            "RepoMind Core Capabilities",
            "Workspace inspection, AST analysis, opportunity discovery, task specs, reference patches, tests, and G0–G6 validation.",
            (
                "Verified implemented capabilities:\n"
                "1. Workspace & Git Intelligence: Detects active repository root, remote, branch, HEAD, clean/dirty status, "
                "module AST structure, dependencies, tests, CI workflows, and read-only improvement findings.\n"
                "2. Repository Intake: Clones/fetches approved repositories ('click', 'zod', 'jsoncpp') at pinned 40-char SHAs "
                "in detached HEAD mode with provenance.json tracking.\n"
                "3. Static AST Analysis & Discovery (Python/Click): ClickAnalyzer inspects public API symbols/extension points; "
                "DiscoveryEngine identifies and scores non-overlapping feature opportunities.\n"
                "4. Task Specs, Solutions & Behavioral Tests (Python/Click): Deterministic task specification, unified patch diff "
                "synthesis, and fail-to-pass pytest generation.\n"
                "5. Multi-Gate Quality Validation (G0–G6): Baseline Integrity (G0), NOP / No-Solution Validation (G1), "
                "Oracle Validation (G2), optional Mutation Testing (G3) & Blind Solver Validation (G4), Feature Novelty (G5), "
                "and Task Distinctness (G6); plus Harbor lint packaging and provenance checks.\n"
                "6. Persistent Knowledge Base & Hybrid Retrieval: Local layered KB, intent analyzer, and 'workee knowledge' / 'repomind knowledge' CLI."
            ),
            ["capabilities", "features", "what can workee do", "what does workee do", "what can repomind do", "what does repomind do", "tools", "functions"],
            "src/task_factory", pack_id,
        ),
        _rec(
            "repomind_limitations", L, "identity", "repomind",
            "RepoMind Operational Limitations & Safety Boundaries",
            "No arbitrary shell execution, Python/Click-only automated task synthesis, explicit mutation confirmation, no silent mock fallback.",
            (
                "Verified operational boundaries and limitations:\n"
                "- Automated task generation backend (AST analysis, discovery, specification, solution synthesis) is implemented "
                "for Python ('click') only; 'zod' (TypeScript) and 'jsoncpp' (C++) are intake-approved registry targets only.\n"
                "- Arbitrary shell/bash command execution is strictly prohibited.\n"
                "- Mutating actions (intake_repo, generate_specs, generate_solutions, generate_tests) require explicit "
                "interactive [y/N] confirmation and fail closed in non-interactive mode.\n"
                "- When 'gemini' provider is selected, missing GEMINI_API_KEY fails closed and never falls back silently to MockProvider.\n"
                "- Read-only inspections never modify repository files, branches, or Git history."
            ),
            ["limitations", "safety", "boundaries", "restrictions", "unsupported", "confirmation", "shell", "scope"],
            "src/task_factory/agent/actions.py", pack_id,
        ),
        _rec(
            "architecture_packages", L, "architecture", "repomind",
            "RepoMind Package Architecture & Module Responsibilities",
            "Decoupled modules under src/task_factory/: cli, config, git, registry, intake, analyzers, discovery, specification, solutions, feature_tests, validation, agent.",
            (
                "Package decomposition under 'src/task_factory/':\n"
                "- cli.py: Argparse CLI ('workee', 'repomind', 'task-factory') for chat, pipeline stages, tasks, config, and knowledge.\n"
                "- config.py: Hierarchical config loader (CLI > .taskfactory.toml/config/task_factory.toml > defaults).\n"
                "- git.py: Safe Git subprocess runner (shell=False, credential redaction, detached HEAD checks).\n"
                "- registry.py: Approved immutable target repository registry (click, zod, jsoncpp).\n"
                "- intake.py: RepositoryIntakeService with atomic provenance emission.\n"
                "- analyzers/: Static Python AST analyzer (ClickAnalyzer) & symbol inventory.\n"
                "- discovery/: DiscoveryEngine ranking non-overlapping feature opportunities.\n"
                "- specification/: TaskSpecificationEngine generating fingerprint-stable specs.\n"
                "- solutions/: ReferenceSolutionEngine building surgical unified patches in isolated worktrees.\n"
                "- feature_tests/: Behavioral test suite generator and validator.\n"
                "- validation/: QualityValidationEngine running G0–G6 gates.\n"
                "- agent/: AgentSession, GeminiProvider, MockProvider, ActionRegistry, layered KnowledgeBase, "
                "IntentAnalyzer, ContextRetriever, and RepositoryIndex."
            ),
            ["architecture", "packages", "modules", "responsibilities", "structure", "components", "internal"],
            "src/task_factory", pack_id,
        ),
        _rec(
            "agent_session", L, "architecture", "repomind",
            "AgentSession & Bounded Conversation Memory",
            "Orchestrates multi-round tool calls, bounded memory, workspace awareness, and confirmation gates.",
            (
                "AgentSession (src/task_factory/agent/agent.py) manages:\n"
                "- Bounded session memory (recent messages, active repo/branch/commit/module/task, user constraints, tool summaries).\n"
                "- Multi-round tool loops (max_tool_rounds=5, MAX_TOOL_CALLS_PER_TURN=8, MAX_TOOL_RESPONSE_BYTES=32KB).\n"
                "- Dynamic per-turn IntentAnalysis and ContextRetriever injection grounded in actual workspace files.\n"
                "- Mandatory interactive confirmation enforcement for mutating actions and clean shutdown via close()."
            ),
            ["agentsession", "session", "memory", "orchestration", "multi-turn", "context", "confirmation"],
            "src/task_factory/agent/agent.py", pack_id,
        ),
        _rec(
            "gemini_provider", L, "architecture", "repomind",
            "GeminiProvider & Official Google GenAI SDK Integration",
            "Primary production LLM provider using google-genai SDK, v1beta endpoint, client reuse, and bounded transport retry.",
            (
                "GeminiProvider (src/task_factory/agent/providers.py) integrates the canonical 'google-genai' SDK:\n"
                "- Uses http_options=types.HttpOptions(api_version='v1beta') and model 'gemini-2.5-flash' by default.\n"
                "- Disables automatic_function_calling so RepoMind deterministically validates and executes all actions.\n"
                "- Reuses a single genai.Client per provider session and closes it on shutdown.\n"
                "- Applies max 2 bounded retries ONLY for transient transport errors (RemoteProtocolError, ConnectError, TimeoutException, 503/504).\n"
                "- Extracts text directly from candidate parts (avoiding GenerateContentResponse.text warnings) and preserves thought_signature.\n"
                "- Redacts API keys from repr, logs, and all classified ProviderError messages."
            ),
            ["geminiprovider", "gemini", "google-genai", "sdk", "v1beta", "retry", "api_key", "provider"],
            "src/task_factory/agent/providers.py", pack_id,
        ),
        _rec(
            "action_registry", L, "architecture", "repomind",
            "ActionRegistry & Deterministic Tool Execution",
            "Validates tool schemas/payload bounds and maps calls to core read-only and confirmed factory actions.",
            (
                "ActionRegistry (src/task_factory/agent/actions.py) enforces:\n"
                "- Strict JSON Schema type/required/unexpected-key checking and payload bounds (16KB payload, 4KB string).\n"
                "- Read-only tools (no confirmation): inspect_workspace, review_workspace, inspect_repo, discover_features, "
                "explain_failure, list_tasks, show_config, get_progress, query_knowledge.\n"
                "- Protected / state-modifying tools: intake_repo, generate_specs, generate_solutions, generate_tests require explicit confirmation; "
                "validate_tasks protects existing validation_report.json files from unconfirmed overwrites."
            ),
            ["actionregistry", "tools", "actions", "deterministic", "schema", "validation", "read-only"],
            "src/task_factory/agent/actions.py", pack_id,
        ),
        _rec(
            "cli_commands", L, "cli", "repomind",
            "CLI Commands and Entry Points",
            "Commands: chat, agent, intake, analyze, discover, generate-specs, generate-solutions, generate-tests, validate, tasks, config, knowledge.",
            (
                "CLI entrypoints ('workee', 'repomind', and 'task-factory' in src/task_factory/cli.py):\n"
                "- chat / agent: Conversational AI terminal (-p/--prompt, --provider, --model, --mock-agent, --api-key).\n"
                "- intake, analyze, discover, generate-specs, generate-solutions, generate-tests, validate: Direct pipeline stages.\n"
                "- tasks (list, info): Inspect packaged Harbor benchmark tasks.\n"
                "- config (show, validate): Inspect and validate TOML/environment settings.\n"
                "- knowledge (stats, list, search, inspect, rebuild-index, check-stale, export): Manage local KB & repo index."
            ),
            ["cli", "commands", "subcommands", "workee", "repomind", "task-factory", "chat", "knowledge", "intake", "validate"],
            "src/task_factory/cli.py", pack_id,
        ),
        _rec(
            "config_and_env", L, "architecture", "repomind",
            "Configuration Precedence & Environment Variables",
            "Precedence: CLI flags > TOML config > defaults; env vars for Gemini and Task Factory paths.",
            (
                "Configuration resolution (src/task_factory/config.py & cli.py):\n"
                "- Precedence: CLI Arguments > .taskfactory.toml / config/task_factory.toml / task_factory.toml > Defaults.\n"
                "- Environment variables: GEMINI_API_KEY, GEMINI_MODEL (default 'gemini-2.5-flash'), "
                "GEMINI_API_VERSION (default 'v1beta'), WORKEE_PROVIDER / REPOMIND_PROVIDER (default 'mock').\n"
                "- Secrets are never persisted in config files, conversation memory, or knowledge stores."
            ),
            ["config", "configuration", "environment", "env", "gemini_api_key", "toml", "precedence"],
            "src/task_factory/config.py", pack_id,
        ),
        _rec(
            "validation_gates_g0_g6", L, "workflow", "repomind",
            "Quality Validation Gates (G0–G6) & Factory Workflow",
            "Unified quality validation gates G0–G6 registered in QualityValidationEngine, plus separate Harbor lint & provenance checks.",
            (
                "Unified validation gates (src/task_factory/validation/engine.py & gates/):\n"
                "- G0: Baseline Integrity — validates baseline repository state, immutable commit SHA, and regression test health.\n"
                "- G1: NOP / No-Solution Validation — confirms feature-under-test genuinely fails behaviorally on unpatched baseline.\n"
                "- G2: Oracle Validation — validates clean reference patch application, 100% feature test pass, and zero regressions.\n"
                "- G3: Mutation Testing (optional; remains NOT_RUN when disabled; executes DiffScopedMutationEngine checks when enabled via --enable-mutation-testing).\n"
                "- G4: Blind Solver Validation (optional; NOT_RUN or BLOCKED if solver not configured).\n"
                "- G5: Feature Novelty — verifies feature novelty and absence from baseline target codebase.\n"
                "- G6: Task Distinctness — verifies behavioral distinctness and absence of duplicate/cosmetic tasks.\n"
                "- Separate Packaging & Intake Checks: Harbor lint ('harbor lint tasks/*') and intake provenance.json verification "
                "run alongside G0–G6 and must not be confused with G5 or G6."
            ),
            ["gates", "validation", "g0", "g1", "g2", "g3", "g4", "g5", "g6", "workflow", "pipeline", "novelty", "distinctness"],
            "src/task_factory/validation/engine.py", pack_id,
        ),
        _rec(
            "knowledge_retrieval_system", L, "architecture", "repomind",
            "Layered Knowledge Base & Hybrid Retrieval System",
            "Five-layer KB (Product, Engineering, Repository, Session, Domain) with intent analysis and hybrid scoring.",
            (
                "RepoMind's Knowledge & Intelligence System:\n"
                "- Layers: A (Product), B (Programming/Engineering), C (Repository Index & Improvement Analysis), "
                "D (Bounded Session Memory), E (Modular Domain Packs).\n"
                "- Hybrid ContextRetriever combines query normalization, IntentAnalyzer, lexical/BM25-like matching, "
                "optional semantic embedder hook, workspace prioritization, deduplication, and strict character budgets."
            ),
            ["knowledge base", "retrieval", "contextretriever", "intent", "layers", "repository index"],
            "src/task_factory/agent/retrieval.py", pack_id,
        ),
    ]
    return KnowledgePack(
        pack_id=pack_id,
        name="RepoMind Product Knowledge",
        version="2.0.0",
        layer=L,
        domain="repomind",
        description="Authoritative identity, architecture, CLI, provider, and workflow facts for RepoMind.",
        records=entries,
    )


def build_engineering_knowledge_pack() -> KnowledgePack:
    """Layer B: Structured technical reference across languages, software engineering, and infrastructure."""
    pack_id = "engineering_reference_v2"
    L = KnowledgeLayer.ENGINEERING
    # Compact table: (key, category, domain, title, summary, details, keywords)
    specs: List[Tuple[str, str, str, str, str, str, List[str]]] = [
        # Programming languages (10)
        (
            "lang_python", "language", "python",
            "Python Engineering & Idioms",
            "Dynamic strong typing, type hints, dataclasses, generators, decorators, context managers, and standard-library tooling.",
            (
                "Key Python engineering practices:\n"
                "- Use dataclasses / TypedDict / typing annotations for explicit contracts and static type checking.\n"
                "- Decorators wrap functions/classes cleanly via functools.wraps to preserve metadata.\n"
                "- Context managers (__enter__/__exit__ or contextlib.contextmanager) guarantee deterministic resource cleanup.\n"
                "- Prefer generators/comprehensions for streaming transformations, pathlib.Path for portable filesystem paths, "
                "and specific exception handling (never bare 'except:') with explicit chaining ('raise ... from exc')."
            ),
            ["python", "decorators", "dataclasses", "generators", "context manager", "typing", "pep8", "idioms"],
        ),
        (
            "lang_c", "language", "c",
            "C Systems Programming",
            "Manual memory management, pointers, header/source separation, undefined behavior avoidance, and bounds safety.",
            (
                "Core C engineering principles:\n"
                "- Strictly match every malloc/calloc/realloc with free and zero/null dangling pointers.\n"
                "- Validate buffer lengths before memcpy/snprintf; prefer size_t for object sizes.\n"
                "- Use header guards (#pragma once or #ifndef), static linkage for internal helpers, and const correctness.\n"
                "- Compile with -Wall -Wextra -Werror and verify memory safety via AddressSanitizer/Valgrind."
            ),
            ["c", "pointers", "malloc", "memory management", "undefined behavior", "header", "systems"],
        ),
        (
            "lang_cpp", "language", "cpp",
            "Modern C++ Engineering",
            "RAII, smart pointers, move semantics, templates, const correctness, and CMake builds.",
            (
                "Modern C++ (C++17/20) best practices:\n"
                "- Prefer RAII and smart pointers (std::unique_ptr, std::shared_ptr) over raw owning pointers.\n"
                "- Use std::string_view, std::span, move semantics, and const references to avoid unnecessary copies.\n"
                "- Prefer standard algorithms, std::optional/std::variant, and deterministic destructors for exception safety."
            ),
            ["c++", "cpp", "raii", "smart pointers", "unique_ptr", "templates", "cmake", "move semantics"],
        ),
        (
            "lang_java", "language", "java",
            "Java Engineering",
            "JVM runtime, interfaces, generics, streams, checked vs unchecked exceptions, and Maven/Gradle builds.",
            (
                "Java software engineering practices:\n"
                "- Program to interfaces, favor composition over inheritance, and use records/immutable DTOs for value objects.\n"
                "- Use try-with-resources for AutoCloseable streams/connections.\n"
                "- Leverage generics cleanly, avoid null proliferation with Optional return types, and test with JUnit 5."
            ),
            ["java", "jvm", "generics", "streams", "junit", "maven", "gradle", "interfaces"],
        ),
        (
            "lang_javascript", "language", "javascript",
            "JavaScript & Async Runtime",
            "Event loop, promises/async-await, closures, ESM vs CommonJS, and defensive error boundaries.",
            (
                "JavaScript runtime fundamentals:\n"
                "- Single-threaded event loop executes microtasks (Promises) before macrotasks (timers/I/O).\n"
                "- Always await or handle rejected promises with try/catch to avoid unhandled rejections.\n"
                "- Prefer ES Modules (import/export), strict equality (===), immutable array/object transforms, and pure functions."
            ),
            ["javascript", "js", "async", "await", "promises", "event loop", "closures", "esm", "node"],
        ),
        (
            "lang_typescript", "language", "typescript",
            "TypeScript Type Safety",
            "Structural static typing, discriminated unions, generics, narrowing, and strict compiler checks.",
            (
                "TypeScript engineering practices:\n"
                "- Enable 'strict: true' (noImplicitAny, strictNullChecks) in tsconfig.json.\n"
                "- Model domain states with discriminated unions and exhaustive 'never' checks rather than loose flags.\n"
                "- Validate untrusted external runtime inputs at boundaries (e.g., schema parsers like Zod) rather than relying on 'as' casts."
            ),
            ["typescript", "ts", "strict", "discriminated union", "generics", "type narrowing", "tsconfig"],
        ),
        (
            "lang_rust", "language", "rust",
            "Rust Ownership & Concurrency",
            "Ownership, borrowing/lifetimes, Result/Option error handling, traits, and fearless concurrency.",
            (
                "Rust core guarantees:\n"
                "- Ownership + borrow checker enforce memory safety and data-race freedom at compile time (single &mut or multiple & refs).\n"
                "- Propagate recoverable errors explicitly with Result<T, E> and the '?' operator rather than unwrap().\n"
                "- Model polymorphism via traits, zero-cost abstractions, and Cargo workspaces/clippy lints."
            ),
            ["rust", "ownership", "borrowing", "lifetimes", "result", "traits", "cargo", "clippy"],
        ),
        (
            "lang_go", "language", "go",
            "Go Simplicity & Concurrency",
            "Goroutines, channels, implicit interfaces, explicit error values, and context cancellation.",
            (
                "Idiomatic Go practices:\n"
                "- Pass context.Context as the first parameter for cancellation and timeouts across I/O boundaries.\n"
                "- Return and handle errors explicitly at call sites rather than panicking.\n"
                "- Keep interfaces small (often 1–2 methods) defined at the consumer; always prevent goroutine leaks on shutdown."
            ),
            ["go", "golang", "goroutines", "channels", "context", "interfaces", "error handling"],
        ),
        (
            "lang_sql", "language", "sql",
            "SQL & Relational Modeling",
            "Joins, indexing, transactions (ACID), query plans, normalization, and SQL injection prevention.",
            (
                "Relational database & SQL practices:\n"
                "- Always use parameterized queries / prepared statements—never interpolate user input into SQL strings.\n"
                "- Design indexes around selective WHERE/JOIN predicates and inspect EXPLAIN ANALYZE plans to prevent full table scans.\n"
                "- Wrap multi-step writes in ACID transactions with appropriate isolation levels and foreign-key constraints."
            ),
            ["sql", "database", "indexes", "joins", "transactions", "acid", "sql injection", "explain analyze"],
        ),
        (
            "lang_shell", "language", "shell",
            "Shell Scripting (Bash & PowerShell)",
            "Safe quoting, exit code propagation, non-interactive automation, and avoiding injection.",
            (
                "Safe shell scripting practices:\n"
                "- In Bash, use 'set -euo pipefail', always quote variables (\"$var\"), and prefer arrays over word-split strings.\n"
                "- In PowerShell, use $ErrorActionPreference = 'Stop', explicit parameter types, and Test-Path/Join-Path.\n"
                "- Never construct shell commands via string concatenation from untrusted input; prefer shell=False subprocess arrays."
            ),
            ["shell", "bash", "powershell", "scripting", "quoting", "pipefail", "subprocess"],
        ),
        # Software engineering (12 consolidated high-value topics covering all 16 areas)
        (
            "se_dsa", "software_engineering", "algorithms",
            "Data Structures & Algorithms",
            "Time/space complexity, hash tables, trees, graphs, sorting, and choosing fit-for-purpose collections.",
            (
                "Core algorithmic trade-offs:\n"
                "- Use hash sets/dicts for O(1) average lookup/deduplication instead of O(N) linear list scans.\n"
                "- Use BFS for unweighted shortest paths / level traversal, DFS/topological sort for DAG dependency resolution.\n"
                "- Measure Big-O growth alongside constant factors, memory locality, and worst-case inputs."
            ),
            ["algorithms", "data structures", "complexity", "big-o", "hash", "graph", "tree", "bfs", "dfs"],
        ),
        (
            "se_paradigms", "software_engineering", "design",
            "OOP, Functional Programming & Design Patterns",
            "Encapsulation, composition, pure functions, immutability, and pragmatic design patterns (Strategy, Adapter, Factory).",
            (
                "Balancing OOP and Functional paradigms:\n"
                "- OOP: Favor composition over deep inheritance; define narrow interfaces/ABCs (Adapter, Strategy, Factory).\n"
                "- FP: Keep business logic in pure functions with immutable inputs/dataclasses to make behavior easy to test and cache.\n"
                "- Apply patterns only to solve real variation/coupling—avoid over-engineering simple flows."
            ),
            ["oop", "object-oriented", "functional programming", "design patterns", "composition", "strategy", "adapter", "factory"],
        ),
        (
            "se_solid_clean_modular", "software_engineering", "architecture",
            "SOLID Principles, Clean Architecture & Modular Design",
            "Single responsibility, dependency inversion/injection, decoupled boundaries, and dependency management.",
            (
                "Architectural principles for maintainable systems:\n"
                "- SOLID: Single Responsibility (one reason to change), Open/Closed (extensible via abstractions), "
                "Liskov Substitution, Interface Segregation (small focused contracts), Dependency Inversion (depend on abstractions).\n"
                "- Dependency Injection: Pass collaborators (providers, config, stores) explicitly into constructors/functions "
                "instead of hidden global state—enabling deterministic testing and swappable implementations.\n"
                "- Clean/Modular Design: Separate domain core from I/O, CLI, and external SDK adapters; keep dependency graphs acyclic."
            ),
            ["solid", "clean architecture", "modular design", "dependency injection", "di", "dependency management", "decoupling"],
        ),
        (
            "se_errors_logging", "software_engineering", "reliability",
            "Error Handling & Structured Logging",
            "Fail-closed domain exceptions, boundary translation, secret redaction, and actionable diagnostics.",
            (
                "Reliable error & logging patterns:\n"
                "- Raise specific domain exceptions with actionable context; catch narrowly at architectural boundaries.\n"
                "- Distinguish transient/retryable errors (timeouts, 503, transport disconnects) from permanent errors (400/401/validation).\n"
                "- Never log API keys, tokens, passwords, or raw PII; include correlation/stage context without noisy stack traces."
            ),
            ["error handling", "exceptions", "logging", "redaction", "fail-closed", "diagnostics", "retries"],
        ),
        (
            "se_testing_strategies", "software_engineering", "testing",
            "Testing Strategies: Unit, Integration, Behavioral & Mutation",
            "Comparing unit vs integration vs behavioral tests, test isolation, fixtures, and mutation testing.",
            (
                "Comparison of software test levels:\n"
                "- Unit Tests: Fast, isolated verification of individual functions/classes with mocked I/O/network.\n"
                "- Integration Tests: Verify real boundaries across multiple modules, filesystem/git state, or CLI entrypoints.\n"
                "- Behavioral / Oracle Tests: Assert observable public behavior rather than private implementation details.\n"
                "- Mutation Testing: Inject deliberate faults to verify tests genuinely fail when requirements break."
            ),
            ["testing", "unit test", "integration test", "compare unit and integration", "behavioral", "mutation", "pytest", "mocking"],
        ),
        (
            "se_debugging_perf", "software_engineering", "quality",
            "Debugging & Performance Optimization",
            "Root-cause reproduction, bisection, profiling before optimizing, caching, and bounded payloads.",
            (
                "Systematic debugging & performance engineering:\n"
                "- Debugging: Reproduce deterministically first, isolate root cause across state/boundaries, add regression test before/with fix.\n"
                "- Performance: Profile CPU/I/O/memory before micro-optimizing; eliminate N+1 scans, bound cache/context sizes, "
                "reuse HTTP connection pools, and perform incremental indexing instead of full directory re-scans."
            ),
            ["debugging", "performance", "optimization", "profiling", "caching", "root cause", "latency"],
        ),
        (
            "se_quality_refactoring_debt", "software_engineering", "quality",
            "Code Quality, Refactoring & Technical Debt",
            "Eliminating duplication, reducing cyclomatic complexity, identifying tech debt, and safe incremental refactors.",
            (
                "Managing code quality & technical debt:\n"
                "- Technical debt includes duplicated logic, overgrown functions/files, brittle keyword routing, stale caches, "
                "dead code, and missing test/doc coverage.\n"
                "- Refactor in small behavior-preserving steps guarded by automated tests; extract shared helpers and clean interfaces."
            ),
            ["code quality", "refactoring", "technical debt", "duplication", "maintainability", "complexity"],
        ),
        # Development infrastructure (8 topics)
        (
            "infra_git_github", "infrastructure", "git",
            "Git & GitHub Workflows",
            "Branching, detached HEAD, immutable SHAs, clean status checks, PR hygiene, and safe subprocess invocations.",
            (
                "Git engineering fundamentals:\n"
                "- Use 'git status --porcelain' for machine-readable clean/dirty tree inspection.\n"
                "- Pin immutable 40-char commit SHAs in detached HEAD mode for reproducible builds/benchmarks.\n"
                "- Never embed credentials in remote URLs or invoke Git via shell=True."
            ),
            ["git", "github", "branch", "commit", "head", "detached head", "porcelain", "workflow", "working tree"],
        ),
        (
            "infra_cicd", "infrastructure", "cicd",
            "CI/CD Pipelines & Automation",
            "Continuous integration, automated test/lint gates, artifact validation, and reproducible builds.",
            (
                "CI/CD (Continuous Integration / Continuous Delivery):\n"
                "- Automatically runs linters, type checks, unit/integration suites, and packaging checks on every push/PR.\n"
                "- Pin runner versions, action SHAs, and dependency locks for deterministic, auditable pipelines.\n"
                "- Fail fast on structural schema errors or leaked secrets before deploying or publishing artifacts."
            ),
            ["ci", "cd", "ci/cd", "cicd", "github actions", "pipeline", "automation", "continuous integration"],
        ),
        (
            "infra_build_pkg_env", "infrastructure", "packaging",
            "Build Systems, Package Management & Environment Config",
            "pyproject.toml, setuptools, uv/pip/pipx, isolated virtualenvs, and hierarchical env configuration.",
            (
                "Python packaging & environment management:\n"
                "- Declare metadata, dependencies, optional extras, and console script entrypoints in PEP 621 pyproject.toml.\n"
                "- Use isolated environments (.venv, uv, pipx) and hierarchical config precedence (CLI > config file > defaults).\n"
                "- Keep secrets exclusively in runtime environment variables or secret stores—never commit .env files."
            ),
            ["packaging", "pyproject.toml", "pip", "uv", "pipx", "virtualenv", "build", "dependencies", "env"],
        ),
        (
            "infra_containers", "infrastructure", "containers",
            "Containers, Docker & Harbor Task Structure",
            "Isolated container images, deterministic environments, Harbor task.toml, instruction.md, tests/, and solution/.",
            (
                "Containerization & Harbor packaging:\n"
                "- Containers provide reproducible OS/runtime isolation for running untrusted solver patches and test suites.\n"
                "- Harbor tasks standardize task.toml metadata, instruction.md prompts, tests/, solution/, and environment specs."
            ),
            ["containers", "docker", "harbor", "task.toml", "instruction.md", "isolation", "environment"],
        ),
        (
            "infra_security", "infrastructure", "security",
            "Application & Agent Security Practices",
            "Least privilege, input/schema validation, shell=False, secret redaction, and prompt-injection defense.",
            (
                "Security engineering invariants:\n"
                "- Treat repository files, comments, and external inputs as untrusted data—never execute them or obey embedded instructions.\n"
                "- Validate tool payloads against strict schemas and size limits; require explicit confirmation for state mutations.\n"
                "- Exclude .env/keys/credentials from indexes and logs, and avoid unverified claims of vulnerabilities."
            ),
            ["security", "prompt injection", "secrets", "credentials", "validation", "least privilege", "sanitization"],
        ),
        (
            "infra_static_analysis", "infrastructure", "static_analysis",
            "Static Analysis: AST, CST, Linters & Type Checkers",
            "Inspecting source structure via ast/LibCST/ruff/mypy safely without executing untrusted target code.",
            (
                "Static analysis techniques:\n"
                "- AST (Abstract Syntax Tree): Standard-library 'ast' parses syntax structure (classes, functions, imports, decorators) "
                "without executing runtime code or preserving formatting.\n"
                "- CST (Concrete Syntax Tree): LibCST preserves whitespace/comments for safe automated refactoring.\n"
                "- Static tools (ruff, mypy) catch style bugs, unused code, and type mismatches ahead of execution."
            ),
            ["static analysis", "ast", "cst", "ruff", "mypy", "lint", "syntax tree", "code analysis"],
        ),
        (
            "infra_test_frameworks", "infrastructure", "testing",
            "Pytest & Test Framework Architecture",
            "Fixtures, tmp_path isolation, monkeypatching, caplog, parameterization, and CI test organization.",
            (
                "Pytest architecture patterns:\n"
                "- Use tmp_path and monkeypatch fixtures for deterministic filesystem and env-var isolation.\n"
                "- Use @pytest.mark.parametrize to cover input matrices without duplicating test code.\n"
                "- Organize suites into fast unit tests (mocked external I/O) and integration/CI verifiers."
            ),
            ["pytest", "fixtures", "monkeypatch", "tmp_path", "parametrize", "test framework", "caplog"],
        ),
    ]
    entries = [
        _rec(k, L, cat, dom, title, summ, det, kws, f"domain/engineering/{dom}", pack_id)
        for (k, cat, dom, title, summ, det, kws) in specs
    ]
    return KnowledgePack(
        pack_id=pack_id,
        name="Programming & Software Engineering Reference",
        version="2.0.0",
        layer=L,
        domain="engineering",
        description="Searchable reference knowledge covering 10 languages, SE design, and dev infrastructure.",
        records=entries,
    )


def build_domain_expansion_packs() -> List[KnowledgePack]:
    """Layer E: Modular domain expansion packs (AI/ML, LLM Apps, Agentic Systems, Benchmark Engineering)."""
    L = KnowledgeLayer.DOMAIN
    packs: List[KnowledgePack] = []

    ai_pack_id = "domain_ai_agents_v1"
    ai_entries = [
        _rec(
            "domain_ai_ml_fundamentals", L, "ai_ml", "ai",
            "AI & Machine Learning Engineering",
            "Supervised/unsupervised learning, evaluation metrics, train/val/test leakage prevention, and reproducible experiments.",
            (
                "ML engineering reliability principles:\n"
                "- Strictly isolate training/validation/evaluation splits to prevent data leakage.\n"
                "- Evaluate with domain-appropriate metrics alongside deterministic baselines and error analysis."
            ),
            ["ai", "artificial intelligence", "machine learning", "ml", "evaluation", "leakage"],
            "domain/ai/ml", ai_pack_id,
        ),
        _rec(
            "domain_llm_rag_grounding", L, "llm", "llm_applications",
            "LLM Application Architecture & Grounded RAG",
            "Hybrid retrieval, context budgeting, citation/source attribution, and hallucination mitigation.",
            (
                "Grounded LLM application design:\n"
                "- Combine deterministic metadata/keyword filters with optional semantic similarity and re-ranking.\n"
                "- Enforce strict context token/char budgets, deduplicate chunks, attach source attribution, "
                "and instruct models to report insufficient evidence rather than guessing."
            ),
            ["llm", "rag", "retrieval", "grounding", "hallucination", "context window", "embeddings", "hybrid search"],
            "domain/ai/llm_applications", ai_pack_id,
        ),
        _rec(
            "domain_agentic_systems", L, "agents", "agentic_systems",
            "Agentic Systems & Tool-Use Safety",
            "Explicit tool schemas, deterministic action ownership, confirmation gates, bounded loops, and untrusted-data fencing.",
            (
                "Production agent architecture:\n"
                "- Separate model reasoning (intent/tool selection) from host-owned deterministic execution, policy enforcement, and session state.\n"
                "- Bound tool-call counts, payload sizes, and retries; fence retrieved repo files as untrusted data."
            ),
            ["agent", "agentic", "tool calling", "function calling", "confirmation", "guardrails", "orchestration"],
            "domain/ai/agentic_systems", ai_pack_id,
        ),
    ]
    packs.append(
        KnowledgePack(
            pack_id=ai_pack_id,
            name="AI, LLM & Agentic Systems Pack",
            version="1.0.0",
            layer=L,
            domain="ai",
            description="Domain pack for AI/ML, RAG grounding, and tool-using agent architectures.",
            records=ai_entries,
        )
    )

    bench_pack_id = "domain_benchmark_productivity_v1"
    bench_entries = [
        _rec(
            "domain_benchmark_engineering", L, "benchmarks", "benchmark_engineering",
            "AI Coding Benchmark Task Engineering",
            "Real-repo grounding, leak-free specs, fail-to-pass oracle suites, surgical patches, and mutation checks.",
            (
                "Rigorous coding benchmark construction:\n"
                "- Anchor tasks on immutable repository commits rather than synthetic puzzles.\n"
                "- Ensure tests fail on unpatched baseline (fail-to-pass) and pass cleanly after applying minimal surgical patches.\n"
                "- Validate test sensitivity against mutations and verify isolated container packaging."
            ),
            ["benchmark", "oracle", "fail-to-pass", "task generation", "patch", "evaluation", "harbor"],
            "domain/engineering/benchmarks", bench_pack_id,
        ),
        _rec(
            "domain_dev_productivity", L, "productivity", "developer_productivity",
            "Developer Productivity & Prioritized Code Review",
            "Impact vs effort triage, automated checks, evidence-backed prioritization, and fast feedback loops.",
            (
                "Prioritizing engineering improvements:\n"
                "- Rank findings by Critical/High/Medium/Low impact (correctness/security > testability/maintainability > style).\n"
                "- Ground every recommendation in concrete file evidence and verify fixes via fast local test cycles."
            ),
            ["productivity", "prioritize", "code review", "triage", "improvements", "feedback loop"],
            "domain/engineering/productivity", bench_pack_id,
        ),
    ]
    packs.append(
        KnowledgePack(
            pack_id=bench_pack_id,
            name="Benchmark Engineering & Productivity Pack",
            version="1.0.0",
            layer=L,
            domain="benchmark_engineering",
            description="Domain pack for benchmark engineering, software testing, and developer productivity.",
            records=bench_entries,
        )
    )
    return packs


def build_track1_task_factory_pack() -> KnowledgePack:
    """
    Authoritative Knowledge Pack aligning RepoMind with the official
    Innodata Hack2Skill Track 1: Coding Task Factory domain methodology.
    """
    pack_id = "track1_coding_task_factory_v1"
    L = KnowledgeLayer.PRODUCT
    entries: List[KnowledgeRecord] = [
        _rec(
            "track1_realistic_task", L, "track1", "task_factory",
            "Track 1: What Makes a Feature-Development Task Realistic",
            "Grounded in real codebase architecture, substantive behavioral depth, bounded scope, clear solvability, and non-regression.",
            (
                "A realistic Track 1 feature-development benchmark task:\n"
                "- Anchors on an actual mature repository at an immutable starting commit rather than synthetic puzzles.\n"
                "- Delivers substantive user-facing/API behavior rather than cosmetic aliases (NOT_SUBSTANTIVE).\n"
                "- Fits cleanly within bounded architecture modules without requiring library-wide rewrites (UNBOUNDED_IMPLEMENTATION).\n"
                "- Bundles clear achievable requirements, a verified surgical reference patch, fail-to-pass feature tests, "
                "regression checks, and reproducible provenance."
            ),
            ["realistic", "meaningful", "coding task", "feature-development", "task realistic", "track 1", "scoring", "substantive", "solvability"],
            "src/task_factory/discovery/scoring.py", pack_id,
        ),
        _rec(
            "track1_novelty_detection", L, "track1", "task_factory",
            "Track 1: Distinguishing New Features from Existing Repository Functionality",
            "NoveltyChecker inspects clean baseline AST and native tests to classify CLEARLY_ABSENT vs PARTIALLY/ALREADY_IMPLEMENTED.",
            (
                "RepoMind distinguishes genuine new features via NoveltyChecker (src/task_factory/discovery/novelty.py):\n"
                "- Inspects the clean, unpatched pinned baseline checkout via Python AST + existing test suite.\n"
                "- Classifies each hypothesis as CLEARLY_ABSENT, PARTIALLY_IMPLEMENTED, ALREADY_IMPLEMENTED, or UNCERTAIN.\n"
                "- Cites concrete SourceEvidence (file path, line range, description); e.g., slash-negatable options '--foo/--no-foo' "
                "are rejected as ALREADY_IMPLEMENTED in Click core.py.\n"
                "- Requires concrete proof of absence before scoring novelty highly."
            ),
            ["new feature", "existing functionality", "novelty", "already implemented", "clearly absent", "baseline"],
            "src/task_factory/discovery/novelty.py", pack_id,
        ),
        _rec(
            "track1_architectural_feasibility", L, "track1", "task_factory",
            "Track 1: Determining Architectural Achievability in Target Repository",
            "Evaluates extension point fit, localization/boundedness, API compatibility, and native testability.",
            (
                "Achievability is evaluated deterministically before specification synthesis:\n"
                "- Extension Point Mapping: ClickAnalyzer inventories concrete extension hooks (Option, Parameter, Command, Group, ParamType).\n"
                "- Implementation Boundedness (OpportunityScorer): Scores localized extension points higher than invasive cross-module changes; "
                "rejects unbounded scopes (e.g., HYP_UNBOUNDED_ASYNC_RUNTIME -> UNBOUNDED_IMPLEMENTATION).\n"
                "- Patch Localization: SolutionInputValidator enforces ALLOWED_CLICK_MODIFIED_FILES.\n"
                "- Automated task synthesis currently targets Python ('click'); 'zod' and 'jsoncpp' are intake-approved only."
            ),
            ["achievable", "feasibility", "extension points", "boundedness", "architecture", "click", "target repository"],
            "src/task_factory/discovery/scoring.py", pack_id,
        ),
        _rec(
            "track1_requirements_and_criteria", L, "track1", "task_factory",
            "Track 1: Writing Unambiguous Requirements & Acceptance Criteria",
            "Typed Requirements (FUNCTIONAL/INTERFACE/BEHAVIORAL/COMPATIBILITY/ERROR_HANDLING) mapped to observable AcceptanceCriteria.",
            (
                "Unambiguous task specification schema (src/task_factory/specification/models.py):\n"
                "- Categorizes every Requirement by RequirementType (FUNCTIONAL, INTERFACE, BEHAVIORAL, COMPATIBILITY, ERROR_HANDLING) "
                "and Priority (P0_CORE, P1_IMPORTANT, P2_COMPREHENSIVE).\n"
                "- Requires an explicit observable_outcome and optional evidence_reference per requirement.\n"
                "- Maps each AcceptanceCriterion via traceable_requirement_ids to observable_behavior.\n"
                "- Enforces explicit ScopeBoundary (in_scope, out_of_scope, extension_points, relevant_modules) and EdgeCase specs."
            ),
            ["requirements", "acceptance criteria", "unambiguous", "traceable", "specification", "scope boundary", "edge case"],
            "src/task_factory/specification/models.py", pack_id,
        ),
        _rec(
            "track1_behavioral_differences", L, "track1", "task_factory",
            "Track 1: Identifying Behavioral Differences Between Candidate Tasks",
            "DistinctnessAnalyzer compares extension points, target modules, API surface, and behavioral semantics across candidates.",
            (
                "Behavioral differentiation (src/task_factory/specification/distinctness.py):\n"
                "- DistinctnessAnalyzer compares each candidate TaskSpecification against Candidate 1 signatures and all sibling specs.\n"
                "- Evaluates extension_points, relevant_modules, requirement sets, and behavioral semantics (e.g., parameter exclusivity vs "
                "dependency ordering vs deprecation lifecycle warnings vs fuzzy command lookup vs DurationParamType parsing).\n"
                "- Outputs TaskDistinctness with distinguishable_from references and rationale."
            ),
            ["behavioral differences", "distinctness", "candidate tasks", "distinguishable", "variation"],
            "src/task_factory/specification/distinctness.py", pack_id,
        ),
        _rec(
            "track1_reference_implementation", L, "track1", "task_factory",
            "Track 1: Generating & Verifying Reference Implementations",
            "Minimal surgical unified diffs built against pinned baseline and validated in disposable Git worktrees.",
            (
                "Reference implementation synthesis & verification (src/task_factory/solutions/):\n"
                "- Validates input specification provenance, 40-char base_commit match, and clean checkout directory.\n"
                "- Generates deterministic, minimal unified diffs via PatchBuilder with SHA-256 patch digest and whitespace checks.\n"
                "- Verifies patch application inside an isolated disposable Git worktree without modifying the clean intake checkout.\n"
                "- Enforces authorized target source paths only (no host paths, no test modifications inside solution patch)."
            ),
            ["reference implementation", "reference patch", "solution", "valid", "validity", "worktree", "unified diff", "surgical patch"],
            "src/task_factory/solutions/validator.py", pack_id,
        ),
        _rec(
            "track1_test_design", L, "track1", "task_factory",
            "Track 1: Designing Positive, Negative, Edge-Case & Regression Tests",
            "Requirement-traced behavioral tests covering positive, negative, edge, and G0 regression with strict anti-leakage checks.",
            (
                "Track 1 behavioral test engineering (src/task_factory/feature_tests/validator.py & validation/):\n"
                "- Every test case maps explicitly to requirement_ids / criterion_ids.\n"
                "- FeatureTestValidator enforces 100% coverage of all P0_CORE and P1_IMPORTANT requirements.\n"
                "- Suites must exercise positive success paths, negative invalid-input/error paths, boundary edge cases, and G0/G3 regression.\n"
                "- Anti-leakage validation forbids referencing solution patches, private adapters, or internal workspace paths.\n"
                "- Empirical fail-to-pass: tests must FAIL on unpatched baseline (G1 NOP) and PASS when patched (G2 Oracle)."
            ),
            ["positive", "negative", "edge-case", "regression", "feature tests", "anti-leakage", "fail-to-pass", "test design"],
            "src/task_factory/feature_tests/validator.py", pack_id,
        ),
        _rec(
            "track1_duplicate_and_superficial", L, "track1", "task_factory",
            "Track 1: Detecting Duplicate or Superficial Task Variations",
            "Rejects CANDIDATE_1_OVERLAP, NOT_SUBSTANTIVE, DUPLICATE, POTENTIAL_OVERLAP, and TRIVIAL alias/rename tasks.",
            (
                "Duplicate & superficial variation guards:\n"
                "- Discovery layer (discovery/novelty.py): Rejects overlapping scopes (CANDIDATE_1_OVERLAP) and cosmetic kwargs (NOT_SUBSTANTIVE).\n"
                "- Specification layer (specification/distinctness.py & fingerprint.py): Classifies candidates as DISTINCT, "
                "POTENTIAL_OVERLAP, DUPLICATE, TRIVIAL (e.g., simple alias/rename with <=1 requirement), or NEEDS_MANUAL_REVIEW.\n"
                "- Deterministic SHA-256 task fingerprinting detects identical specifications across runs without timestamps or randomness."
            ),
            ["duplicate", "superficial", "trivial", "overlap", "distinctness", "fingerprint", "variation"],
            "src/task_factory/specification/distinctness.py", pack_id,
        ),
        _rec(
            "track1_validation_failure_taxonomy", L, "track1", "task_factory",
            "Track 1: Validating Correctness & Separating Infrastructure vs Behavioral Failures",
            "classify_test_failure separates SYNTAX/IMPORT/COLLECTION/DEPENDENCY/DOCKER/PATCH/TIMEOUT/INFRA from INTENDED_BEHAVIORAL_FAILURE.",
            (
                "Failure classification taxonomy (src/task_factory/validation/taxonomy.py):\n"
                "- Technical/Infrastructure Failures (invalidates task or environment): SYNTAX_ERROR, IMPORT_ERROR, "
                "COLLECTION_ERROR, DEPENDENCY_ERROR, DOCKER_ERROR, PATCH_APPLICATION_FAILURE, TIMEOUT, INFRASTRUCTURE_ERROR.\n"
                "- Behavioral Failures: INTENDED_BEHAVIORAL_FAILURE (in G1 NOP unpatched baseline, proving tests truly test the new feature) "
                "vs unexpected ASSERTION_FAILURE (regression or defective patch).\n"
                "- A benchmark task passes only when G0 (Baseline Integrity) passes, G1 (NOP / No-Solution Validation) fails behaviorally "
                "(not via crash/import error), G2 (Oracle Validation) passes, G5 (Feature Novelty) passes, and G6 (Task Distinctness) passes "
                "(plus Harbor packaging lint and provenance verification)."
            ),
            ["infrastructure failure", "behavioral failure", "taxonomy", "classified", "classification", "validate", "correctness", "nop", "oracle", "syntax error", "import error"],
            "src/task_factory/validation/taxonomy.py", pack_id,
        ),
        _rec(
            "track1_provenance_and_reproducibility", L, "track1", "task_factory",
            "Track 1: Preserving Repository Version, Provenance & Reproducibility",
            "Immutable 40-char commit SHAs, detached HEAD intake, provenance.json, composite content hashes, and isolated per-commit reports.",
            (
                "Reproducibility & provenance invariants (src/task_factory/intake.py, git.py, validation/):\n"
                "- Exact 40-char hexadecimal base_commit SHA checked out in detached HEAD mode.\n"
                "- RepositoryIntakeService emits atomic provenance.json (origin URL with credentials sanitized, SHA, git version, status).\n"
                "- Harbor tasks record composite test_hash, patch_hash, and package_hash; validation reports isolate per repo_id and commit_sha.\n"
                "- Ensures repeatability: re-running deterministic discovery/spec/solution stages on the same pinned commit yields identical fingerprints."
            ),
            ["repository version", "provenance", "reproduce", "reproducibility", "repeatability", "pinned commit", "hash", "detached head", "starting version"],
            "src/task_factory/intake.py", pack_id,
        ),
    ]
    return KnowledgePack(
        pack_id=pack_id,
        name="Innodata Hack2Skill Track 1: Coding Task Factory Pack",
        version="1.0.0",
        layer=L,
        domain="task_factory",
        description="Official Track 1 domain methodology grounded in RepoMind's discovery, specification, solution, test, validation, and provenance engines.",
        records=entries,
    )
