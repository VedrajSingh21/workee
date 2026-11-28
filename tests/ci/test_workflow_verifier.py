"""
Empirical Test Harness for Harbor 0.25 Workflow Verification Logic.

Directly extracts the Python script embedded in .github/workflows/harbor_smoke_test.yml
and executes it against all required positive and negative test cases using isolated
subprocesses.
"""

import sys
import os
import json
import yaml
import shutil
import tempfile
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
WORKFLOW_FILE = REPO_ROOT / ".github/workflows/harbor_smoke_test.yml"


def extract_workflow_script(step_name: str = "Strict Verification of Harbor Execution & Rewards") -> str:
    """Extracts the exact Python script embedded in a specific workflow verification step."""
    if not WORKFLOW_FILE.is_file():
        raise FileNotFoundError(f"Workflow file not found at: {WORKFLOW_FILE}")

    with open(WORKFLOW_FILE, "r", encoding="utf-8") as f:
        wf = yaml.safe_load(f)

    steps = wf["jobs"]["harbor-smoke-test"]["steps"]
    verify_step = None
    for step in steps:
        if step.get("name") == step_name:
            verify_step = step
            break

    if not verify_step:
        raise ValueError(f"Could not find '{step_name}' step in workflow")

    run_cmd = verify_step["run"]
    start_marker = "<< 'EOF'\n"
    end_marker = "\nEOF"
    start_idx = run_cmd.find(start_marker)
    end_idx = run_cmd.rfind(end_marker)

    if start_idx == -1 or end_idx == -1:
        raise ValueError(f"Could not parse heredoc markers in step run script:\n{run_cmd}")

    code = run_cmd[start_idx + len(start_marker):end_idx]
    return code


def run_verifier(script_code: str, test_root: Path) -> subprocess.CompletedProcess:
    """Executes the extracted verification script in an isolated subprocess with cwd=test_root."""
    return subprocess.run(
        [sys.executable, "-c", script_code],
        cwd=str(test_root),
        capture_output=True,
        text=True,
    )


def create_base_environment(test_root: Path, trial_name: str = "innodata-smoke-test__abc1234"):
    """Creates a standard valid Harbor 0.25 trial directory layout."""
    job_dir = test_root / "jobs" / "smoke-oracle"
    trial_dir = job_dir / trial_name
    verifier_dir = trial_dir / "verifier"
    verifier_dir.mkdir(parents=True, exist_ok=True)

    result_data = {
        "task_name": "innodata/smoke-test",
        "trial_name": trial_name,
        "agent_info": {"name": "oracle"},
        "started_at": "2026-11-28T05:54:00Z",
        "finished_at": "2026-11-28T05:54:15Z",
        "exception_info": None,
        "verifier_result": {
            "rewards": {
                "reward": 1.0
            }
        }
    }

    result_file = trial_dir / "result.json"
    result_file.write_text(json.dumps(result_data, indent=2), encoding="utf-8")

    reward_file = verifier_dir / "reward.txt"
    reward_file.write_text("1.0\n", encoding="utf-8")

    return job_dir, trial_dir, result_file, reward_file, result_data


def verify_workflow_structure():
    """Validates required structural properties of the workflow YAML."""
    with open(WORKFLOW_FILE, "r", encoding="utf-8") as f:
        wf = yaml.safe_load(f)

    # 1. Harbor version pin
    steps = wf["jobs"]["harbor-smoke-test"]["steps"]
    install_step = next(s for s in steps if "Install uv" in s.get("name", ""))
    assert "harbor==0.25.0" in install_step["run"], "Harbor must remain pinned to 0.25.0"

    # 2. PR trigger has no path filter (reliability rule)
    assert "pull_request" in wf["on"], "pull_request trigger must be present"
    assert "paths" not in wf["on"]["pull_request"], "pull_request trigger must not have path filtering"

    # 3. Push trigger path filter includes Click candidate
    assert "push" in wf["on"] and "paths" in wf["on"]["push"], "push trigger must contain path filtering"
    assert "tasks/click_mutually_exclusive_options/**" in wf["on"]["push"]["paths"], "push paths must include tasks/click_mutually_exclusive_options/**"

    # 4. Check for Click Candidate 1 lint and oracle execution steps
    step_names = [s.get("name") for s in steps]
    assert "Lint Click Mutually Exclusive Options Task" in step_names, "Missing Click task lint step"
    assert "Execute Oracle Agent on Click Mutually Exclusive Options Task" in step_names, "Missing Click Oracle execution step"
    assert "Strict Verification of Click Candidate Execution & Rewards" in step_names, "Missing Click verification step"
    assert "Upload Harbor Execution Artifacts" in step_names, "Missing artifact upload step"
    print("Workflow Structural Invariants: ALL 6 CHECKS PASSED")


def main():
    verify_workflow_structure()

    script_code = extract_workflow_script("Strict Verification of Harbor Execution & Rewards")
    print("SUCCESS: Extracted smoke test verification script directly from workflow YAML.")
    print(f"Script length: {len(script_code)} characters, {len(script_code.splitlines())} lines.\n")

    cases = []
    
    # --- POSITIVE CASE ---
    def case_positive(root: Path):
        create_base_environment(root)
    cases.append(("Positive: Fully valid Harbor Oracle result", case_positive, True, "SUCCESS"))

    # --- NEGATIVE CASES ---
    def case_missing_job_dir(root: Path):
        # Do not create jobs/smoke-oracle
        pass
    cases.append(("Negative: Missing job directory", case_missing_job_dir, False, "does not exist or is not a directory"))

    def case_zero_trial_dirs(root: Path):
        job_dir = root / "jobs" / "smoke-oracle"
        job_dir.mkdir(parents=True, exist_ok=True)
    cases.append(("Negative: Zero trial directories", case_zero_trial_dirs, False, "but found 0"))

    def case_multiple_trial_dirs(root: Path):
        create_base_environment(root, "trial_one")
        job_dir = root / "jobs" / "smoke-oracle"
        (job_dir / "trial_two").mkdir()
    cases.append(("Negative: Multiple trial directories", case_multiple_trial_dirs, False, "but found 2"))

    def case_hidden_trial_dir(root: Path):
        create_base_environment(root, "valid_trial")
        job_dir = root / "jobs" / "smoke-oracle"
        (job_dir / ".hidden_trial").mkdir()
    cases.append(("Negative: Hidden unexpected trial directory alongside valid trial", case_hidden_trial_dir, False, "but found 2"))

    def case_only_hidden_trial_dir(root: Path):
        job_dir = root / "jobs" / "smoke-oracle"
        hidden = job_dir / ".hidden_only"
        hidden.mkdir(parents=True, exist_ok=True)
    cases.append(("Negative: Only hidden trial directory present", case_only_hidden_trial_dir, False, "cannot be a hidden directory"))

    def case_missing_result_json(root: Path):
        _, _, result_file, _, _ = create_base_environment(root)
        result_file.unlink()
    cases.append(("Negative: Missing result.json", case_missing_result_json, False, "Missing result.json"))

    def case_invalid_json(root: Path):
        _, _, result_file, _, _ = create_base_environment(root)
        result_file.write_text("{malformed_json: true", encoding="utf-8")
    cases.append(("Negative: Malformed result.json", case_invalid_json, False, "Malformed JSON"))

    def case_missing_exception_info(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        del data["exception_info"]
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Missing exception_info key", case_missing_exception_info, False, "Mandatory field 'exception_info' is missing"))

    def case_non_null_exception_info(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["exception_info"] = "Traceback (most recent call last):\n  File 'run.py', line 10, in <module>\nRuntimeError: Crash"
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Non-null exception_info", case_non_null_exception_info, False, "Trial failed with exception"))

    def case_wrong_task_name(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["task_name"] = "wrong/task-name"
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Wrong task name", case_wrong_task_name, False, "Unexpected task_name"))

    def case_trial_name_mismatch(root: Path):
        _, _, result_file, _, data = create_base_environment(root, "dir_name_123")
        data["trial_name"] = "different_name_456"
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Trial name does not match directory name", case_trial_name_mismatch, False, "does not match directory name"))

    def case_wrong_agent(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["agent_info"] = {"name": "langchain_agent"}
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Wrong agent", case_wrong_agent, False, "Unexpected agent_info"))

    def case_missing_verifier_result(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        del data["verifier_result"]
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Missing verifier_result", case_missing_verifier_result, False, "Mandatory field 'verifier_result' is missing"))

    def case_missing_reward_key(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["verifier_result"]["rewards"] = {}
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Missing reward key in rewards", case_missing_reward_key, False, "verifier_result.rewards must be a non-empty dict"))

    def case_boolean_reward(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["verifier_result"]["rewards"]["reward"] = True
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Boolean reward in result.json", case_boolean_reward, False, "Recorded reward in result.json is a boolean"))

    def case_non_numeric_reward(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["verifier_result"]["rewards"]["reward"] = "1.0"
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: String numeric reward in result.json", case_non_numeric_reward, False, "Recorded reward must be numeric"))

    def case_nan_reward(root: Path):
        _, _, result_file, _, _ = create_base_environment(root)
        # NaN serialized in JSON
        raw = result_file.read_text(encoding="utf-8").replace("1.0", "NaN")
        result_file.write_text(raw, encoding="utf-8")
    cases.append(("Negative: NaN reward in result.json", case_nan_reward, False, "Recorded reward is non-finite"))

    def case_inf_reward(root: Path):
        _, _, result_file, _, _ = create_base_environment(root)
        raw = result_file.read_text(encoding="utf-8").replace("1.0", "Infinity")
        result_file.write_text(raw, encoding="utf-8")
    cases.append(("Negative: Infinite reward in result.json", case_inf_reward, False, "Recorded reward is non-finite"))

    def case_incorrect_reward_value(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["verifier_result"]["rewards"]["reward"] = 0.5
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Reward other than 1.0 (0.5)", case_incorrect_reward_value, False, "expected exactly 1.0"))

    def case_missing_raw_reward_file(root: Path):
        _, _, _, reward_file, _ = create_base_environment(root)
        reward_file.unlink()
    cases.append(("Negative: Missing raw reward.txt", case_missing_raw_reward_file, False, "Missing raw reward file"))

    def case_empty_raw_reward_file(root: Path):
        _, _, _, reward_file, _ = create_base_environment(root)
        reward_file.write_text("", encoding="utf-8")
    cases.append(("Negative: Empty raw reward.txt", case_empty_raw_reward_file, False, "reward.txt is empty"))

    def case_malformed_raw_reward_file(root: Path):
        _, _, _, reward_file, _ = create_base_environment(root)
        reward_file.write_text("not_a_number\n", encoding="utf-8")
    cases.append(("Negative: Malformed string in raw reward.txt", case_malformed_raw_reward_file, False, "cannot be parsed as a float"))

    def case_discrepancy_rewards(root: Path):
        _, _, _, reward_file, _ = create_base_environment(root)
        reward_file.write_text("0.8\n", encoding="utf-8")
    cases.append(("Negative: Discrepancy between result.json and reward.txt", case_discrepancy_rewards, False, "Raw reward on disk is 0.8, expected exactly 1.0"))

    def case_missing_started_at(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        del data["started_at"]
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Missing started_at timestamp", case_missing_started_at, False, "Mandatory field 'started_at' is missing"))

    def case_missing_finished_at(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        del data["finished_at"]
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Missing finished_at timestamp", case_missing_finished_at, False, "Mandatory field 'finished_at' is missing"))

    def case_malformed_timestamp(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["started_at"] = "not-a-valid-timestamp"
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Malformed ISO-8601 timestamp string", case_malformed_timestamp, False, "Malformed 'started_at' ISO-8601 timestamp"))

    def case_naive_timestamp(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["started_at"] = "2026-11-28T05:54:00"  # Missing timezone offset
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Naive timestamp without timezone", case_naive_timestamp, False, "is naive (lacks timezone information)"))

    def case_non_utc_timestamp(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["started_at"] = "2026-11-28T11:24:00+05:30"  # Non-UTC timezone offset
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Non-UTC timestamp (+05:30)", case_non_utc_timestamp, False, "is not UTC"))

    def case_equal_timestamps(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["started_at"] = "2026-11-28T05:54:00Z"
        data["finished_at"] = "2026-11-28T05:54:00Z"  # Equal timestamps
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Equal started_at and finished_at timestamps", case_equal_timestamps, False, "must be strictly later than started_at"))

    def case_inverted_timestamps(root: Path):
        _, _, result_file, _, data = create_base_environment(root)
        data["started_at"] = "2026-11-28T05:54:15Z"
        data["finished_at"] = "2026-11-28T05:54:00Z"  # Inverted timestamps
        result_file.write_text(json.dumps(data), encoding="utf-8")
    cases.append(("Negative: Inverted timestamps (finished earlier than started)", case_inverted_timestamps, False, "must be strictly later than started_at"))

    # Execute all cases
    passed = 0
    failed = 0
    total = len(cases)

    for i, (name, setup_fn, expect_success, expected_keyword) in enumerate(cases):
        temp_dir = Path(tempfile.mkdtemp(prefix=f"wf_test_case_{i}_"))
        try:
            setup_fn(temp_dir)
            proc = run_verifier(script_code, temp_dir)

            if expect_success:
                if proc.returncode == 0 and expected_keyword in proc.stdout:
                    print(f"[{i+1}/{total}] PASS: {name}")
                    passed += 1
                else:
                    print(f"[{i+1}/{total}] FAIL: {name}")
                    print(f"  Return code: {proc.returncode} (expected 0)")
                    print(f"  Stdout:\n{proc.stdout}")
                    print(f"  Stderr:\n{proc.stderr}")
                    failed += 1
            else:
                if proc.returncode != 0 and expected_keyword in proc.stdout:
                    print(f"[{i+1}/{total}] PASS (Correctly Rejected): {name}")
                    passed += 1
                else:
                    print(f"[{i+1}/{total}] FAIL: {name}")
                    print(f"  Return code: {proc.returncode} (expected non-zero)")
                    print(f"  Expected keyword '{expected_keyword}' in stdout.")
                    print(f"  Stdout:\n{proc.stdout}")
                    print(f"  Stderr:\n{proc.stderr}")
                    failed += 1
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    print("\n" + "=" * 60)
    print(f"SUMMARY: Total: {total} | Passed: {passed} | Failed: {failed}")
    print("=" * 60)

    if failed > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
