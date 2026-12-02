"""
Deterministic CLI wrapper for building the dedicated G4 Blind Solver Docker image.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    from task_factory.registry import get_approved_repository
    from task_factory.validation.blind_sandbox import DEFAULT_G4_IMAGE_REF
    from task_factory.validation.g4_image import DIGEST_RE, build_g4_image
except ModuleNotFoundError:  # pragma: no cover - clean uninstalled checkout fallback
    _src = Path(__file__).resolve().parent.parent / "src"
    if str(_src) not in sys.path:
        sys.path.insert(0, str(_src))
    from task_factory.registry import get_approved_repository
    from task_factory.validation.blind_sandbox import DEFAULT_G4_IMAGE_REF
    from task_factory.validation.g4_image import DIGEST_RE, build_g4_image

__all__ = ["DIGEST_RE", "build_g4_image", "main"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Build scrubbed digest-pinned G4 Docker base image.")
    parser.add_argument("--repo", default="click", help="Approved repository ID")
    parser.add_argument("--intake-dir", default="workspace/intake/click", help="Path to pinned repo intake")
    parser.add_argument("--base-commit", default="934813e4d421071a1b3db3973c02fe2721359a6e", help="Pinned commit SHA")
    parser.add_argument("--base-image-digest", required=True, help="Pinned python image digest (sha256:...)")
    parser.add_argument("--tag", default=DEFAULT_G4_IMAGE_REF, help="Target image tag")
    parser.add_argument("--provenance-out", default="workspace/validation/g4_image_provenance.json", help="Provenance JSON output")
    args = parser.parse_args()

    get_approved_repository(args.repo)
    manifest = build_g4_image(
        intake_dir=Path(args.intake_dir).resolve(),
        base_commit=args.base_commit,
        base_image_digest=args.base_image_digest,
        image_tag=args.tag,
        provenance_output=Path(args.provenance_out).resolve(),
    )
    print(json.dumps(manifest, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
