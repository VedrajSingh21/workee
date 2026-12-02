#!/usr/bin/env bash
# Portable preflight check for G4 Live Linux Docker Certification.
# Verifies Linux host OS, Python >= 3.12, Docker CLI & Linux daemon,
# required repository/intake paths, and strict sha256 image digests.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
INTAKE_DIR=""
DOCKERFILE_PATH=""
PYTHON_BIN="${PYTHON_BIN:-python3}"
DOCKER_BIN="${DOCKER_BIN:-docker}"
UNAME_BIN="${UNAME_BIN:-uname}"
BASE_IMAGE_DIGEST_VAL="${BASE_IMAGE_DIGEST:-}"
BASE_IMAGE_DIGEST_SET=0
EXPECTED_IMAGE_DIGEST_VAL="${TASK_FACTORY_G4_IMAGE_DIGEST:-}"
EXPECTED_IMAGE_DIGEST_SET=0
PROVENANCE_PATH=""
REQUIRE_DIGEST=0
SKIP_INTAKE_CHECK=0

SHA256_RE='^sha256:[0-9a-fA-F]{64}$'

usage() {
  cat <<'EOF'
Usage: scripts/preflight_g4_linux.sh [OPTIONS]

Verify host prerequisites before executing live G4 Linux Docker certification.

Options:
  --repo-root <dir>               Repository root (default: parent of scripts/)
  --intake-dir <dir>              Click intake checkout (default: <repo-root>/workspace/intake/click)
  --dockerfile <path>             Approved G4 Dockerfile (default: <repo-root>/docker/g4/Dockerfile.g4)
  --python-bin <bin>              Python executable to validate (default: python3)
  --docker-bin <bin>              Docker CLI executable to validate (default: docker)
  --base-image-digest <sha256>    Pinned python:3.12-slim digest (defaults to $BASE_IMAGE_DIGEST)
  --expected-image-digest <sha256>
                                  Pinned built G4 image digest (defaults to $TASK_FACTORY_G4_IMAGE_DIGEST)
  --provenance-path <path>        Path to g4_image_provenance.json to validate
  --require-digest                Fail if no pinned sha256 digest or valid provenance is supplied
  --skip-intake-check             Skip checking workspace/intake/click (for pre-intake host checks)
  -h, --help                      Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo-root)
      [[ $# -ge 2 ]] || { echo "[ERROR] --repo-root requires a value" >&2; exit 2; }
      REPO_ROOT="$2"
      shift 2
      ;;
    --intake-dir)
      [[ $# -ge 2 ]] || { echo "[ERROR] --intake-dir requires a value" >&2; exit 2; }
      INTAKE_DIR="$2"
      shift 2
      ;;
    --dockerfile)
      [[ $# -ge 2 ]] || { echo "[ERROR] --dockerfile requires a value" >&2; exit 2; }
      DOCKERFILE_PATH="$2"
      shift 2
      ;;
    --python-bin)
      [[ $# -ge 2 ]] || { echo "[ERROR] --python-bin requires a value" >&2; exit 2; }
      PYTHON_BIN="$2"
      shift 2
      ;;
    --docker-bin)
      [[ $# -ge 2 ]] || { echo "[ERROR] --docker-bin requires a value" >&2; exit 2; }
      DOCKER_BIN="$2"
      shift 2
      ;;
    --base-image-digest)
      [[ $# -ge 2 ]] || { echo "[ERROR] --base-image-digest requires a value" >&2; exit 2; }
      BASE_IMAGE_DIGEST_VAL="$2"
      BASE_IMAGE_DIGEST_SET=1
      shift 2
      ;;
    --expected-image-digest)
      [[ $# -ge 2 ]] || { echo "[ERROR] --expected-image-digest requires a value" >&2; exit 2; }
      EXPECTED_IMAGE_DIGEST_VAL="$2"
      EXPECTED_IMAGE_DIGEST_SET=1
      shift 2
      ;;
    --provenance-path)
      [[ $# -ge 2 ]] || { echo "[ERROR] --provenance-path requires a value" >&2; exit 2; }
      PROVENANCE_PATH="$2"
      shift 2
      ;;
    --require-digest)
      REQUIRE_DIGEST=1
      shift
      ;;
    --skip-intake-check)
      SKIP_INTAKE_CHECK=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "[ERROR] Unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

[[ -n "$INTAKE_DIR" ]] || INTAKE_DIR="${REPO_ROOT}/workspace/intake/click"
[[ -n "$DOCKERFILE_PATH" ]] || DOCKERFILE_PATH="${REPO_ROOT}/docker/g4/Dockerfile.g4"

failures=0
python_ok=0
docker_cli_ok=0
docker_daemon_ok=0

pass() {
  printf '[PASS] %s\n' "$1"
}

info() {
  printf '[INFO] %s\n' "$1"
}

fail() {
  printf '[FAIL] %s\n' "$1" >&2
  failures=$((failures + 1))
}

# 1. Linux OS check
host_os="$("$UNAME_BIN" -s 2>/dev/null || printf 'UNKNOWN')"
if [[ "$host_os" == "Linux" ]]; then
  pass "os_linux: Host OS is Linux ($("$UNAME_BIN" -m 2>/dev/null || printf 'unknown-arch'))"
else
  fail "os_linux: Host OS is '${host_os}', expected 'Linux'. Run on a native Linux Docker host or inside WSL2 Linux."
fi

# 2. Python >= 3.12 check
if command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  py_ver=""
  if py_ver="$("$PYTHON_BIN" -c 'import sys; v = sys.version_info; print(f"{v[0]}.{v[1]}.{v[2]}"); raise SystemExit(0 if v >= (3, 12) else 1)' 2>/dev/null)"; then
    python_ok=1
    pass "python_version: ${PYTHON_BIN} reported Python ${py_ver} (>= 3.12)"
  else
    fail "python_version: ${PYTHON_BIN} (${py_ver:-unknown}) does not satisfy Python >= 3.12 required by pyproject.toml. Activate a Python 3.12+ virtualenv or pass --python-bin."
  fi
else
  fail "python_version: Python executable '${PYTHON_BIN}' not found on PATH. Install Python >= 3.12 and create/activate a virtual environment."
fi

# 3. Docker CLI availability
if command -v "$DOCKER_BIN" >/dev/null 2>&1; then
  docker_cli_ok=1
  docker_ver="$("$DOCKER_BIN" --version 2>/dev/null | head -n 1 || printf 'unknown')"
  pass "docker_cli: Found ${DOCKER_BIN} (${docker_ver})"
else
  fail "docker_cli: Docker CLI '${DOCKER_BIN}' not found on PATH. Install Docker Engine on Linux before certifying."
fi

# 4. Docker daemon availability
if [[ "$docker_cli_ok" -eq 1 ]]; then
  if "$DOCKER_BIN" info >/dev/null 2>&1; then
    docker_daemon_ok=1
    pass "docker_daemon: Docker daemon is running and reachable"
  else
    fail "docker_daemon: Docker daemon is unreachable or permission denied. Start Docker ('sudo systemctl start docker') or ensure user access to Docker socket."
  fi
else
  fail "docker_daemon: Skipped because Docker CLI is unavailable."
fi

# 5. Docker daemon OSType == linux
if [[ "$docker_daemon_ok" -eq 1 ]]; then
  docker_os="$("$DOCKER_BIN" info --format '{{.OSType}}' 2>/dev/null | tr -d '\r\n' || printf '')"
  if [[ "$docker_os" == "linux" ]]; then
    pass "docker_ostype: Docker daemon OSType is 'linux'"
  else
    fail "docker_ostype: Docker daemon OSType is '${docker_os:-unknown}', expected 'linux'. Switch Docker to Linux containers or use a Linux Docker Engine host."
  fi
else
  fail "docker_ostype: Skipped because Docker daemon is unreachable."
fi

# 6. Required repository and intake paths
missing_repo_paths=()
for rel_path in "pyproject.toml" "scripts/build_g4_image.py" "scripts/certify_g4_docker.py"; do
  if [[ ! -f "${REPO_ROOT}/${rel_path}" ]]; then
    missing_repo_paths+=("${REPO_ROOT}/${rel_path}")
  fi
done
if [[ ! -f "$DOCKERFILE_PATH" ]]; then
  missing_repo_paths+=("$DOCKERFILE_PATH")
fi

if [[ ${#missing_repo_paths[@]} -eq 0 ]]; then
  pass "repo_paths: Found pyproject.toml, Dockerfile.g4, build_g4_image.py, and certify_g4_docker.py"
else
  fail "repo_paths: Missing required repository file(s): ${missing_repo_paths[*]}"
fi

if [[ "$SKIP_INTAKE_CHECK" -eq 1 ]]; then
  info "intake_path: Skipped via --skip-intake-check"
else
  if [[ -d "$INTAKE_DIR" ]] && { [[ -f "${INTAKE_DIR}/pyproject.toml" ]] || [[ -d "${INTAKE_DIR}/.git" ]]; }; then
    pass "intake_path: Found pinned Click intake directory at ${INTAKE_DIR}"
  else
    fail "intake_path: Click intake directory missing or incomplete at '${INTAKE_DIR}'. Run: repomind intake --repo click --commit 934813e4d421071a1b3db3973c02fe2721359a6e"
  fi
fi

# 7. Image digest availability and strict anti-mutable-tag validation
digest_sources_valid=0

validate_digest() {
  local label="$1"
  local value="$2"
  if [[ "$value" =~ $SHA256_RE ]]; then
    digest_sources_valid=$((digest_sources_valid + 1))
    pass "image_digest (${label}): Verified pinned digest ${value}"
  else
    fail "image_digest (${label}): Refusing mutable image tag or invalid digest '${value}'. Must match sha256:<64hex>. Extract with: docker pull python:3.12-slim && docker image inspect python:3.12-slim --format '{{index .RepoDigests 0}}' | sed 's/^[^@]*@//'"
  fi
}

if [[ "$BASE_IMAGE_DIGEST_SET" -eq 1 || -n "$BASE_IMAGE_DIGEST_VAL" ]]; then
  validate_digest "base-image-digest" "$BASE_IMAGE_DIGEST_VAL"
fi

if [[ "$EXPECTED_IMAGE_DIGEST_SET" -eq 1 || -n "$EXPECTED_IMAGE_DIGEST_VAL" ]]; then
  validate_digest "expected-image-digest" "$EXPECTED_IMAGE_DIGEST_VAL"
fi

if [[ -n "$PROVENANCE_PATH" ]]; then
  if [[ ! -f "$PROVENANCE_PATH" ]]; then
    fail "image_digest (provenance): Provenance manifest not found at '${PROVENANCE_PATH}'."
  elif [[ "$python_ok" -ne 1 ]]; then
    fail "image_digest (provenance): Cannot parse provenance JSON '${PROVENANCE_PATH}' because Python >= 3.12 check failed."
  else
    prov_check_out=""
    if prov_check_out="$("$PYTHON_BIN" - "$PROVENANCE_PATH" "$EXPECTED_IMAGE_DIGEST_VAL" "$BASE_IMAGE_DIGEST_VAL" <<'PY'
import json
import re
import sys

prov_path = sys.argv[1]
expected = sys.argv[2]
expected_base = sys.argv[3]
sha_re = re.compile(r"^sha256:[0-9a-fA-F]{64}$")

with open(prov_path, "r", encoding="utf-8") as fh:
    data = json.load(fh)

base_digest = str(data.get("base_image_digest") or "")
image_id = str(data.get("image_id") or "")
if not sha_re.match(base_digest):
    print(f"Invalid provenance base_image_digest: {base_digest!r}")
    raise SystemExit(1)
if not sha_re.match(image_id):
    print(f"Invalid provenance image_id: {image_id!r}")
    raise SystemExit(1)
if expected and expected != image_id:
    print(f"Provenance image_id {image_id} mismatches expected digest {expected}")
    raise SystemExit(1)
if expected_base and expected_base != base_digest:
    print(f"Provenance base_image_digest {base_digest} mismatches base digest {expected_base}")
    raise SystemExit(1)
print(f"base={base_digest} image_id={image_id}")
PY
)"; then
      digest_sources_valid=$((digest_sources_valid + 1))
      pass "image_digest (provenance): ${prov_check_out}"
    else
      fail "image_digest (provenance): ${prov_check_out:-Failed to validate provenance manifest}"
    fi
  fi
fi

if [[ "$REQUIRE_DIGEST" -eq 1 && "$digest_sources_valid" -eq 0 && "$BASE_IMAGE_DIGEST_SET" -eq 0 && "$EXPECTED_IMAGE_DIGEST_SET" -eq 0 && -z "$BASE_IMAGE_DIGEST_VAL" && -z "$EXPECTED_IMAGE_DIGEST_VAL" && -z "$PROVENANCE_PATH" ]]; then
  fail "image_digest: --require-digest specified, but no pinned digest provided. Pull base image and set BASE_IMAGE_DIGEST: docker pull python:3.12-slim && BASE_IMAGE_DIGEST=\$(docker image inspect python:3.12-slim --format '{{index .RepoDigests 0}}' | sed 's/^[^@]*@//')"
elif [[ "$REQUIRE_DIGEST" -eq 0 && "$BASE_IMAGE_DIGEST_SET" -eq 0 && "$EXPECTED_IMAGE_DIGEST_SET" -eq 0 && -z "$BASE_IMAGE_DIGEST_VAL" && -z "$EXPECTED_IMAGE_DIGEST_VAL" && -z "$PROVENANCE_PATH" ]]; then
  info "image_digest: No digest supplied yet (pass --require-digest --base-image-digest \"\$BASE_IMAGE_DIGEST\" after pulling python:3.12-slim)."
fi

if [[ "$failures" -gt 0 ]]; then
  printf '\nG4 LINUX PREFLIGHT FAILED (%d failure(s)). Live certification cannot run yet.\n' "$failures" >&2
  exit 1
fi

printf '\nG4 LINUX PREFLIGHT PASSED. Environment is ready for scripts/certify_g4_docker.py.\n'
exit 0
