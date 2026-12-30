# Workee alpha — executable release boundary

This milestone closes the local-first developer-intelligence workflow, not a production-grade autonomous coding platform. Every default command must run with an installed wheel and no model service.

## What the release gate actually proves

Run `python scripts/verify_release.py` from the source checkout using the Python environment containing the installed Workee wheel. It constructs disposable, authored fixtures and invokes the **console executable** outside the source directory. Credentials and external provider settings are excluded.

- Fresh installation and local configuration validation without a legacy benchmark workspace.
- Read-only scan, explanation, quality report, gap report, simulated audience, tests preview, four-agent team, real Core CTO dispatch, and task package with provenance.
- Exact improvement preview, explicit local application of three changes, four actual passing generated pytest tests, and restoration of planned files on a failing test case.
- Diff-scoped critical severity gate rejects a static fixture. Its unsafe source is never executed.
- Shipped Core model evaluates 50/56 on the authored held-out routing dataset.

The 0.1.1 alpha patch candidate also checks package version consistency across the console aliases/help, recovery from malformed configuration and rejection of invalid nested help commands.

The wheel smoke is a required step in the existing Linux and Windows Python 3.12 CI matrix. A failed smoke is a failed CI job. The historical Click/Harbor tests remain separate.

## External repository acceptance

On 24 December 2026, the installed CLI audited the following actual public repositories using Workee's disposable GitHub URL ingestion and team workflow. Each audit returned four specialist reports and a CTO plan; the observed checkout was clean and no repository tests, sources, build scripts or patches were executed.

| Repository and observed commit | Languages | Files | Reported findings | Generated scaffolds |
|---|---|---:|---:|---:|
| [pallets/click](https://github.com/pallets/click/tree/656c391b60c93f2cb052967f7e9c66a8d678900d) | Python, Shell | 179 | 71 | 5 |
| [sindresorhus/slugify](https://github.com/sindresorhus/slugify/tree/99b35c2b0d6ccfad2b96ba9ce6997c6365b9a4b7) | JavaScript, TypeScript | 13 | 2 | 2 |
| [spf13/cobra](https://github.com/spf13/cobra/tree/7e347144575b042e329f09a3d14110197f6d293a) | Go | 68 | 22 | 0 |

These are observed scanner results, **not** independently validated vulnerability counts or defect-repair success rates. Tests and changes are deliberately not run on remote repositories. Go has no automatic test generation. JS/TS scaffolds are export-contract tests and Workee does not execute their project-specific test runner.

Repeat with optional `--github` arguments. Branch heads may move; the script records the observed commit.

```bash
python scripts/verify_release.py \
  --github https://github.com/pallets/click \
  --github https://github.com/sindresorhus/slugify \
  --github https://github.com/spf13/cobra
```

## Product scope

- The trained Core role router is the default conversational backend. Exact documented aliases are deterministic; natural-language requests use learned routing with abstention. External services require explicit selection, even if unrelated API keys exist in the environment.
- Code edits are limited to reviewed local Python fixes and safe scaffolds; no remote code execution, arbitrary shell or unattended repository writes.
- Generated tests inspect imports, signatures, missing arguments and sample calls. A sample call with no known output is labeled smoke-only; no tautological assertion is emitted.
- Task packages are handoffs, not solved benchmarks. They mark static patch verification, unrun scaffolds or manual implementation/testing. No passing placeholder test or successful no-op solution is written. Target source and dependencies are not bundled, and environment files are templates.
- Experimental neural routing and optional provider integrations remain expressly separate from the no-key gate. The neural adapter is not required by the default install. No broad coding model or production repair accuracy is claimed.

Historical planning reports under `docs/reports/` document earlier intentions and experiments; use this document, the README and current command help to understand release scope.
