# Validation Fix Report

**Date:** 2026-12-18  
**Reference:** [TEST_FAILURE_INVESTIGATION.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/TEST_FAILURE_INVESTIGATION.md)

---

## 1. Root Causes Addressed

1. **Unusable MSYS2 `cat.exe` injected into `PATH`:** `build_gate_subprocess_environment()` in `src/task_factory/validation/gates/base.py` checked `cat.exe.is_file()` without verifying executability, injecting `C:\Program Files\Git\usr\bin` into `PATH` even when MSYS2 binaries fail to initialize (`0xC0000022`). This caused Click's `test_echo_via_pager` to fail during `G0` (`BaselineIntegrityGate`), cascading into `BLOCKED` on `G1`–`G6`.
2. **Unusable MSYS2 `bash.exe` in G4 preflight tests:** `_find_bash()` in `tests/unit/validation/test_g4_linux_preflight.py` returned `C:\Program Files\Git\bin\bash.exe` based solely on file existence without probing whether `bash.exe` could start.
3. **Live-workspace `G0` coupling in missing-Docker CLI test:** `test_cli_validate_enable_blind_solver_fails_closed_without_docker` in `tests/unit/validation/test_validation_cli.py` ran against the live `workspace/intake/click` checkout, allowing `G0` environment issues to mask `G4`'s `DOCKER_ERROR` branch.

---

## 2. Files Changed

- [src/task_factory/validation/gates/base.py](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/src/task_factory/validation/gates/base.py)
- [tests/unit/validation/test_g0_baseline_regression.py](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/tests/unit/validation/test_g0_baseline_regression.py)
- [tests/unit/validation/test_g4_linux_preflight.py](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/tests/unit/validation/test_g4_linux_preflight.py)
- [tests/unit/validation/test_validation_cli.py](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/tests/unit/validation/test_validation_cli.py)
- [VALIDATION_FIX_REPORT.md](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/VALIDATION_FIX_REPORT.md) (this report)

---

## 3. Explanation of Each Fix

### Fix 1 — Validate `cat.exe` before modifying `PATH`
- **File:** [src/task_factory/validation/gates/base.py](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/src/task_factory/validation/gates/base.py)
- Added `_is_executable_usable(executable, probe_args=("--version",), timeout_seconds=5.0)` which runs `subprocess.run(..., stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5.0, check=False)` and catches `(OSError, subprocess.SubprocessError)`.
- Updated `build_gate_subprocess_environment()` so `C:\Program Files\Git\usr\bin` is only prepended to `PATH` when `shutil.which("cat", ...)` is `None`, `cat.exe` exists, and `_is_executable_usable(cat_exe)` returns `True`.
- Existing `cat` binaries already on `PATH` are preserved without probing `Git\usr\bin`.

### Fix 2 — Probe `bash.exe` usability in G4 preflight tests
- **File:** [tests/unit/validation/test_g4_linux_preflight.py](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/tests/unit/validation/test_g4_linux_preflight.py)
- Added `_probe_bash(candidate)` which executes `[str(candidate), "-c", "true"]` with a `5.0s` timeout. If startup raises `(OSError, subprocess.SubprocessError)` or returns a non-zero exit code, `pytest.skip(...)` is called with the diagnostic message.
- On Linux CI and unrestricted Windows hosts where Bash starts normally, all 14 tests run with original assertions intact; `scripts/preflight_g4_linux.sh` was not modified.

### Fix 3 — Isolate missing-Docker CLI test from live `workspace/intake/click`
- **File:** [tests/unit/validation/test_validation_cli.py](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/tests/unit/validation/test_validation_cli.py)
- Extracted `_create_mini_click_workspace(tmp_path, monkeypatch)` (shared with `test_cli_validate_enable_mutation_testing_and_default_not_run`) to build a self-contained mini Click git repo and task package in `tmp_path`.
- Updated `test_cli_validate_enable_blind_solver_fails_closed_without_docker` to pass `--task click_cli_mut_test --tasks-dir ... --workspace ...`, ensuring `G0`/`G1`/`G2` pass cleanly in isolation and `G4` reaches the missing-Docker `DOCKER_ERROR` branch.

---

## 4. New or Modified Tests

Added 5 focused unit tests in [tests/unit/validation/test_g0_baseline_regression.py](file:///c:/Users/vedra/OneDrive/Documents/My%20Projects/Workee/tests/unit/validation/test_g0_baseline_regression.py):
- `test_build_gate_subprocess_environment_prepends_usable_cat`
- `test_build_gate_subprocess_environment_skips_nonzero_cat`
- `test_build_gate_subprocess_environment_skips_oserror_cat`
- `test_build_gate_subprocess_environment_skips_timeout_cat`
- `test_build_gate_subprocess_environment_preserves_existing_cat`

---

## 5. Verification Commands & Exact Results

1. **`cat.exe` availability unit tests:**
   ```powershell
   .venv\Scripts\python.exe -m pytest -v tests/unit/validation/test_g0_baseline_regression.py -k build_gate_subprocess_environment
   ```
   Result: **`7 passed, 7 deselected in 1.18s`**

2. **G4 preflight tests:**
   ```powershell
   .venv\Scripts\python.exe -m pytest -v tests/unit/validation/test_g4_linux_preflight.py
   ```
   Result: **`14 skipped in 3.85s`** (cleanly skipped because MSYS2 `bash.exe` failed to initialize with `0xC0000022` in this Windows sandbox)

3. **Validation CLI tests:**
   ```powershell
   .venv\Scripts\python.exe -m pytest -v tests/unit/validation/test_validation_cli.py
   ```
   Result: **`14 passed in 142.24s (0:02:22)`**

4. **Validation engine tests:**
   ```powershell
   .venv\Scripts\python.exe -m pytest -v tests/unit/validation/test_validation_engine.py
   ```
   Result: **`6 passed in 35.09s`**

5. **Broader unit and CI verifier suite:**
   ```powershell
   .venv\Scripts\python.exe -m pytest -q tests/unit tests/ci/test_workflow_verifier.py
   ```
   Result: **`503 passed, 15 skipped in 500.98s (0:08:20)`** (`0` failures)

---

## 6. Remaining Environmental Limitations

- **14 skipped in `test_g4_linux_preflight.py`:** Blocked on this Windows host because MSYS2 `bash.exe` cannot initialize inside the sandbox (`NtCreateDirectoryObject` `0xC0000022`). These tests must be executed in Linux CI or an unrestricted Bash environment for full G4 preflight coverage.
- **1 skipped Gemini integration test:** Skipped because `GEMINI_API_KEY` is not set in the environment.

---

## 7. Git Diff Summary & Unrelated Files Confirmation

```text
 src/task_factory/validation/gates/base.py                 |  28 ++-
 tests/unit/validation/test_g0_baseline_regression.py      |  95 ++++++++++
 tests/unit/validation/test_g4_linux_preflight.py          |  24 ++-
 tests/unit/validation/test_validation_cli.py              |  24 ++-
```

Confirmed via `git diff --stat src/ tests/` and `git status --short` that no unrelated source, test, configuration, or prior documentation files were modified.
