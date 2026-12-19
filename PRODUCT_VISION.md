# Workee — Product Vision

**Document Status:** Active Source of Truth  
**Supersedes:** Hackathon-era Coding Task Factory vision (`01_Complete_Project_Plan.md`, `PROJECT_UNDERSTANDING.md`)

---

## 1. Product Definition

**Workee** is an AI-powered **Developer Intelligence CLI** with a conversational **AI CTO** that helps developers understand, evaluate, test, and improve their software projects.

Workee connects to a developer's local computer, scans project folders, detects the technology stack and runtime/tool versions, analyzes the codebase structurally, and delivers actionable technical intelligence—and complete, reproducible development task packages—through a permission-controlled conversational terminal interface and deterministic CLI commands.

---

## 2. Core Problem Statement

AI-assisted coding enables developers to generate entire features, modules, and applications faster than they can understand, review, test, or maintain them. This creates four widespread failure modes:

1. **Comprehension Deficit:** Developers ship or submit AI-generated code to leads and teams without understanding the architecture, control flow, or trade-offs.
2. **Quality & Maintainability Erosion:** Generated code often introduces hidden bugs, duplication, missing error handling, inconsistent patterns, and technical debt.
3. **Weak or Absent Verification:** Features are frequently delivered without unit, integration, edge-case, or negative tests—or without running them against the actual project environment.
4. **Product & Technical Blind Spots:** Developers lack an objective architectural reviewer ("CTO") and user-perspective critique ("simulated audience") to spot missing real-world capabilities, UX friction, and scalability gaps before shipping.

---

## 3. Product Philosophy

1. **Local-First & Environment-Aware:** Workee operates directly on the developer's local repository, folders, and installed runtimes/tools rather than requiring a fixed registry of external benchmark repos.
2. **Evidence-Backed Intelligence, Not Hand-Waving:** Structural insights come from deterministic AST analysis, filesystem/git inspection, and real test execution. AI-generated hypotheses and simulated feedback are explicitly labeled and never presented as deterministic facts or real customer research.
3. **Actionable Packages Over Plain-Text Advice:** When recommending improvements or fixes, Workee aims to produce complete, reproducible task packages (`instruction.md`, `solution/`, `tests/`, `environment/`, metadata, and acceptance criteria) rather than vague prose.
4. **Permission-Controlled Safety:** The CLI and conversational agent operate within explicit workspace boundaries, require confirmation for state-modifying actions, redact secrets, and never execute unrestricted shell commands.
5. **Preserve & Evolve:** Workee builds on its existing verified Python engineering core (`src/task_factory/`) rather than discarding working AST, validation, knowledge, and agent infrastructure.

---

## 4. Target Users

- **Individual Developers & AI-Assisted Builders:** Developers using AI coding assistants who want to understand their generated codebase, catch quality issues, generate real tests, and prepare confident submissions.
- **Tech Leads & Small Engineering Teams:** Engineers onboarding onto unfamiliar repositories or reviewing AI-heavy pull requests who need fast architectural maps, technical gap analysis, and reproducible improvement tasks.
- **Solo Founders & Indie Hackers:** Builders who need both a pragmatic CTO for architecture/tech-stack decisions and an AI-simulated audience to pressure-test product workflows before launch.

---

## 5. Product Positioning

Workee is **not**:
- A replacement IDE or an autonomous unconstrained coding bot that silently rewrites your repo.
- A benchmark-only competition harness (though its historical Harbor 0.25.x task-factory validation pipeline remains preserved as a verifiable engineering asset).
- A marketplace of real human testers (its audience mode is explicitly **AI-simulated** user-persona evaluation).

Workee **is**:
- A **terminal-native Developer Intelligence CLI** (`workee`) combining deterministic static/AST analysis, local test execution, a conversational AI CTO, AI-simulated audience evaluation, and reproducible task package generation.

---

## 6. Initial Product Scope (The Nine Primary Capabilities)

Workee's product direction is anchored on nine primary capabilities (detailed in [PRODUCT_SCOPE.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/PRODUCT_SCOPE.md)):

1. **Code Quality Analysis**
2. **Automatic Test Case Generation**
3. **Codebase & Project Understanding**
4. **AI-Simulated Audience & Project Testing**
5. **Conversational AI CTO**
6. **AST-Based Code Analysis**
7. **Feature Discovery & Real-World Recommendations**
8. **Technical Gap Analysis**
9. **Complete, Reproducible Task Packages**
