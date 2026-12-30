"""Exercise the installed Workee console script against disposable fixtures.

No API keys, no third-party code execution, no modifications to user projects.
Optional --github URLs are audited read-only; their observed commits are reported.
"""
from __future__ import annotations

import argparse
import json
from importlib.metadata import version
import os
from pathlib import Path
import subprocess
import sysconfig
import tempfile
import tomllib


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github", action="append", default=[], help="Optional public GitHub URL, audited read-only")
    args = parser.parse_args()
    executable = Path(sysconfig.get_path("scripts")) / ("workee.exe" if os.name == "nt" else "workee")
    if not executable.is_file():
        parser.error("Install Workee into this Python environment before running verification.")
    results: dict[str, object] = {}

    with tempfile.TemporaryDirectory(prefix="workee-release-") as tmp:
        root = Path(tmp)
        env = {k: v for k, v in os.environ.items() if k not in {
            "GITHUB_TOKEN", "GEMINI_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY",
            "WORKEE_PROVIDER", "REPOMIND_PROVIDER", "WORKEE_CORE_MODEL",
            "WORKEE_NEURAL_BASE", "WORKEE_NEURAL_ADAPTER", "OLLAMA_MODEL", "PYTHONPATH",
        }}
        env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", GIT_TERMINAL_PROMPT="0",
                   WORKEE_CREDENTIALS_FILE=str(root / "unused-credentials.json"))

        def run(*command: str, expected: int = 0, cwd: Path = root) -> str:
            proc = subprocess.run([str(executable), *command], cwd=cwd, env=env,
                                  text=True, encoding="utf-8", capture_output=True,
                                  timeout=180, check=False, stdin=subprocess.DEVNULL)
            require(proc.returncode == expected,
                    f"{command}: expected exit {expected}, got {proc.returncode}: {proc.stderr[-1000:]} {proc.stdout[-900:]}")
            return proc.stdout

        def data(*command: str, expected: int = 0) -> dict:
            return json.loads(run(*command, "--json", expected=expected))

        def make_project(name: str) -> Path:
            path = root / name
            path.mkdir()
            (path / "pyproject.toml").write_text('[project]\nname = "release-demo"\nversion = "0.1.0"\n', encoding="utf-8")
            (path / "calc.py").write_text("import os\n\ndef add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
            return path

        expected_version = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
        installed_version = version("coding-task-factory")
        require(installed_version == expected_version, "Installed distribution version differs from source")
        results["version"] = run("--version").strip()
        require(results["version"] == f"workee {expected_version}", "Workee command version differs from installed metadata")
        for alias in ("repomind", "task-factory"):
            alias_executable = executable.with_name(alias + (".exe" if os.name == "nt" else ""))
            proc = subprocess.run([str(alias_executable), "--version"], cwd=root, env=env,
                                  text=True, encoding="utf-8", capture_output=True,
                                  timeout=30, check=False, stdin=subprocess.DEVNULL)
            require(proc.returncode == 0 and proc.stdout.strip() == f"{alias} {expected_version}",
                    f"{alias} alias version differs from installed metadata")
        require(f"RepoMind v{expected_version}" in run("--help"), "Help version differs from installed metadata")
        results["version_consistency"] = "Wheel metadata, all three aliases and help match"

        run("config", "validate")
        run("help", "config", "validate")
        run("help", "config", "typo", expected=1)
        invalid = root / "invalid-config"
        invalid.mkdir()
        (invalid / ".taskfactory.toml").write_text("[task_factory\n", encoding="utf-8")
        proc = subprocess.run([str(executable)], cwd=invalid, env=env,
                              text=True, encoding="utf-8", capture_output=True,
                              timeout=30, check=False, stdin=subprocess.DEVNULL)
        require(proc.returncode == 1 and "CONFIGURATION ERROR:" in proc.stderr
                and "config validate --legacy" in proc.stderr and "Traceback" not in proc.stderr,
                "Bare workee should provide recovery guidance for malformed legacy configuration")
        (invalid / ".workee.toml").write_text("[workee]\nmax_scan_files = 2\n", encoding="utf-8")
        validated = json.loads(run("config", "validate", "--json", cwd=invalid))
        require(validated["mode"] == "local" and validated["config"]["max_scan_files"] == 2,
                "Local configuration precedence failed")
        bad = json.loads(run("config", "validate", "--legacy", "--json", cwd=invalid, expected=1))
        require(bad["mode"] == "legacy" and ".taskfactory.toml" in str(bad["errors"]),
                "Legacy validation must report the selected malformed file")
        (invalid / ".workee.toml").write_text("[workee\n", encoding="utf-8")
        bad_local = json.loads(run("config", "validate", "--json", cwd=invalid, expected=1))
        require(bad_local["mode"] == "local" and ".workee.toml" in str(bad_local["errors"]),
                "Malformed local config must not fall back to legacy")
        results["onboarding_errors"] = "Nested help and four config recovery checks passed"
        project = make_project("project")
        target = str(project)
        before = {p.name: p.read_bytes() for p in project.iterdir()}

        scan = data("scan", target)
        require(any(l["language"] == "Python" for l in scan["technologies"]["languages"]), "Python detection failed")
        data("explain", target)
        quality = data("quality", target)
        require(quality["llm_review_status"].startswith("SKIPPED_OFFLINE"), "Unexpected model inference")
        require(any(f["file_path"] == "calc.py" for f in quality["findings"]), "No source finding")
        generated = data("test-gen", target)
        require(generated["execution"]["status"] == "NOT_RUN" and bool(generated["generated_files"]), "Test preview failed")
        data("gaps", target)
        audience = data("audience", target)
        require("SIMULATED" in json.dumps(audience), "Missing simulation disclosure")
        team = data("team", target)
        require(len(team["agent_reports"]) == 4 and team["cto_agent"]["agent_name"] == "AI CTO", "Specialist team incomplete")
        require(team["evidence"]["generate_local_tests"]["execution"]["status"] == "NOT_RUN", "Unexpected test run")
        chat = run("cto", target, "--prompt", "team audit")
        require("[CTO Brief]" in chat and "Workee Core · completed" in chat and "Architect Agent" in chat, "Default local CTO failed")
        model = json.loads(run("model", "evaluate"))
        require(model["correct"] == 50 and model["examples"] == 56, "Shipped Core regression")
        results["model_heldout"] = f'{model["correct"]}/{model["examples"]}'

        package = data("package", target, "--output-dir", str(root / "packages"))
        package_dir = Path(package["package_dir"])
        require(tomllib.loads((package_dir / "task.toml").read_text(encoding="utf-8"))["target"] == target, "Invalid task metadata")
        require(package["test_status"] == "SCAFFOLDS_NOT_RUN", "Package must not claim executed tests")
        require((package_dir / "provenance.json").is_file(), "Missing package provenance")
        preview = data("improve", target)
        require(preview["status"] == "PLAN_READY" and len(preview["changes"]) == 3, "Incomplete CTO plan")
        require({p.name: p.read_bytes() for p in project.iterdir()} == before, "Read-only workflow modified target")
        results["read_only_commands"] = ["scan", "explain", "quality", "test-gen", "gaps", "audience", "team", "cto", "package", "improve"]

        applied = data("improve", target, "--apply", "--yes", "--run-tests")
        require(applied["status"] == "APPLIED_AND_TESTED" and applied["tests"] == "PASSED", "Apply/test failed")
        require("import os" not in (project / "calc.py").read_text(encoding="utf-8"), "Expected fix not applied")
        require((project / "README.md").exists() and (project / "tests/generated/test_generated_calc.py").exists(), "Missing applied scaffolds")
        results["apply_and_test"] = {"status": applied["status"], "changes": len(applied["changes"]), "pytest": applied["notes"].strip()}

        failure = make_project("rollback")
        (failure / "test_existing.py").write_text("def test_failure():\n    assert False\n", encoding="utf-8")
        original = (failure / "calc.py").read_bytes()
        rolled = data("improve", str(failure), "--apply", "--yes", "--run-tests", expected=1)
        require(rolled["status"] == "ROLLED_BACK" and rolled["tests"] == "FAILED", "Failed tests did not roll back")
        require((failure / "calc.py").read_bytes() == original and not (failure / "README.md").exists(), "Rollback did not restore source")
        results["rollback"] = rolled["status"]

        pr = make_project("pr")
        def git(*command: str) -> None:
            subprocess.run(["git", "-c", "user.name=Workee Fixture", "-c", "user.email=fixture@example.invalid",
                            "-c", "commit.gpgsign=false", *command], cwd=pr, env=env, check=True,
                           capture_output=True, timeout=30)
        git("init")
        git("add", ".")
        git("commit", "-m", "baseline")
        # Intentionally unsafe static fixture; never execute its code.
        (pr / "unsafe.py").write_text("def run(value):\n    return eval(value)\n", encoding="utf-8")
        git("add", "unsafe.py")
        git("commit", "-m", "proposed change")
        review = data("pr-review", str(pr), "--base-ref", "HEAD^", "--fail-on", "CRITICAL", expected=1)
        require(review["should_fail"], "PR severity gate did not fail")
        results["pr_review"] = "CRITICAL gate correctly rejected static fixture"

        remote_results = []
        for url in args.github:
            remote = data("team", url)
            scan = remote["evidence"]["scan_project"]
            test = remote["evidence"]["generate_local_tests"]
            require(remote["source_type"] == "github" and len(remote["agent_reports"]) == 4, "GitHub audit did not complete")
            require(test["execution"]["status"] == "NOT_RUN", "Remote code ran unexpectedly")
            require(bool(scan["git"]["head_commit"]) and scan["git"]["is_clean"], "Remote checkout provenance missing")
            remote_results.append({"url": url, "commit": scan["git"]["head_commit"],
                "languages": [l["language"] for l in scan["technologies"]["languages"]],
                "files": scan["structure"]["total_files_scanned"],
                "findings": len(remote["evidence"]["quality_check"]["findings"]),
                "generated_scaffolds": len(test["generated_files"]), "test_execution": "NOT_RUN"})
        results["github_read_only"] = remote_results

    print(json.dumps({"status": "PASSED", **results}, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
