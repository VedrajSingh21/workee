# Workee — Product Scope

**Document Status:** Active Source of Truth  
**Related:** [PRODUCT_VISION.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/PRODUCT_VISION.md) | [CURRENT_STATE_AUDIT.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/CURRENT_STATE_AUDIT.md)

---

## 1. Detailed Capability Scope (The Nine Primary Features)

### 1. Code Quality Analysis
- Evaluate code quality across local project files and diffs.
- Identify potential bugs, code smells, duplication, complexity, and maintainability issues.
- Provide actionable findings with severity levels and exact source file/line references.
- **Boundary:** Deterministic checks (AST metrics, anti-pattern rules, linter/test signals) must be separated from AI-synthesized qualitative commentary.

### 2. Automatic Test Case Generation
- Understand existing code and intended behavior.
- Generate meaningful unit, integration, edge-case, and negative test cases.
- Execute tests using the project's supported testing framework (starting with `pytest` for Python) and report actual pass/fail results.
- **Boundary:** Never fabricate test results or claim a test passed without executing it.

### 3. Codebase & Project Understanding
- Scan local project folders, structure, modules, components, dependencies, and relationships.
- Detect frameworks, programming languages, package managers, and runtime/tool versions on the local machine.
- Explain how components work together so developers can understand unfamiliar or AI-generated codebases.

### 4. AI-Simulated Audience & Project Testing
- Infer the product's purpose and likely target users from the codebase and documentation.
- Generate relevant AI user personas to evaluate product usefulness, UX clarity, confusing workflows, missing functionality, and adoption barriers.
- Produce consolidated feedback and actionable recommendations.
- **Strict Epistemic Boundary:** This is **AI-simulated audience feedback**, not real human user testing or customer research. All simulated opinions must be labeled as simulated and kept strictly separate from verified software test results.

### 5. Conversational AI CTO
- Interactive conversational terminal agent (`workee`, `workee chat`, `workee agent`) acting as a pragmatic CTO.
- Answers natural-language questions about architecture, weakest areas, improvement priorities, scalability, technology choices, test failures, feature ideas, and task generation.
- Maintains bounded conversational context and invokes registered, permission-controlled project-analysis tools.
- **Safety Boundary:** No unrestricted shell execution (`shell=False` only for explicit allowlisted operations) and no uncontrolled file modifications without user confirmation.

### 6. AST-Based Code Analysis
- Parse supported languages via Abstract Syntax Trees using an extensible language-parser architecture.
- Extract classes, functions, imports, symbols, signatures, call/dependency relationships, and structural complexity.
- Provide evidence-backed structural insights (zero arbitrary code execution during parsing).
- **Current Language Support:** Python (`ast` standard library) is implemented; additional languages require explicit parser adapters and tests before being claimed as supported.

### 7. Feature Discovery & Real-World Recommendations
- Understand what the application does and who it serves.
- Identify missing capabilities and practical real-world improvements.
- Explain *why* each recommendation matters and prioritize by impact, feasibility, and complexity.
- **Quality Boundary:** Do not generate filler or cosmetic recommendations just to inflate counts.

### 8. Technical Gap Analysis
- Identify incomplete functionality, missing technical capabilities, architectural weaknesses, integration gaps, and scalability/maintainability concerns.
- Compare existing implementation against intended product functionality and recommend evidence-backed improvements.

### 9. Complete, Reproducible Task Packages
- Produce complete, self-contained development task packages rather than plain-text suggestions:
  - `instruction.md` — Clear task description and requirements.
  - `solution/` — Reference implementation or patch where applicable.
  - `tests/` — Automated validation and test cases.
  - `environment/` — Reproducible execution environment when needed.
  - `task.toml` (or equivalent metadata) — Task configuration and execution details.
  - Acceptance criteria, relevant source-code references, validation results, and provenance.
- **Evolution Boundary:** Packaging must serve real-world software development tasks in arbitrary repositories, not exclusively Harbor 0.25.x benchmark competition tasks.

---

## 2. Initial Release Boundaries & Explicit Exclusions

### In Scope for Near-Term Evolution
- Modular monolithic Python CLI (`workee`) targeting local developer repositories.
- Python AST analysis and `pytest` execution (already present as foundation), plus local tech-stack/version detection.
- Conversational AI CTO with offline deterministic fallback (`mock`) and optional `gemini` provider (`GEMINI_API_KEY`).
- Permission-controlled, workspace-confined tool execution with interactive `[y/N]` confirmation for mutations.

### Explicitly Excluded (Unless Explicitly Scoped Later)
- **Unrestricted autonomous shell/deploy execution** by the LLM.
- **Claiming untested language support** (e.g., claiming full TypeScript/C++ AST analysis before adapters are implemented and tested).
- **Microservices, external vector databases, or complex multi-agent orchestration** without a demonstrated technical need.
- **Presenting AI-simulated audience feedback as empirical user research.**
- **Deleting working benchmark-factory modules** (`intake`, `validation`, `tasks/click_*`) while transitioning; they remain preserved and backward-compatible until superseded or modularized.
