# Workee

**A local-first, agentic developer-intelligence CLI.**

Workee inspects an existing project, coordinates four specialist agents, and gives developers an evidence-backed improvement plan. Review concrete changes before applying them, execute tests in a trusted local checkout, and roll back planned files if verification fails.

No account, API key, paid inference, or accelerator is required for the default workflow.

[Get started](#install) · [See the verified workflow](#the-workflow) · [Real repository audit evidence](docs/RELEASE_READINESS.md#external-repository-acceptance) · [Contribute](#contribute-to-workee)

### Why Workee?

Start with a report, not a blindly generated patch. Use Workee to understand an unfamiliar codebase, inspect a potential quality issue, prepare a reviewable test plan, or check a proposed change. For trusted local projects, bounded deterministic Python changes can be applied and tested with rollback on failure. For public GitHub URLs, the workflow remains read-only.

The executable release gate includes actual installed-wheel tests on Linux and Windows. [See what was tested, and what is still outside scope](docs/RELEASE_READINESS.md).

## Install

Python **3.12** and Git 2.40+ are the verified baseline. Workee is not published to PyPI.

**Download the tested alpha:** [Workee v0.1.0 release](https://github.com/VedrajSingh21/workee/releases/tag/v0.1.0) · [Python wheel](https://github.com/VedrajSingh21/workee/releases/download/v0.1.0/coding_task_factory-0.1.0-py3-none-any.whl). See the [isolated installation steps](docs/INSTALLATION.md#1-install-the-tested-alpha) for Windows and Linux. Release notes include the verified scope and the wheel checksum. The released wheel is an alpha snapshot; later fixes on main are available only from source until a new release is published.

**Or install from source:**

```bash
git clone https://github.com/VedrajSingh21/workee.git
cd workee
python -m pip install .
workee --version
workee config validate
```

For Windows, Linux and users who prefer not to change global Python packages, follow [Installation](docs/INSTALLATION.md).

## The workflow

Open a terminal in the project you intend to inspect (not the Workee installation folder). Start with a disposable copy or a clean Git checkout you trust. The first three commands below do not execute project code or write project files. Applying changes and running tests are separate decisions.

```bash
# Investigate a trusted local checkout without modifying source
workee scan .
workee team .
workee cto . --prompt "team audit"

# Review the exact proposed changes
workee improve .

# Apply after confirming the exact plan; run actual local pytest
workee improve . --apply --run-tests

# Public GitHub URL: report only, never executes downloaded code
workee team https://github.com/pallets/click
```

The conversational CTO (`workee` or `workee cto .`) uses the shipped Workee Core model by default. Try `scan .`, `quality .`, `team audit`, `plan improvements`, or a natural-language request. It abstains when the learned route is uncertain. The model is a role classifier, **not** a general-purpose code-generating LLM.

## Four specialists, one CTO

| Specialist | Verified default capability |
|---|---|
| Architect | Bounded repository inventory, manifests, dependencies, Python AST, structural JS/TS/Go/Rust/Java extraction |
| Security & Quality | Evidence-backed static Python, JS/TS and Go checks, with bounded Python fix candidates |
| Test Engineer | Python import, signature, negative and sample-call test scaffolds; opt-in pytest |
| Product & Gap | Detect missing engineering practices, suggest prioritized improvements, label hypothetical audience feedback as simulated |
| AI CTO (coordinator) | Combine findings, produce exact local diffs and review/apply/test/rollback bounded changes |

```text
Local checkout / public GitHub URL
                  │
             shared scan
                  │
  Architect ─ Quality ─ Test Engineer ─ Product & Gap
                  │
                AI CTO
                  │
         evidence → exact plan
                  │
          trusted local only
        review → apply → pytest
                  │
        verified result or rollback
```

The default team uses deterministic analyzers. The local learned router sends requests to those real tools. Findings are labeled by evidence status; generated tests are starting scaffolds, not comprehensive validation. Structural language inventories are not compiler type checking. Remote URL audits are read-only, not an operating system sandbox, and never execute target tests.

## Other working commands

| Command | Outcome |
|---|---|
| `workee explain .` | Evidence-backed project explanation |
| `workee quality .` | Report-only findings |
| `workee test-gen .` | Preview test scaffolds; trusted-local `--run` executes Python tests |
| `workee gaps .` / `workee audience .` | Gap report / explicitly simulated personas |
| `workee package . --output-dir ./workee_packages` | Task handoff; manual solution/test requirements or static-verified patch explicitly reported |
| `workee pr-review . --base-ref origin/main --fail-on CRITICAL` | Diff-scoped findings and CI severity gate |
| `workee model report` / `workee model evaluate` | Training provenance and held-out evaluation |

Automatic edits are limited to bounded deterministic Python fixes and missing test/README scaffolds. `--apply` requires confirmation; `--yes` explicitly approves a local noninteractive plan. Failed optional tests restore planned files unless independent edits conflict. Tests run only when the operator explicitly chooses a trusted checkout.

JS/TS export-contract test scaffolds can be written and reviewed, but Workee does not execute their project-specific runner. Other languages have no automatic test generator. Package creation does not bundle the target repository, run tests, build a container, or claim a manual solution is implemented.

## Model layer

Workee Core is a locally trained TF-IDF logistic-regression role classifier. A separately trained experimental LoRA adapter for a pinned SmolLM2 base is also available as an optional research artifact.

```bash
workee model report
workee model route "Review the code for security bugs"
workee model evaluate
```

On 56 authored held-out classification examples, Core predicted 50/56 correctly; the experimental adapter predicted 52/56. This is a small routing benchmark, not a production code-repair benchmark. Neither model is a general code-generation foundation model. See the [model card](docs/model/MODEL_CARD.md).

Optional configured providers are available for inferred semantic reasoning; the default does not auto-activate external AI from ambient credentials. Select a backend explicitly (for example, `workee cto . --provider ollama --model LOCAL_MODEL`). External APIs may incur charges and are not part of the no-key release gate.

## Release verification

The release workflow tests the actual installed wheel, including CTO routing, read-only analysis, real local patch application, generated pytest execution, failure rollback, package provenance and PR severity gates.

```bash
python -m pip install -e ".[dev]"
python -m ruff check src/task_factory tests/unit/intelligence
python -m mypy
python -m pytest -q tests/unit/intelligence tests/unit/test_agent.py tests/unit/test_agent_provider_error.py
python scripts/verify_release.py
```

Optional read-only real-repository checks: `python scripts/verify_release.py --github https://github.com/pallets/click`. See [release readiness](docs/RELEASE_READINESS.md) for scope and observed results.

The historical Click/Harbor benchmark pipeline remains available via legacy commands for existing contributors. It is not needed to use the local-first CLI. Historical planning reports under `docs/reports/` are archival, not current product claims.

## Documentation & contributing

- [Installation](docs/INSTALLATION.md) · [CLI reference](docs/CLI_REFERENCE.md) · [Agentic workflow](docs/AGENTIC_WORKFLOW.md)
- [Model card](docs/model/MODEL_CARD.md) · [Changelog](CHANGELOG.md)
- [Contribution guide](CONTRIBUTING.md) · [Support](SUPPORT.md) · [Security](SECURITY.md)
- [MIT license (Workee core)](LICENSE) · [Apache-2.0 license (neural adapter)](src/task_factory/model/artifacts/neural/LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)

## Contribute to Workee

New contributors are welcome, including people who want to test the CLI or improve documentation without writing a new analyzer.

- **Start small:** browse [open good-first issues](https://github.com/VedrajSingh21/workee/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22). Each starter issue should explain a concrete problem and how to verify it.
- **Try the CLI:** run `workee scan .`, `workee team .`, and `workee improve .` on a trusted disposable workspace. Report your OS, Python version, commit and actual sanitized output. Do not share private repository content, tokens or raw secrets.
- **Current starter tasks:** [independent macOS installation smoke check](https://github.com/VedrajSingh21/workee/issues/27). The [Python entry-point detection regression](https://github.com/VedrajSingh21/workee/issues/26) is already resolved on main; see the linked contribution for an example.
- **Submit a focused change:** follow [CONTRIBUTING.md](CONTRIBUTING.md), keep the scope small, and include real test results. Please do not claim unsupported language or model capabilities.

If you find a false positive or a confusing report, a small reproducible fixture or a clear improvement suggestion is valuable too.

