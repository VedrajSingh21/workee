# G4 Live Linux Docker Certification — Portable Handoff Guide

**Authoritative Certification Status:** `NOT_VERIFIED` *(must be executed on a Linux host or Linux CI runner with Linux Docker Engine)*

This runbook provides the exact, copy-pasteable commands for an independent Linux operator or Linux CI runner to execute live G4 Docker runtime certification and collect sanitized public reports without exposing private traces.

> For detailed security invariants and check internals, see [G4_LINUX_DOCKER_CERTIFICATION.md](G4_LINUX_DOCKER_CERTIFICATION.md).
> For GitHub-hosted Ubuntu CI execution, trigger `.github/workflows/g4-linux-certification.yml` manually via **Actions -> G4 Live Linux Docker Certification -> Run workflow** (`workflow_dispatch`).

---

## 1. Prerequisites

- **Host OS:** Native Linux host (`x86_64` or `arm64`) or Linux CI runner with kernel namespaces and cgroups enabled (WSL2 Linux distro on Windows with Linux Docker Engine also qualifies; plain Windows/macOS does not).
- **Python:** Python `>= 3.12` (required by [pyproject.toml](../pyproject.toml)).
- **Git:** Git `>= 2.30` on `PATH`.
- **Docker Engine:**
  - `docker` CLI installed on `PATH`.
  - Running Docker daemon accessible to the executing user (`docker info` succeeds without error).
  - Daemon running Linux containers: `docker info --format '{{.OSType}}'` **must** print `linux`.
  - Non-root container user `65534:65534` (`nobody`) must be permitted to run with `--network=none`, `--read-only`, `--tmpfs /tmp:rw,noexec,nosuid,nodev,size=256m`, and bind mounts (`/workspace:rw`, `/verifier_tests:ro`).
- **No LLM API Key Needed:** Certification uses a local deterministic fixture (`MockBlindSolver`); no `GEMINI_API_KEY` or external LLM calls are made.

---

## 2. Repository Setup & Installation

```bash
git clone https://github.com/VedrajSingh21/coding-task-factory.git
cd coding-task-factory

python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"

repomind --version
```

---

## 3. Exact Intake, Preflight & Live Certification Commands

Every flag below is verified against `repomind`, [preflight_g4_linux.sh](../scripts/preflight_g4_linux.sh), [build_g4_image.py](../scripts/build_g4_image.py), and [certify_g4_docker.py](../scripts/certify_g4_docker.py). Mutable image tags are never accepted as a substitute for `sha256:...` digests.

```bash
set -euo pipefail

# 1. Create the pinned Click baseline intake checkout
repomind intake --repo click --commit 934813e4d421071a1b3db3973c02fe2721359a6e

# 2. Pull the Python base image and capture its immutable sha256 digest
docker pull python:3.12-slim
REPO_DIGEST=$(docker image inspect python:3.12-slim --format '{{index .RepoDigests 0}}')
BASE_IMAGE_DIGEST=$(printf '%s\n' "$REPO_DIGEST" | sed 's/^[^@]*@//')
test -n "$BASE_IMAGE_DIGEST"
export BASE_IMAGE_DIGEST

# 3. Run the strict Linux preflight check (requires Linux OS, Python >= 3.12, Linux Docker, intake, and sha256 digest)
bash scripts/preflight_g4_linux.sh \
  --python-bin "$(command -v python)" \
  --intake-dir workspace/intake/click \
  --require-digest \
  --base-image-digest "$BASE_IMAGE_DIGEST"

# 4. Build the scrubbed G4 image and run all 11 live Docker certification checks
python scripts/certify_g4_docker.py \
  --workspace workspace \
  --intake-dir workspace/intake/click \
  --build-image \
  --base-image-digest "$BASE_IMAGE_DIGEST" \
  --provenance-path workspace/validation/g4_image_provenance.json
```

### Optional: Re-certify an Existing Built Image by Digest & Provenance

If the image was already built with `scripts/build_g4_image.py`, capture its `image_id` digest (`sha256:...`) and certify against both provenance and expected digest:

```bash
TASK_FACTORY_G4_IMAGE_DIGEST=$(docker image inspect coding-task-factory-g4-base:click-934813e4 --format '{{.Id}}')
test -n "$TASK_FACTORY_G4_IMAGE_DIGEST"
export TASK_FACTORY_G4_IMAGE_DIGEST

bash scripts/preflight_g4_linux.sh \
  --python-bin "$(command -v python)" \
  --intake-dir workspace/intake/click \
  --require-digest \
  --expected-image-digest "$TASK_FACTORY_G4_IMAGE_DIGEST" \
  --provenance-path workspace/validation/g4_image_provenance.json

repomind certify-g4 \
  --intake-dir workspace/intake/click \
  --provenance-path workspace/validation/g4_image_provenance.json \
  --expected-image-digest "$TASK_FACTORY_G4_IMAGE_DIGEST"
```

---

## 4. Expected Output & Success Criteria

Certification is **valid and authoritative** only when **all** of the following hold:

- Process exit code is **`0`** (`1` = check `FAIL`, `2` = environment `BLOCKED`).
- Output and JSON report contain:
  - `"status": "PASS"`
  - `"execution_mode": "LIVE_DOCKER"`
  - `"live_certification_verified": true`
- All **11** required checks report `"PASS"`:
  1. `docker_cli_available`
  2. `docker_daemon_linux`
  3. `image_provenance_and_digest`
  4. `git_scrub`
  5. `container_uid_65534`
  6. `mount_permissions`
  7. `verifier_tests_readonly`
  8. `network_isolation`
  9. `phase2a_phase2b_separation`
  10. `timeout_forced_cleanup`
  11. `live_execution_authenticity`
- Both `base_image_digest` and `image_digest` match `^sha256:[0-9a-fA-F]{64}$` and agree with `workspace/validation/g4_image_provenance.json`.

Sample passing terminal summary:

```text
G4 LINUX DOCKER CERTIFICATION: PASS
  Run ID:             g4cert_<timestamp>_<hex>
  Execution Mode:     LIVE_DOCKER
  Live Certified:     True
  Public JSON:        workspace/validation/g4_certification/g4cert_<timestamp>_<hex>/g4_certification_report.json
  Summary Markdown:   workspace/validation/g4_certification/g4cert_<timestamp>_<hex>/g4_certification_summary.md
  Private Trace JSON: workspace/validation/private/g4_certification/g4cert_<timestamp>_<hex>/g4_private.json
```

---

## 5. Retrieving Public Reports Without Exposing Private Diagnostics

The harness strictly isolates sanitized public reports from private diagnostics:

- **Public artifacts (safe to share / upload to CI):**
  - `workspace/validation/g4_certification/<cert_run_id>/g4_certification_report.json`
  - `workspace/validation/g4_certification/<cert_run_id>/g4_certification_summary.md`
- **Private traces (DO NOT upload or share publicly):**
  - `workspace/validation/private/g4_certification/<cert_run_id>/g4_private.json`

To export only the latest public report pair into a clean handoff directory (`./g4_public_handoff/`):

```bash
LATEST_PUBLIC_DIR=$(ls -1dt workspace/validation/g4_certification/g4cert_* | head -n 1)
mkdir -p g4_public_handoff
cp "$LATEST_PUBLIC_DIR/g4_certification_report.json" \
   "$LATEST_PUBLIC_DIR/g4_certification_summary.md" \
   g4_public_handoff/
ls -la g4_public_handoff/
```

Quick verification on the collected JSON (never touches `private/`):

```bash
python -c '
import json, pathlib
p = pathlib.Path("g4_public_handoff/g4_certification_report.json")
r = json.loads(p.read_text())
assert r["status"] == "PASS"
assert r["execution_mode"] == "LIVE_DOCKER"
assert r["live_certification_verified"] is True
assert all(c["status"] == "PASS" for c in r["checks"])
print("Verified public report:", r["cert_run_id"], r["image_digest"])
'
```

---

## 6. Troubleshooting

| Failure Check / Symptom | Cause | Resolution |
|---|---|---|
| `docker_cli` / `docker_cli_available` (`BLOCKED`) | `docker` missing from `PATH` | Install Docker Engine on Linux and verify `command -v docker`. |
| `docker_daemon` / Permission denied on `/var/run/docker.sock` | Daemon stopped or user lacks socket permission | Run `sudo systemctl start docker`, add user via `sudo usermod -aG docker "$USER"`, re-login, and re-run `docker info`. |
| `docker_ostype` / `docker_daemon_linux` (`BLOCKED`) | Daemon reports `OSType != linux` (e.g. Windows containers) | Switch Docker to Linux mode or move execution to a native Linux Docker host. |
| `image_digest` (`Refusing mutable image tag`) or `image_provenance_and_digest` (`FAIL`) | Passed a tag (`python:3.12-slim`) instead of `sha256:...`, missing intake, or stale `g4_image_provenance.json` | Re-run `repomind intake --repo click --commit 934813e4d421071a1b3db3973c02fe2721359a6e`, re-extract `$BASE_IMAGE_DIGEST`, and run with `--build-image --base-image-digest "$BASE_IMAGE_DIGEST"`. |
| `mount_permissions` / `container_uid_65534` (`FAIL`) | Temporary bind-mount directories are unreadable/unwritable for container UID `65534:65534`, or restrictive `umask`/ACL/SELinux policy | Run in a standard Linux filesystem directory (avoid `noexec`/root-only mounts or restricted FUSE shares) and check host directory permissions (`chmod 0755`/`0777` handling on temp dirs). |
| `verifier_tests_readonly` (`FAIL`) | Container UID `65534` succeeded in writing to `/verifier_tests` | Inspect Docker mount driver / privilege escalation flags (`--privileged` must never be set; bind mount must enforce `:ro`). |
| `timeout_forced_cleanup` (`FAIL`) | Timed-out sleep container remained listed in `docker ps -a` after `docker rm -f` | Inspect `docker ps -a` and daemon logs (`journalctl -u docker`); restart unhealthy Docker daemon before certifying. |
