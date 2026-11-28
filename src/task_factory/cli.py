"""
Command-line interface for Coding Task Factory.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from task_factory.errors import TaskFactoryError
from task_factory.intake import RepositoryIntakeService


def build_parser() -> argparse.ArgumentParser:
    """Constructs the argument parser for task-factory CLI."""
    parser = argparse.ArgumentParser(
        prog="task-factory",
        description="Coding Task Factory - Benchmark Task Engineering Infrastructure",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # intake subcommand
    intake_parser = subparsers.add_parser(
        "intake",
        help="Clone or fetch an approved repository at an exact immutable commit.",
    )
    intake_parser.add_argument(
        "--repo",
        required=True,
        help="Approved repository ID (e.g. click, zod, jsoncpp)",
    )
    intake_parser.add_argument(
        "--commit",
        required=True,
        help="Exact 40-character hexadecimal Git commit SHA",
    )
    intake_parser.add_argument(
        "--workspace",
        default=None,
        help="Custom workspace directory for checkouts (optional)",
    )
    intake_parser.add_argument(
        "--json",
        action="store_true",
        help="Output result as JSON",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI execution entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "intake":
        workspace_dir = Path(args.workspace) if args.workspace else None
        service = RepositoryIntakeService(base_workspace_dir=workspace_dir)

        try:
            result = service.intake(repo_id=args.repo, commit_sha=args.commit)
            if args.json:
                print(json.dumps(result.provenance.to_dict(), indent=2))
            else:
                print("============================================================")
                print("REPOSITORY INTAKE: SUCCESS")
                print("============================================================")
                print(f"Repository ID:     {result.repository.id} ({result.repository.owner_name})")
                print(f"Repository URL:    {result.repository.repo_url}")
                print(f"Commit SHA:        {result.commit_sha}")
                print(f"Checkout Path:     {result.provenance.checkout_path}")
                print(f"Detached HEAD:     {result.provenance.detached_head}")
                print(f"Git Version:       {result.provenance.git_version}")
                print(f"Intake Timestamp:  {result.provenance.intake_timestamp_utc}")
                print(f"Provenance File:   {result.provenance_file}")
                print("============================================================")
            return 0
        except TaskFactoryError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"UNEXPECTED ERROR: {exc}", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
