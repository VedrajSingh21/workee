"""
Deterministic builder for the dedicated G4 Blind Solver Docker image (P1-2, P2-1).

Invariants:
- Exports `base_commit` exclusively via SafeArchiveExtractor (zero `.git` metadata).
- Requires an explicit sha256 base-image digest (`base_image_digest = "sha256:..."`).
- Records image ID and build recipe SHA-256 digest to a provenance manifest JSON.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from .blind_patch import SafeArchiveExtractor
from .blind_sandbox import DEFAULT_G4_IMAGE_REF

DIGEST_RE = re.compile(r"^sha256:[0-9a-fA-F]{64}$")


def build_g4_image(
    *,
    intake_dir: Path,
    base_commit: str,
    base_image_digest: str,
    image_tag: str = DEFAULT_G4_IMAGE_REF,
    dockerfile_path: Path = Path("docker/g4/Dockerfile.g4"),
    provenance_output: Optional[Path] = None,
    subproc_run: Optional[Callable[..., subprocess.CompletedProcess[str]]] = None,
) -> Dict[str, Any]:
    """Stages scrubbed archive context, enforces digest pinning, and invokes `docker build`."""
    runner = subproc_run or subprocess.run
    if not DIGEST_RE.match(base_image_digest.strip()):
        raise ValueError(
            f"base_image_digest must match 'sha256:<64 hex>', got {base_image_digest!r}"
        )
    if not dockerfile_path.is_file():
        raise FileNotFoundError(f"G4 Dockerfile not found: {dockerfile_path}")

    with tempfile.TemporaryDirectory(prefix="g4_docker_ctx_") as ctx_tmp:
        ctx_root = Path(ctx_tmp)
        repo_scrubbed = ctx_root / "repo_scrubbed"
        SafeArchiveExtractor.extract_clean_commit(
            intake_dir=intake_dir,
            base_commit=base_commit,
            dest_dir=repo_scrubbed,
        )
        df_copy = ctx_root / "Dockerfile.g4"
        df_bytes = dockerfile_path.read_bytes()
        df_copy.write_bytes(df_bytes)

        recipe_hash = hashlib.sha256(df_bytes).hexdigest()
        cmd = [
            "docker",
            "build",
            "--no-cache",
            "--build-arg",
            "BASE_IMAGE=python",
            "--build-arg",
            f"BASE_IMAGE_DIGEST={base_image_digest.strip()}",
            "-f",
            str(df_copy),
            "-t",
            image_tag,
            str(ctx_root),
        ]
        proc = runner(cmd, capture_output=True, text=True, check=False, shell=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"docker build failed (exit={proc.returncode}):\n{proc.stderr or proc.stdout}"
            )

        insp = runner(
            ["docker", "image", "inspect", image_tag, "--format", "{{.Id}}"],
            capture_output=True,
            text=True,
            check=True,
            shell=False,
        )
        image_id = insp.stdout.strip()
        manifest: Dict[str, Any] = {
            "image_tag": image_tag,
            "image_id": image_id,
            "base_image_digest": base_image_digest.strip(),
            "base_commit": base_commit,
            "dockerfile_sha256": recipe_hash,
        }
        if provenance_output is not None:
            provenance_output.parent.mkdir(parents=True, exist_ok=True)
            provenance_output.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest
