"""
Strict input validation for discovery artifacts and repository checkouts.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

from task_factory.errors import SpecificationValidationError
from task_factory.intake import RepositoryIntakeService
from task_factory.models import validate_commit_sha
from task_factory.registry import get_approved_repository

SUPPORTED_DISCOVERY_SCHEMA_VERSION = "1.0"
LINE_RANGE_REGEX = re.compile(r"^L(\d+)(?:-L(\d+))?$")


class SpecificationInputValidator:
    """
    Fails closed on any invalid provenance, corrupt evidence, path escape,
    or unsupported repository/commit configurations.
    """

    def __init__(self, intake_service: RepositoryIntakeService | None = None):
        self.intake_service = intake_service or RepositoryIntakeService()

    def validate_discovery_report(
        self,
        report_data: dict[str, Any],
        checkout_dir: Path,
        expected_repo_id: str | None = None,
        expected_commit_sha: str | None = None,
    ) -> None:
        """
        Validates the complete discovery report structure, provenance, checkout integrity,
        and evidence references.
        """
        if not isinstance(report_data, dict):
            raise SpecificationValidationError("Discovery report must be a JSON object.")

        # 1. Schema version
        schema_version = report_data.get("schema_version")
        if schema_version != SUPPORTED_DISCOVERY_SCHEMA_VERSION:
            raise SpecificationValidationError(
                f"Unsupported discovery schema version: {schema_version!r}. "
                f"Supported version: '{SUPPORTED_DISCOVERY_SCHEMA_VERSION}'"
            )

        # 2. Repository validation
        repo_id = report_data.get("repository_id")
        if not repo_id or not isinstance(repo_id, str):
            raise SpecificationValidationError("Discovery report missing valid 'repository_id'.")

        approved_repo = get_approved_repository(repo_id)
        if approved_repo.id != "click":
            raise SpecificationValidationError(
                f"Specification generation for repository '{approved_repo.id}' is not yet implemented. "
                "Only 'click' (Python) is supported in Phase 5D."
            )

        if expected_repo_id and repo_id != expected_repo_id:
            raise SpecificationValidationError(
                f"Discovery report repository '{repo_id}' does not match expected repository '{expected_repo_id}'."
            )

        # 3. Commit SHA validation
        commit_sha = report_data.get("commit_sha")
        if not commit_sha or not isinstance(commit_sha, str):
            raise SpecificationValidationError("Discovery report missing valid 'commit_sha'.")

        try:
            validated_sha = validate_commit_sha(commit_sha)
        except Exception as exc:
            raise SpecificationValidationError(f"Invalid commit_sha in discovery report: {exc}") from exc

        if expected_commit_sha and validated_sha != expected_commit_sha.lower():
            raise SpecificationValidationError(
                f"Discovery report commit '{validated_sha}' does not match expected commit '{expected_commit_sha}'."
            )

        # 4. Comprehensive provenance and checkout verification via RepositoryIntakeService
        if not checkout_dir.is_dir():
            raise SpecificationValidationError(
                f"Intake checkout directory does not exist: {checkout_dir}"
            )

        self.intake_service.validate_checkout_provenance(
            repo_id=repo_id,
            commit_sha=validated_sha,
            checkout_dir=checkout_dir,
        )

        # 5. Opportunity validation
        opportunities = report_data.get("opportunities")
        if not isinstance(opportunities, list):
            raise SpecificationValidationError("Discovery report 'opportunities' must be a list.")

        seen_opp_ids: set[str] = set()
        for opp in opportunities:
            if not isinstance(opp, dict):
                raise SpecificationValidationError("Each opportunity entry must be a dictionary.")

            opp_id = opp.get("opportunity_id")
            if not opp_id or not isinstance(opp_id, str):
                raise SpecificationValidationError("Opportunity missing valid 'opportunity_id'.")

            if opp_id in seen_opp_ids:
                raise SpecificationValidationError(f"Duplicate opportunity_id detected: '{opp_id}'.")
            seen_opp_ids.add(opp_id)

            status = opp.get("status")
            if status not in ("ACCEPTED", "REJECTED", "UNCERTAIN", "REQUIRES_MANUAL_REVIEW"):
                raise SpecificationValidationError(f"Invalid status '{status}' for opportunity '{opp_id}'.")

            if status == "ACCEPTED":
                self._validate_accepted_opportunity_evidence(opp, checkout_dir)

    def _validate_accepted_opportunity_evidence(self, opp: dict[str, Any], checkout_dir: Path) -> None:
        """Validates that accepted opportunity has sufficient, strictly relative, existing evidence and target API."""
        opp_id = opp["opportunity_id"]

        target_api = opp.get("target_api")
        if not target_api or not isinstance(target_api, str) or not target_api.strip():
            raise SpecificationValidationError(
                f"Accepted opportunity '{opp_id}' missing valid 'target_api'."
            )
        self._validate_target_api_symbol(target_api.strip(), checkout_dir, opp_id)

        source_ev = opp.get("source_evidence")
        test_ev = opp.get("test_evidence")

        if not isinstance(source_ev, list) or len(source_ev) == 0:
            raise SpecificationValidationError(
                f"Accepted opportunity '{opp_id}' has no source evidence."
            )

        all_evidence = list(source_ev) + (test_ev if isinstance(test_ev, list) else [])
        for ev in all_evidence:
            if not isinstance(ev, dict):
                raise SpecificationValidationError(
                    f"Evidence in opportunity '{opp_id}' must be a dictionary."
                )

            file_path = ev.get("file_path")
            if not file_path or not isinstance(file_path, str):
                raise SpecificationValidationError(
                    f"Evidence in opportunity '{opp_id}' missing 'file_path'."
                )

            # Prevent absolute paths or Windows drive letters
            if Path(file_path).is_absolute() or file_path.startswith("/") or file_path.startswith("\\") or ":" in file_path:
                raise SpecificationValidationError(
                    f"Evidence file_path '{file_path}' in opportunity '{opp_id}' must be repository-relative."
                )

            # Prevent path traversal
            if ".." in Path(file_path).parts:
                raise SpecificationValidationError(
                    f"Evidence file_path '{file_path}' in opportunity '{opp_id}' escapes repository root."
                )

            # File must physically exist in the checkout
            target_file = (checkout_dir / file_path).resolve()
            checkout_resolved = checkout_dir.resolve()
            try:
                target_file.relative_to(checkout_resolved)
            except ValueError as exc:
                raise SpecificationValidationError(
                    f"Evidence file '{file_path}' resolves outside checkout directory: {target_file}"
                ) from exc

            if not target_file.is_file():
                raise SpecificationValidationError(
                    f"Evidence file '{file_path}' does not exist in checkout {checkout_dir}."
                )

            # Validate line range format and bounds
            line_range = ev.get("line_range")
            if line_range is not None:
                if not isinstance(line_range, str):
                    raise SpecificationValidationError(
                        f"Evidence line_range in opportunity '{opp_id}' must be a string or null."
                    )
                match = LINE_RANGE_REGEX.match(line_range.strip())
                if not match:
                    raise SpecificationValidationError(
                        f"Evidence line_range '{line_range}' in opportunity '{opp_id}' has invalid format. Expected 'L<start>-L<end>' or 'L<line>'."
                    )
                start_line = int(match.group(1))
                end_line = int(match.group(2)) if match.group(2) else start_line

                if start_line <= 0 or end_line < start_line:
                    raise SpecificationValidationError(
                        f"Evidence line_range '{line_range}' in opportunity '{opp_id}' has invalid range bounds."
                    )

                # Check against actual file line count
                file_lines = len(target_file.read_bytes().split(b"\n"))
                if start_line > file_lines + 5:  # small tolerance for trailing newline difference
                    raise SpecificationValidationError(
                        f"Evidence start line {start_line} exceeds file length ({file_lines} lines) in '{file_path}'."
                    )

    def _validate_target_api_symbol(self, target_api: str, checkout_dir: Path, opp_id: str) -> None:
        """Verifies that the target_api symbol exists in the repository checkout."""
        parts = target_api.split(".")
        if len(parts) < 2:
            raise SpecificationValidationError(
                f"Target API '{target_api}' in opportunity '{opp_id}' must be fully qualified (e.g. 'package.Symbol')."
            )
        pkg = parts[0]
        symbol = parts[-1]

        src_candidates = [
            checkout_dir / "src" / pkg,
            checkout_dir / pkg,
        ]
        pkg_dir = next((p for p in src_candidates if p.is_dir()), None)
        if not pkg_dir:
            raise SpecificationValidationError(
                f"Target package directory for '{pkg}' in API '{target_api}' (opportunity '{opp_id}') not found in checkout {checkout_dir}."
            )

        found = False
        for py_file in pkg_dir.rglob("*.py"):
            try:
                tree = ast.parse(py_file.read_text(encoding="utf-8", errors="replace"), filename=str(py_file))
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    if node.name == symbol:
                        found = True
                        break
                elif isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id == "__all__":
                            if isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                                for elt in node.value.elts:
                                    if isinstance(elt, ast.Constant) and elt.value == symbol:
                                        found = True
                                        break
            if found:
                break

        if not found:
            raise SpecificationValidationError(
                f"Target API symbol '{symbol}' ('{target_api}') in opportunity '{opp_id}' was not found in package '{pkg}'."
            )
