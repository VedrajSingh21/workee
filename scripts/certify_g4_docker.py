"""
Standalone CLI entrypoint for G4 Linux Docker Certification Harness.

Usage on a Linux Docker host:
  python scripts/certify_g4_docker.py --build-image --base-image-digest sha256:<digest>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    from task_factory.validation.blind_sandbox import DEFAULT_G4_IMAGE_REF
    from task_factory.validation.g4_certification import (
        CertificationStatus,
        G4CertificationHarness,
        write_certification_reports,
    )
except ModuleNotFoundError:  # pragma: no cover - clean uninstalled checkout fallback
    _src = Path(__file__).resolve().parent.parent / "src"
    if str(_src) not in sys.path:
        sys.path.insert(0, str(_src))
    from task_factory.validation.blind_sandbox import DEFAULT_G4_IMAGE_REF
    from task_factory.validation.g4_certification import (
        CertificationStatus,
        G4CertificationHarness,
        write_certification_reports,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Execute fail-closed G4 Linux Docker runtime certification.")
    parser.add_argument("--workspace", default="workspace", help="Task Factory workspace root (default: workspace)")
    parser.add_argument("--intake-dir", default=None, help="Intake Click repo path (default: workspace/intake/click)")
    parser.add_argument("--dockerfile", default="docker/g4/Dockerfile.g4", help="Approved G4 Dockerfile path")
    parser.add_argument("--image-ref", default=DEFAULT_G4_IMAGE_REF, help="G4 Docker image tag")
    parser.add_argument("--expected-image-digest", default=None, help="Pinned sha256 digest of built G4 image")
    parser.add_argument("--base-image-digest", default=None, help="Pinned sha256 digest of python base image (required with --build-image)")
    parser.add_argument("--provenance-path", default=None, help="Path to g4_image_provenance.json")
    parser.add_argument("--build-image", action="store_true", help="Build G4 image from approved Dockerfile before certifying")
    parser.add_argument("--base-commit", default="934813e4d421071a1b3db3973c02fe2721359a6e", help="Pinned baseline commit SHA")
    parser.add_argument("--output-dir", default=None, help="Directory for sanitized JSON & Markdown reports (never overwrites baseline validation)")
    parser.add_argument("--private-dir", default=None, help="Separate private evidence directory")
    parser.add_argument("--json", action="store_true", help="Print machine-readable certification report JSON to stdout")
    args = parser.parse_args(argv)

    ws_root = Path(args.workspace).resolve()
    harness = G4CertificationHarness(
        workspace_root=ws_root,
        intake_dir=Path(args.intake_dir).resolve() if args.intake_dir else None,
        dockerfile_path=Path(args.dockerfile).resolve(),
        image_ref=args.image_ref,
        expected_image_digest=args.expected_image_digest,
        base_image_digest=args.base_image_digest,
        provenance_path=Path(args.provenance_path).resolve() if args.provenance_path else None,
        build_image=args.build_image,
        base_commit=args.base_commit,
    )
    report, private_traces = harness.run()

    out_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else (ws_root / "validation" / "g4_certification" / report.cert_run_id).resolve()
    )
    priv_dir = (
        Path(args.private_dir).resolve()
        if args.private_dir
        else (ws_root / "validation" / "private" / "g4_certification").resolve()
    )
    json_path, md_path, priv_path = write_certification_reports(
        report,
        private_traces,
        output_dir=out_dir,
        private_dir=priv_dir,
    )

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(f"G4 LINUX DOCKER CERTIFICATION: {report.status.value}")
        print(f"  Run ID:             {report.cert_run_id}")
        print(f"  Execution Mode:     {report.execution_mode}")
        print(f"  Live Certified:     {report.live_certification_verified}")
        print(f"  Public JSON:        {json_path}")
        print(f"  Summary Markdown:   {md_path}")
        print(f"  Private Trace JSON: {priv_path}")
        if report.failure_diagnostics:
            print("  Diagnostics:")
            for diag in report.failure_diagnostics:
                print(f"    - {diag}")

    if report.status == CertificationStatus.PASS and report.live_certification_verified:
        return 0
    if report.status == CertificationStatus.BLOCKED:
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
