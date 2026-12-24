"""
Phase 5: Reproducible Development Task Package Builder (`workee package [target]`).

Turns real code-quality findings or technical gaps from any local repository
or public GitHub URL into a task handoff with explicit verification status:
  - instruction.md
  - task.toml
  - solution/fix.patch (or solution/README.md) + solution/solve.sh
  - tests/ (scaffolds only, or manual test instructions)
  - environment/requirements.txt + environment/Dockerfile
  - provenance.json
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from .gaps_and_features import GapAndFeatureAnalyzer
from .github_ingest import clone_github_sandbox, is_github_url
from .quality import CodeQualityAnalyzer, QualityFinding, SuggestedPatch
from .scanner import ProjectScanner
from .test_gen import LocalTestGenerator


def _slugify(text: str, max_len: int = 40) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (slug[:max_len].rstrip("-")) or "task"


@dataclass
class TaskPackageResult:
    """Result returned by `TaskPackageBuilder.build()`."""

    schema_version: str
    generated_at_utc: str
    task_id: str
    title: str
    severity: str
    epistemic_status: str
    target: str
    source_type: str
    repo_name: str
    package_dir: str
    patch_verified: bool
    solution_status: str = "MANUAL_REQUIRED"
    test_status: str = "MANUAL_REQUIRED"
    files_written: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class TaskPackageBuilder:
    """Assembles reproducible task packages from Workee quality and gap findings."""

    SCHEMA_VERSION = "1.0.0"

    def build(
        self,
        target: str,
        output_dir: Optional[str | Path] = None,
        *,
        finding_index: int = 0,
        provider_name: str = "mock",
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        max_files: int = 2000,
        max_depth: int = 12,
    ) -> TaskPackageResult:
        if finding_index < 0:
            raise ValueError("--finding-index must be non-negative.")

        scanner = ProjectScanner(max_files=max_files, max_depth=max_depth)
        qa = CodeQualityAnalyzer()
        ga = GapAndFeatureAnalyzer()
        tg = LocalTestGenerator()

        if is_github_url(target):
            with clone_github_sandbox(target) as (repo_dir, _owner, _repo):
                return self._build_from_root(
                    repo_dir=repo_dir,
                    target=target,
                    source_type="github",
                    output_dir=output_dir,
                    finding_index=finding_index,
                    provider_name=provider_name,
                    api_key=api_key,
                    model_name=model_name,
                    scanner=scanner,
                    qa=qa,
                    ga=ga,
                    tg=tg,
                )

        scan_report = scanner.scan(target)
        return self._build_from_root(
            repo_dir=Path(scan_report.project_root),
            target=target,
            source_type="local",
            output_dir=output_dir,
            finding_index=finding_index,
            provider_name=provider_name,
            api_key=api_key,
            model_name=model_name,
            scanner=scanner,
            qa=qa,
            ga=ga,
            tg=tg,
            pre_scan=scan_report,
        )

    def _build_from_root(
        self,
        *,
        repo_dir: Path,
        target: str,
        source_type: str,
        output_dir: Optional[str | Path],
        finding_index: int,
        provider_name: str,
        api_key: Optional[str],
        model_name: Optional[str],
        scanner: ProjectScanner,
        qa: CodeQualityAnalyzer,
        ga: GapAndFeatureAnalyzer,
        tg: LocalTestGenerator,
        pre_scan: Any = None,
    ) -> TaskPackageResult:
        scan_report = pre_scan or scanner.scan(repo_dir)
        quality_report = qa.analyze(
            repo_dir,
            scan_report,
            source_type=source_type,
            target_label=target,
            provider_name=provider_name,
            api_key=api_key,
            model_name=model_name,
            suggest_fixes=True,
        )
        gaps_report = ga.analyze(
            scan_report,
            quality_report,
            source_type=source_type,
            target_label=target,
            provider_name=provider_name,
            api_key=api_key,
            model_name=model_name,
        )

        selected_finding: Optional[QualityFinding] = None
        selected_gap_desc: Optional[str] = None
        selected_gap_action: Optional[str] = None
        severity = "MEDIUM"
        epistemic_status = "CONFIRMED"
        title = f"Improve code quality and test coverage for {scan_report.repo_name}"
        file_ref = ""

        if quality_report.findings:
            idx = min(finding_index, len(quality_report.findings) - 1)
            selected_finding = quality_report.findings[idx]
            title = selected_finding.title
            severity = selected_finding.severity
            epistemic_status = selected_finding.status
            file_ref = (
                f"{selected_finding.file_path}:{selected_finding.line_start}"
                if selected_finding.line_start
                else selected_finding.file_path
            )
        elif gaps_report.technical_gaps:
            idx = min(finding_index, len(gaps_report.technical_gaps) - 1)
            gap = gaps_report.technical_gaps[idx]
            title = gap.title
            severity = gap.severity
            epistemic_status = gap.status
            selected_gap_desc = gap.evidence
            selected_gap_action = gap.recommended_action

        matching_patch: Optional[SuggestedPatch] = None
        if selected_finding:
            for patch in quality_report.recommended_patches:
                if (patch.finding_id == selected_finding.id and patch.file_path == selected_finding.file_path
                        and patch.verification_status == "VERIFIED_FIX" and patch.unified_diff.strip()):
                    matching_patch = patch
                    break

        task_id = f"{_slugify(scan_report.repo_name, 20)}-{_slugify(title, 32)}"
        base_out = Path(output_dir).resolve() if output_dir else (Path.cwd() / "workee_packages").resolve()
        pkg_dir = base_out / task_id
        sol_dir = pkg_dir / "solution"
        tests_dir = pkg_dir / "tests"
        env_dir = pkg_dir / "environment"
        # Refuse to overwrite an existing task: stale patches or tests would
        # otherwise survive a regenerated, manual-only handoff.
        pkg_dir.mkdir(parents=True, exist_ok=False)
        for d in (sol_dir, tests_dir, env_dir):
            d.mkdir()

        now_utc = datetime.now(timezone.utc).isoformat()
        files_written: List[str] = []
        warnings: List[str] = list(quality_report.warnings)

        # 1. instruction.md
        instruction_lines = [
            f"# Task: {title}",
            "",
            f"- **Task ID:** `{task_id}`",
            f"- **Target:** `{target}` (`{source_type}`)",
            f"- **Severity:** `{severity}`",
            f"- **Epistemic Status:** `{epistemic_status}`",
        ]
        if file_ref:
            instruction_lines.append(f"- **Primary Location:** `{file_ref}`")
        instruction_lines.extend(["", "## Problem Description"])
        if selected_finding:
            instruction_lines.append(selected_finding.evidence)
            instruction_lines.extend(["", "## Recommended Fix", selected_finding.recommended_action])
        elif selected_gap_desc:
            instruction_lines.append(selected_gap_desc)
            instruction_lines.extend(["", "## Recommended Fix", selected_gap_action or "Address the identified technical gap."])
        else:
            instruction_lines.append("Add automated regression tests and verify baseline behavior for the repository.")

        instruction_lines.extend([
            "",
            "## Acceptance Criteria",
            "1. The root cause described above is resolved without breaking existing functionality.",
            "2. Add defect-specific tests and run them in the trusted target checkout; generated scaffolds are not acceptance proof.",
            "3. No secrets, temporary artifacts, or unintended file modifications are introduced.",
        ])
        inst_path = pkg_dir / "instruction.md"
        inst_path.write_text("\n".join(instruction_lines) + "\n", encoding="utf-8")
        files_written.append(str(inst_path))

        # 2. task.toml
        # JSON basic-string escaping is TOML compatible for these UTF-8
        # strings, including Windows backslashes and quote characters.
        meta = {
            "schema_version": self.SCHEMA_VERSION, "task_id": task_id,
            "title": title, "repo_name": scan_report.repo_name, "target": target,
            "source_type": source_type, "severity": severity,
            "epistemic_status": epistemic_status, "created_at_utc": now_utc,
            "provider": provider_name,
            "solution_status": "STATIC_PATCH_VERIFIED" if matching_patch else "MANUAL_REQUIRED",
        }
        toml_text = "".join(f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in meta.items())
        toml_text += f"patch_verified = {'true' if matching_patch else 'false'}\n"
        toml_path = pkg_dir / "task.toml"
        toml_path.write_text(toml_text, encoding="utf-8")
        files_written.append(str(toml_path))

        # 3. solution/
        patch_verified = False
        if matching_patch and matching_patch.unified_diff.strip():
            patch_verified = matching_patch.verification_status == "VERIFIED_FIX"
            patch_path = sol_dir / "fix.patch"
            patch_path.write_text(matching_patch.unified_diff, encoding="utf-8")
            files_written.append(str(patch_path))
            solve_sh = (
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                'git apply "$(dirname "$0")/fix.patch"\n'
            )
        else:
            sol_readme = sol_dir / "README.md"
            sol_readme.write_text(
                f"# Solution Notes for {title}\n\n"
                f"No automated unified diff was synthesized for this finding.\n"
                f"Apply the steps in `../instruction.md` manually and verify with `pytest`.\n",
                encoding="utf-8",
            )
            files_written.append(str(sol_readme))
            solve_sh = (
                "#!/usr/bin/env bash\n"
                "set -euo pipefail\n"
                'echo "Manual implementation required; see solution/README.md and instruction.md." >&2\n'
                "exit 2\n"
            )
        solve_path = sol_dir / "solve.sh"
        solve_path.write_text(solve_sh, encoding="utf-8")
        files_written.append(str(solve_path))

        # 4. tests/
        test_report = tg.generate(repo_dir, scan_report, max_targets=3, write_files=False, run_tests=False)
        python_tests = [gf for gf in test_report.generated_files if gf.test_file_name.endswith(".py")]
        if python_tests:
            for idx, gf in enumerate(python_tests):
                fname = Path(gf.test_file_name).name
                out_test = tests_dir / (fname if idx == 0 else f"{idx}_{fname}")
                out_test.write_text(gf.content, encoding="utf-8")
                files_written.append(str(out_test))
        test_status = "SCAFFOLDS_NOT_RUN" if python_tests else "MANUAL_REQUIRED"
        test_readme = tests_dir / "README.md"
        test_readme.write_text(
            "# Manual verification required\n\n"
            "The target source is not bundled. Review any Python import/signature/sample-call scaffolds, "
            "add assertions for the stated defect, and run tests in a trusted checkout with its dependencies. "
            "No tests were executed by package creation. Non-Python test runners are not packaged.\n",
            encoding="utf-8",
        )
        files_written.append(str(test_readme))
        if not python_tests:
            warnings.append("No Python test scaffolds available; manual regression tests required.")

        # 5. environment templates only, not a self-contained target runtime.
        if any(lang.language == "Python" for lang in scan_report.technologies.languages):
            deps = sorted({
                f"{d.name}{d.specifier}" if d.specifier else d.name
                for d in scan_report.technologies.frameworks_and_libraries
                if d.name and d.scope == "runtime"
                and (Path(d.source_manifest).name in {"pyproject.toml", "setup.py", "setup.cfg"}
                     or Path(d.source_manifest).name.startswith("requirements"))
            })
            if "pytest" not in {d.split(">=")[0].split("==")[0].lower() for d in deps}:
                deps.append("pytest>=8.0.0")
            req_path = env_dir / "requirements.txt"
            req_path.write_text("\n".join(deps) + "\n", encoding="utf-8")
            files_written.append(str(req_path))

            dockerfile_path = env_dir / "Dockerfile"
            dockerfile_path.write_text(
                "# Template: provide the reviewed target checkout and dependencies before execution.\n"
                "FROM python:3.12-slim\n"
                "WORKDIR /workspace\n"
                "COPY environment/requirements.txt /tmp/requirements.txt\n"
                "RUN pip install --no-cache-dir -r /tmp/requirements.txt\n"
                "COPY . /workspace\n",
                encoding="utf-8",
            )
            files_written.append(str(dockerfile_path))
        env_readme = env_dir / "README.md"
        env_readme.write_text(
            "# Environment setup\n\nUse the target repository's documented requirements and test runner. "
            "These files are starting templates, not a complete runnable image. No dependency installation or container build was verified.\n",
            encoding="utf-8",
        )
        files_written.append(str(env_readme))

        # 6. provenance.json
        result = TaskPackageResult(
            schema_version=self.SCHEMA_VERSION,
            generated_at_utc=now_utc,
            task_id=task_id,
            title=title,
            severity=severity,
            epistemic_status=epistemic_status,
            target=target,
            source_type=source_type,
            repo_name=scan_report.repo_name,
            package_dir=str(pkg_dir),
            patch_verified=patch_verified,
            solution_status="STATIC_PATCH_VERIFIED" if patch_verified else "MANUAL_REQUIRED",
            test_status=test_status,
            files_written=files_written,
            warnings=warnings,
        )
        prov_path = pkg_dir / "provenance.json"
        files_written.append(str(prov_path))
        result.files_written = list(files_written)
        prov_path.write_text(json.dumps(result.to_dict(), indent=2) + "\n", encoding="utf-8")
        return result


def format_package_report(result: TaskPackageResult) -> str:
    """Human-readable terminal output for `workee package`."""
    lines = [
        f"Workee Task Package Created: {result.task_id}",
        f"  Title: {result.title}",
        f"  Severity: {result.severity} | Status: {result.epistemic_status}",
        f"  Target: {result.target} ({result.source_type})",
        f"  Output Directory: {result.package_dir}",
        f"  Solution: {result.solution_status} | Test verification: {result.test_status}",
        f"  Artifacts ({len(result.files_written)}):",
    ]
    for f in result.files_written:
        lines.append(f"    - {f}")
    if result.warnings:
        lines.append("  Warnings:")
        for w in result.warnings:
            lines.append(f"    - {w}")
    return "\n".join(lines)
