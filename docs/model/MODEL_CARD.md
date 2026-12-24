# Workee Core — local model layer

**Model purpose:** supervise routing of developer requests to Workee's real specialist agents. The model suggests which agent should act; it does not confer permission, run shell commands, synthesize evidence, or replace the scanner, test runner, patch verifier and confirmation boundary.

## Two trained artifacts and why

- **Core**: a compact, locally trained TF-IDF multiclass logistic-regression router (9,112 learned feature weights plus eight biases). No runtime dependency beyond Python. Its JSON weights are inspectable and portable; they are not a prompt or a hard-coded keyword switch.
- **Neural adapter**: an experimental supervised LoRA specialization of [HuggingFaceTB/SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct) at revision `12fd25f77366fa6b3b4b768ec3050bf629380bac`, a 135M-parameter Apache-2.0 language model. The adapter learns constrained role-label predictions; it does **not** turn this base into a production code-generating foundation LLM. Upstream pretraining remains upstream; the base weights are not included in this repo. A separately trained classifier is the recommended low-resource route. Neural model performance is reported separately below and in the adapter metrics file.

A general coding foundation model trained from scratch would require a much larger licensed corpus and substantial accelerator compute. Workee's current design builds the specialized routing foundation and retains deterministic engineering agents and optional configured code-reasoning providers for actual implementation. Claims about broad code generation, autonomous repair quality or individual agent fine-tuning require dedicated benchmarks not supplied here.

## Specialist supervision

| Route | Specialist | Bounded tool proposal |
|---|---|---|
| architecture | Architect Agent | Explain/local project inventory |
| quality | Security & Quality Agent | Read-only static quality check |
| tests | Test Engineer Agent | Test generation preview, no writes or execution |
| gaps | Product & Gap Agent | Gap and feature analysis |
| audience | Product & Gap Agent | Simulated persona analysis |
| team | AI CTO + specialist team | Multi-agent audit |
| improve | AI CTO | Read-only improvement plan |
| other | None | Abstain |

For remote repository targets, local-only specialist requests use the read-only team report. Mutation can only be proposed by the explicit `apply improvement <plan-id>` command and still goes through the existing exact-plan user-review gate. The routing models cannot produce arbitrary tool calls or determine an execution entitlement. The local providers return actual tool output rather than inventing results. They do not synthesize general natural-language coding answers; use the existing configured model providers for that when appropriate.

## Dataset and methodology

The checked-in data partitions contain **176 training, 40 validation, and 56 held-out test** examples (272 total; eight labels, balanced per split). Entries were authored specifically from the Workee agent roles, public README/CLI documentation, and safety responsibilities with varied phrasing, including a small number of romanized Hinglish examples. No private account data, credentials, customer repositories, broad web scraping, or copied third-party code corpus is included. Each row has a unique ID, text, role, single-token label, and provenance field. Exact duplicates across partitions are rejected. Dataset SHA-256 and shipped textual artifact comparison use canonical LF bytes so Windows CRLF checkouts do not change provenance; Git attributes retain LF for model text and preserve binary weights verbatim. These are authored held-out examples, not independent real-world user traffic.

Core vocabulary and IDF are fitted **only on training examples**; seeded SGD optimizes multiclass cross-entropy with L2 regularization. The acceptance threshold is selected from the validation split to achieve at least 90% accepted precision and zero out-of-scope action proposals, then frozen before test evaluation. Stop/other is always abstaining. Confidence is a model score, not a calibrated guarantee or authority.

### Core evaluation

| Metric | Validation (40) | Held-out test (56) |
|---|---:|---:|
| Top-1 accuracy | 37/40 (92.5%) | 50/56 (89.3%) |
| Accepted read-only route precision | 30/30 (100%) | 43/43 (100%) |
| Relevant (non-other) coverage | 30/35 (85.7%) | 43/49 (87.8%) |
| Out-of-scope action proposals | 0 | 0 |

Held-out macro F1: 0.8915. Training loss decreased from 2.005709 to 0.032067 over 85 epochs, seed 42. Full confusion matrices, threshold 0.6 and data SHA-256 are bundled in `src/task_factory/model/artifacts/core.json`. Very small sample sizes and authored data mean 100% accepted precision is **not proof of perfect routing in production**. Independent user query evaluation, multilingual and adversarial cases, and role-specific downstream task-success measurement remain future work.

### Neural adapter evaluation

A real CPU-only learning run was completed using PyTorch 2.7.1 CPU, Transformers 4.51.3 and PEFT 0.15.2. The frozen 134,975,808-parameter model received 460,800 trainable LoRA parameters (rank 8 on attention query/value projections), supervised on the same 176 role examples using constrained next-token cross-entropy. Four epochs, batch size 8, seed 42, BF16 base, and 0.002 learning rate took 283.53 seconds. The best validation checkpoint and abstention threshold 0.9 were selected before evaluating the held-out set.

| Metric | Original pretrained base | Fine-tuned Workee adapter |
|---|---:|---:|
| Validation top-1 (40) | 3/40 (7.5%) | 31/40 (77.5%) |
| Held-out top-1 (56) | 8/56 (14.3%) | 52/56 (92.9%) |
| Accepted test routes | 1 | 36 |
| Accepted test route precision | 0/1 | 36/36 (100%) |
| Out-of-scope action proposals on test set | 0 | 0 |

Training cross-entropy decreased from 2.157512 to 0.210937. Validation precision at threshold 0.9 was 21/22 (95.5%). The neural adapter correctly classifies more test examples than the compact Core classifier on this small benchmark, but uses a stricter threshold and accepts fewer: 36/49 relevant test requests, vs Core's 43/49. This is why the no-dependency Core is the recommended first deployment. The neural adapter is an experimental specialization: it is neither pretrained from scratch nor a model trained to generate or fix arbitrary source code. Both artifacts have the same important data-generalization limitations.

The adapter is approximately 1.8 MiB, exported in safetensors format. The packaged adapter checksum and pinned base checksum are verified before local inference. Full per-role confusion matrices, selected validation threshold and epoch results are in `src/task_factory/model/artifacts/neural/metrics.json`. No upstream model weights, personal data, or paid model service are included.

## Usage

```bash
workee model report
workee model route "Run all the specialist agents on this repository"
workee model evaluate
workee cto . --provider workee-core
workee chat --provider workee-core --prompt "Find bugs and security issues in the source"
```

To reproduce training using the built-in dataset (no downloads or extra Python dependencies):

```bash
workee model train --output workee-core-retrained.json
workee model evaluate --artifact workee-core-retrained.json
```

Optional `WORKEE_CORE_MODEL` points at a separately saved, validated JSON artifact. It is never executed as code. A custom JSON artifact is still constrained to fixed read-only tool mapping.

### Experimental local neural training

Use Python 3.12 and a trusted local base directory containing safetensors. The CPU-only model training is reproducible without a cloud inference endpoint; install the optional requirements explicitly. On Linux CPU use the official PyTorch CPU wheel index first and then optional packages. The existing Workee install does not download torch or a model.

```bash
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install transformers==4.51.3 peft==0.15.2 'safetensors>=0.5,<0.6'
# Once: download the public Apache-2.0 base to a local directory using the pinned revision.
python -c "from huggingface_hub import snapshot_download; snapshot_download('HuggingFaceTB/SmolLM2-135M-Instruct', revision='12fd25f77366fa6b3b4b768ec3050bf629380bac', local_dir='workee-base', allow_patterns=['*.json','*.txt','model.safetensors','README.md'], token=False)"
python scripts/model/train_neural.py --base workee-base --output workee-adapter --epochs 4 --batch-size 8 --threads 6
workee model neural-report
workee model neural-route "Run the whole specialist team" --base workee-base
workee model neural-evaluate --base workee-base
workee cto . --provider workee-neural --model workee-base
```

Use `--bf16` only with appropriate CPU support. The trainer never downloads models or uses hosted training. During inference the neural classifier scores eight known single-token labels, chooses an eligible read-only route or abstains, and does not generate arbitrary tokens into tool calls. `WORKEE_NEURAL_ADAPTER` can point at a separate trained adapter directory. An explicit base directory is required, with safetensors and no remote code; no silent provider fallback occurs.

## Governance and next steps

The learned router and experimental adapter are intended as **the first specialized model layer**, not replacements for task-level evaluation. Expand using permitted, consented labeled repository tasks; keep independent assignment/repository-disjoint evaluation; test real quality findings, test correctness, code patches and rollback behavior per agent. For a future general code model, select a suitable licensed code base, curate substantially larger instruction/evidence/correction data, train on dedicated compute, and evaluate on independent code repair and security benchmarks before deployment.

## Release verification

The actual saved adapter was loaded with network inference and downloads disabled and re-evaluated against the held-out partition: 52/56 correct, 36/36 accepted correct, macro F1 0.9277, zero out-of-scope action proposals. A local neural-provider CLI smoke request successfully invoked the real four-specialist team and CTO coordinator. Core model retraining reproduced the artifact bytes exactly, all 12 dedicated Core tests passed, and Workee's full suite ran with the pinned legacy fixture: **621 passed, 3 skipped, 0 failed**. Focused CI-style tests: 134 passed. Ruff and Mypy (116 source files) passed. The built wheel contained byte-identical Core weights, neural adapter, evaluation metadata and held-out dataset. The model base is not bundled or required by the default installation.
