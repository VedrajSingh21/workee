# G4 Blind Solver — Linux Docker Certification Guide

This document defines the exact workflow for performing authoritative **Linux Docker runtime certification** of the G4 Blind Solver validation gate.

> **Quick Execution Handoff:** For a concise step-by-step Linux/CI runbook with automated preflight (`scripts/preflight_g4_linux.sh`), see [G4_LINUX_CERTIFICATION_HANDOFF.md](G4_LINUX_CERTIFICATION_HANDOFF.md).

---

## 1. Offline Verification vs. Live Linux Docker Certification

| Verification Tier | Purpose | What It Verifies | Can Authorize G4 `PASS` / Certification? |
|---|---|---|---|
| **Offline Verification** (`pytest tests/unit/validation/test_validation_g4_blind_solver.py`, `test_g4_certification.py`) | Rapid development & security regression testing without Docker or live Gemini API | P0/P1 contracts, archive/patch validation, RPC containment, `os._exit(0)` nodeid checks, redaction, mocked Docker failure paths | **No** (`execution_mode = "MOCKED_TEST"`, `live_certification_verified = false`) |
| **Live Linux Docker Certification** (`scripts/certify_g4_docker.py` / `repomind certify-g4`) | Authoritative host runtime proof before live benchmark runs | Real `docker build` from `docker/g4/Dockerfile.g4`, pinned base & image `sha256` digests, `/repo/.git` absence, live `UID 65534:65534` mounts, kernel `EROFS` on `/verifier_tests:ro`, `--network=none` drop, separate Phase 2A/2B containers, timeout `docker rm -f` cleanup | **Yes** — only when `execution_mode == "LIVE_DOCKER"`, `live_certification_verified == true`, and **all 11 required checks** equal `PASS` |

---

## 2. Required Linux / Docker Environment

- **Host OS:** Linux host (x86_64/arm64) with kernel namespace & cgroup v1/v2 support.
- **Docker Engine:** Running Docker daemon reporting `docker info --format '{{.OSType}}'` -> `linux`.
- **Python Environment:** Python `>= 3.12` virtual environment with project installed (`pip install -e .`).
- **Pinned Click Intake:** Local baseline checkout at commit `934813e4d421071a1b3db3973c02fe2721359a6e` (`repomind intake --repo click`).
- **No `GEMINI_API_KEY` Required for Container Certification:** Certification uses an isolated temporary mini-Click canary fixture with `MockBlindSolver` and makes zero external LLM calls.

---

## 3. Image Build & Digest Capture

### Step 3.1 — Ensure Click Intake Exists and Pin Base Image Digest
Prepare the pinned Click baseline checkout (`934813e4d421071a1b3db3973c02fe2721359a6e`), pull `python:3.12-slim`, and verify a non-empty `sha256` digest with strict bash error checking so failed pulls or inspects cannot leave an empty variable:

```bash
set -euo pipefail
repomind intake --repo click
docker pull python:3.12-slim
REPO_DIGEST=$(docker image inspect python:3.12-slim --format '{{index .RepoDigests 0}}')
BASE_IMAGE_DIGEST=$(printf '%s\n' "$REPO_DIGEST" | sed 's/^[^@]*@//')
test -n "$BASE_IMAGE_DIGEST"
export BASE_IMAGE_DIGEST
```

### Step 3.2 — Build Dedicated G4 Image & Provenance Manifest
Build exclusively via [build_g4_image.py](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Innodata%20hackthon/scripts/build_g4_image.py) using [Dockerfile.g4](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Innodata%20hackthon/docker/g4/Dockerfile.g4):

```bash
python scripts/build_g4_image.py \
  --repo click \
  --intake-dir workspace/intake/click \
  --base-commit 934813e4d421071a1b3db3973c02fe2721359a6e \
  --base-image-digest "$BASE_IMAGE_DIGEST" \
  --tag coding-task-factory-g4-base:click-934813e4 \
  --provenance-out workspace/validation/g4_image_provenance.json
```

Capture and inspect the built image digest:

```bash
TASK_FACTORY_G4_IMAGE_DIGEST=$(docker image inspect coding-task-factory-g4-base:click-934813e4 --format '{{.Id}}')
test -n "$TASK_FACTORY_G4_IMAGE_DIGEST"
export TASK_FACTORY_G4_IMAGE_DIGEST
echo "Built G4 Image Digest: $TASK_FACTORY_G4_IMAGE_DIGEST"
cat workspace/validation/g4_image_provenance.json
```

---

## 4. Executing Authoritative Certification

One-step clean build + live certification (after `repomind intake --repo click` and strict digest capture above):

```bash
python scripts/certify_g4_docker.py \
  --workspace workspace \
  --intake-dir workspace/intake/click \
  --build-image \
  --base-image-digest "$BASE_IMAGE_DIGEST"
```

Or certify an already-built image using its recorded provenance manifest & digest:

```bash
python scripts/certify_g4_docker.py \
  --workspace workspace \
  --intake-dir workspace/intake/click \
  --provenance-path workspace/validation/g4_image_provenance.json \
  --expected-image-digest "$TASK_FACTORY_G4_IMAGE_DIGEST"
```

Equivalent unified CLI command:

```bash
repomind certify-g4 \
  --provenance-path workspace/validation/g4_image_provenance.json \
  --expected-image-digest "$TASK_FACTORY_G4_IMAGE_DIGEST"
```

---

## 5. Expected Output & Exit Codes

- **Exit `0` (`PASS`):** All 11 required checks passed under `execution_mode = "LIVE_DOCKER"`, `live_certification_verified = true`.
- **Exit `1` (`FAIL`):** One or more security, provenance, digest, mount, read-only, network, separation, or cleanup checks failed (or execution was incomplete).
- **Exit `2` (`BLOCKED`):** Docker CLI or Linux Docker daemon was unavailable, or execution used mocked test doubles.

Expected successful summary output:

```text
G4 LINUX DOCKER CERTIFICATION: PASS
  Run ID:             g4cert_<timestamp>_<hex>
  Execution Mode:     LIVE_DOCKER
  Live Certified:     True
  Public JSON:        workspace/validation/g4_certification/g4cert_<...>/g4_certification_report.json
  Summary Markdown:   workspace/validation/g4_certification/g4cert_<...>/g4_certification_summary.md
  Private Trace JSON: workspace/validation/private/g4_certification/g4cert_<...>/g4_private.json
```

---

## 6. Evidence Locations (Public vs. Private)

- **Sanitized Public JSON Report:** `workspace/validation/g4_certification/<cert_run_id>/g4_certification_report.json` (contains status, timestamps, image/base digests, Docker/platform versions, redacted commands, check table, and sanitized failure diagnostics; zero API keys, private tests, reference solutions, raw patches, or host paths).
- **Sanitized Human Markdown Summary:** `workspace/validation/g4_certification/<cert_run_id>/g4_certification_summary.md`.
- **Isolated Private Diagnostics:** `workspace/validation/private/g4_certification/<cert_run_id>/g4_private.json` (kept strictly separate from public reports and historical validation evidence).

---

## 7. Troubleshooting

| Failure Check / Status | Cause | Resolution |
|---|---|---|
| `docker_cli_available` (`BLOCKED`) | `docker` binary missing on `PATH` | Install/expose Docker Engine CLI on Linux host |
| `docker_daemon_linux` (`BLOCKED`) | Daemon stopped or non-Linux (`windows` containers) | Start Linux Docker daemon (`sudo systemctl start docker`) |
| `image_provenance_and_digest` (`FAIL`) | Missing digest, tampered `Dockerfile.g4`, or rebuilt tag mismatch | Rebuild cleanly with `scripts/build_g4_image.py` + pinned `--base-image-digest` |
| `mount_permissions` (`FAIL`) | Host parent dirs not readable/writable by container UID `65534` | Check host `umask`/ACLs/SELinux `:Z` requirements |
| `verifier_tests_readonly` (`FAIL`) | `/verifier_tests` mount missing `:ro` or writable by UID `65534` | Inspect bind-mount flags; never grant `rw` to feature test dirs |
| `timeout_forced_cleanup` (`FAIL`) | Container remained in `docker ps -a` after `docker rm -f` | Verify Docker daemon health and inspect hung container state |
