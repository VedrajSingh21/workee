# Test Failure Investigation Report

**Date:** 2026-12-18  
**Scope:** Read-only root-cause investigation of the 18 failures observed in Workee's baseline test run (`tests/unit` + `tests/ci/test_workflow_verifier.py`).

---

## 1. Executive Summary

- **Overall Test Health:** Out of `513` collected tests (`tests/unit` + `tests/ci/test_workflow_verifier.py`), **`494` passed**, **`1` skipped** (live Gemini API test without `GEMINI_API_KEY`), and **`18` failed**.
- **Independently Verified Failures:** All **`18`** failures were consistently reproduced across independent targeted runs (`14/14` in `tests/unit/validation/test_g4_linux_preflight.py` and `4/20` in `tests/unit/validation/test_validation_cli.py` + `tests/unit/validation/test_validation_engine.py`).
- **Single Root Environment Cause:** All 18 failures trace back to the **same Windows sandbox restriction**: MSYS2 binaries (`C:\Program Files\Git\bin\bash.exe` and `C:\Program Files\Git\usr\bin\cat.exe`) fail to initialize inside this restricted Windows environment with:
  `fatal error - NtCreateDirectoryObject(\BaseNamedObjects\msys-2.0S5-1888ae32e00d56aa): 0xC0000022` (exit code `3221225794` / `-1073741502`).
- **No Regression in Core Workee Logic:** Configuration validation, Git operations, repository intake, AST parsing, agent safety/knowledge, and mutation testing (`test_cli_validate_enable_mutation_testing_and_default_not_run`) all passed. However, secondary **test-design / defensive-check gaps** were identified in how `test_g4_linux_preflight.py`, `build_gate_subprocess_environment()`, and `test_validation_cli.py` handle Windows MSYS2 unavailability and live-workspace coupling.

---

## 2. Environment Details

| Property | Observed Value |
|---|---|
| **Operating System** | `Microsoft Windows NT 10.0.26300.0` (Windows 11) |
| **Python Version** | `Python 3.12.14` (`.venv\Scripts\python.exe`) |
| **Pytest Version** | `pytest 8.3.4` (`pluggy-1.7.0`) |
| **Git Version** | `git version 2.56.1.windows.2` |
| **Bash Executable** | `C:\Program Files\Git\bin\bash.exe` (present on disk, fails to start with MSYS2 `0xC0000022`) |
| **Cat Executable** | `C:\Program Files\Git\usr\bin\cat.exe` (present on disk, fails to start with MSYS2 `0xC0000022`) |
| **Default `python` on PATH** | `C:\Users\vedra\AppData\Local\Microsoft\WindowsApps\python.exe` (Windows Store alias; inaccessible in sandbox, though `cli.py:1325` safely substitutes `sys.executable` when `cfg.python_bin == "python"`) |
| **Current Git Commit** | `7ea734c29fc89787d9f0c354a8a93caa0e257957` |
| **Working Tree Status** | Clean `src/`, `tests/`, `config/`, `tasks/`; only documentation realignment files modified/added and untracked `Innodata _ IDEA SUBMISSION.pptx`. |
| **Stale `.venv` Metadata Note** | Tracebacks reference `C:\Users\vedra\OneDrive\Documents\My Projects\Innodata hackthon\...` (prior folder name before rename to `Workee`), so direct `python -m task_factory.cli` requires `PYTHONPATH=src`. |

---

## 3. Failure Inventory

| Test | Failure | Root Cause | Category | Confidence |
|---|---|---|---|---|
| `test_g4_linux_preflight.py::test_preflight_shell_syntax_and_lf_endings` | `returncode=3221225794` (`bash.exe` `0xC0000022`) | MSYS2 `bash.exe` blocked by sandbox `NtCreateDirectoryObject` (`0xC0000022`) | CONFIRMED ENVIRONMENT ISSUE / TEST DESIGN DEFECT | High |
| `test_g4_linux_preflight.py::test_preflight_passes_when_all_linux_prerequisites_satisfied` | `returncode=3221225794` (`bash.exe` `0xC0000022`) | Same MSYS2 `bash.exe` initialization failure | CONFIRMED ENVIRONMENT ISSUE / TEST DESIGN DEFECT | High |
| `test_g4_linux_preflight.py::test_preflight_missing_or_invalid_prerequisites_fail_closed[...]` (11 cases) | Expected `[FAIL] ...` or `Refusing mutable image tag`, got `bash.exe` `0xC0000022` | Same MSYS2 `bash.exe` initialization failure | CONFIRMED ENVIRONMENT ISSUE / TEST DESIGN DEFECT | High |
| `test_g4_linux_preflight.py::test_preflight_skip_intake_check_flag_works` | `returncode=3221225794` (`bash.exe` `0xC0000022`) | Same MSYS2 `bash.exe` initialization failure | CONFIRMED ENVIRONMENT ISSUE / TEST DESIGN DEFECT | High |
| `test_validation_cli.py::test_cli_validate_success` | `assert 1 == 0` (`G0` failed: `Baseline regression suite failed on clean checkout.`) | `build_gate_subprocess_environment()` injects `Git\usr\bin` (`cat.exe`), causing 15 Click `test_echo_via_pager` failures (`0xC0000022`) | CONFIRMED ENVIRONMENT ISSUE / CONFIRMED CODE DEFECT (defensive check) / TEST DESIGN DEFECT | High |
| `test_validation_cli.py::test_cli_validate_json_flag` | `assert 1 == 0` (`G0` failed) | Same `cat.exe` MSYS2 crash in `G0` | CONFIRMED ENVIRONMENT ISSUE / CONFIRMED CODE DEFECT (defensive check) / TEST DESIGN DEFECT | High |
| `test_validation_cli.py::test_cli_validate_enable_blind_solver_fails_closed_without_docker` | `assert 'INFRASTRUCTURE_ERROR' == 'DOCKER_ERROR'` | `G0` failed first (`cat.exe` `0xC0000022`), causing `G4` to `BLOCKED` on `G0` prerequisite instead of reaching Docker check | CONFIRMED ENVIRONMENT ISSUE / TEST DESIGN DEFECT | High |
| `test_validation_engine.py::test_engine_validate_all_structure` | `assert 0 == 1` (`passed_tasks_count == 0`, `G0` failed) | Same `cat.exe` MSYS2 crash in `G0` | CONFIRMED ENVIRONMENT ISSUE / CONFIRMED CODE DEFECT (defensive check) / TEST DESIGN DEFECT | High |

---

## 4. G4 Investigation (14 Failures)

### Reproduction Command
```powershell
.venv\Scripts\python.exe -m pytest -v --tb=short tests/unit/validation/test_g4_linux_preflight.py
```
Result: **14 failed in 4.59s** (100% consistent with full suite run).

### Evidence
1. In `tests/unit/validation/test_g4_linux_preflight.py` (lines 21–38), `_find_bash()` checks `C:\Program Files\Git\bin\bash.exe` and returns it because `candidate.is_file()` is `True`.
2. Every test invokes `subprocess.run([str(bash_path), ...])`.
3. `bash.exe` immediately aborts before executing `scripts/preflight_g4_linux.sh` with exit code `3221225794` (`0xC0000022`, `STATUS_ACCESS_DENIED`):
   ```
   0 [main] bash (...) C:\Program Files\Git\bin\..\usr\bin\bash.exe: *** fatal error - NtCreateDirectoryObject(\BaseNamedObjects\msys-2.0S5-1888ae32e00d56aa): 0xC0000022
   ```
4. **Conclusion:** `scripts/preflight_g4_linux.sh` itself was never reached. The failure is an **MSYS2 Windows sandbox permission restriction**, compounded by `_find_bash()` not probing whether `bash.exe` can actually execute (`bash -c true`) before returning it (unlike missing-bash hosts where it calls `pytest.skip`).

---

## 5. G0 / Validation Investigation (4 Failures)

### Reproduction Command
```powershell
.venv\Scripts\python.exe -m pytest -v --tb=short tests/unit/validation/test_validation_cli.py tests/unit/validation/test_validation_engine.py
```
Result: **4 failed, 16 passed in 106.93s** (100% consistent with full suite run).

### Evidence & Step-by-Step Verification
1. **Intake & `python_bin` ruled out:**
   - `workspace/intake/click` exists at exact pinned commit `934813e4d421071a1b3db3973c02fe2721359a6e` (`is_working_tree_clean` ignores `provenance.json`).
   - `cli.py:1325` passes `python_bin=sys.executable if cfg.python_bin == "python" else cfg.python_bin`, and `QualityValidationEngine.__init__` (`engine.py:70`) defaults to `sys.executable`.
2. **Direct Click baseline run passes:**
   Running Click's test suite directly from `workspace\intake\click` with `PYTHONPATH=src` and `.venv\Scripts\python.exe` (without `Git\usr\bin` on `PATH`) produced:
   `637 passed, 12 skipped, 1 xfailed in 3.80s`.
3. **Diagnostic `QualityValidationEngine` run reveals exact `G0` failure:**
   Running `QualityValidationEngine(workspace_root=Path('.')).validate_all(task_filter='click_deprecation_metadata')` captured `G0` failing with:
   `15 failed, 622 passed, 12 skipped, 1 xfailed in 7.15s` — specifically `tests/test_utils.py::test_echo_via_pager[...cat...]`.
4. **Root Cause in `build_gate_subprocess_environment()` (`src/task_factory/validation/gates/base.py:111-115`):**
   ```python
   if platform.system() == "Windows" and not shutil.which("cat", path=env.get("PATH")):
       git_usr_bin = Path(os.environ.get("ProgramFiles", "C:\\Program Files")) / "Git" / "usr" / "bin"
       if (git_usr_bin / "cat.exe").is_file():
           cur_path = env.get("PATH", "")
           env["PATH"] = str(git_usr_bin.resolve()) + os.pathsep + cur_path
   ```
   Direct probe of `& "C:\Program Files\Git\usr\bin\cat.exe" --version` in this environment produced:
   `fatal error - NtCreateDirectoryObject(\BaseNamedObjects\msys-2.0S5-1888ae32e00d56aa): 0xC0000022` (exit code `-1073741502`).
   Because `build_gate_subprocess_environment()` only checks `(git_usr_bin / "cat.exe").is_file()` without verifying `cat.exe` can run, it injects a broken MSYS2 binary into `PATH`, causing Click's `test_echo_via_pager` to fail when `cat` is present but non-functional (whereas without `cat` on `PATH`, Click's tests pass `637/637`).
5. **Cascade into `test_cli_validate_enable_blind_solver_fails_closed_without_docker`:**
   `test_validation_cli.py:286-311` tests `G4` missing-Docker behavior (`DOCKER_ERROR`), but runs full `main(["validate", ...])` without isolating `G0`. When `G0` fails, `G4`'s `check_prerequisites` returns `BLOCKED` (`INFRASTRUCTURE_ERROR`: `Prerequisite gate 'G0' did not pass`) before `BlindSolverValidationGate.run_gate()` is ever called.
6. **Note on `test_cli_validate_enable_mutation_testing_and_default_not_run`:**
   This test (`test_validation_cli.py:137-284`) uses a synthetic mini-Click repo in `tmp_path` (no `test_echo_via_pager`), which is why it **passed**!

---

## 6. Root Cause Classification

- **14 G4 Preflight Failures (`test_g4_linux_preflight.py`):**
  - Primary: **CONFIRMED ENVIRONMENT ISSUE** (Windows sandbox blocks MSYS2 `NtCreateDirectoryObject` with `0xC0000022`).
  - Secondary: **TEST DESIGN DEFECT** (`_find_bash()` checks `.is_file()` without verifying `bash.exe` can execute).
- **3 G0 Validation Failures (`test_cli_validate_success`, `test_cli_validate_json_flag`, `test_engine_validate_all_structure`):**
  - Primary: **CONFIRMED ENVIRONMENT ISSUE** (MSYS2 `cat.exe` blocked with `0xC0000022`).
  - Secondary: **CONFIRMED CODE DEFECT** (`build_gate_subprocess_environment()` in `src/task_factory/validation/gates/base.py:111-115` injects `Git\usr\bin` based solely on `cat.exe.is_file()` without checking executability) and **TEST DESIGN DEFECT** (unit tests depend on live `workspace/intake/click` + 650-test Click suite).
- **1 G4/CLI Failure (`test_cli_validate_enable_blind_solver_fails_closed_without_docker`):**
  - Primary: **CONFIRMED ENVIRONMENT ISSUE** (triggered by `G0` failing above).
  - Secondary: **TEST DESIGN DEFECT** (unit test for `G4` missing-Docker `DOCKER_ERROR` depends on live `G0` passing instead of using a mocked/isolated `G0` or mini `tmp_path` repo).

---

## 7. Recommended Fixes (Not Implemented)

1. **`src/task_factory/validation/gates/base.py` (`build_gate_subprocess_environment`):**
   - *Minimum fix:* Before prepending `Git\usr\bin` to `PATH`, probe `cat.exe --version` (or `shutil.which` + quick subprocess check with `returncode == 0`). Only prepend `Git\usr\bin` if `cat.exe` actually executes cleanly.
   - *Side effects:* When MSYS2 is blocked, `cat` is omitted from `PATH` (matching standard Windows without `Git\usr\bin` on `PATH`), so Click's `test_echo_via_pager` exercises its Windows fallback cleanly (`637 passed`).
   - *Regression tests:* Unit test mocking `cat.exe` failing with non-zero exit code to verify `Git\usr\bin` is not prepended.
2. **`tests/unit/validation/test_g4_linux_preflight.py` (`_find_bash`):**
   - *Minimum fix:* After locating `bash.exe`, run `subprocess.run([str(candidate), "-c", "true"], ...)` and call `pytest.skip("Git Bash cannot initialize in this environment")` if `returncode != 0`.
   - *Side effects:* Tests skip cleanly in restricted Windows sandboxes while still running normally on Linux CI and unrestricted Windows hosts.
   - *Regression tests:* Verify preflight tests still run and pass on Linux CI (`tests/ci/`).
3. **`tests/unit/validation/test_validation_cli.py` (`test_cli_validate_enable_blind_solver_fails_closed_without_docker`):**
   - *Minimum fix:* Isolate the test using a `tmp_path` mini-repo (like `test_cli_validate_enable_mutation_testing_and_default_not_run`) or mock `G0` so `G4` Docker-missing behavior is tested independently of `workspace/intake/click`.
   - *Side effects:* Faster, deterministic unit test independent of host `workspace/intake`.

---

## 8. Final Test Status (Observed Executions)

- **Full Baseline (`tests/unit` + `tests/ci/test_workflow_verifier.py`):** `494 passed, 1 skipped, 18 failed` (6m 28s).
- **Targeted G4 Preflight (`test_g4_linux_preflight.py`):** `0 passed, 14 failed` (4.59s) — all 14 blocked by MSYS2 `bash.exe` `0xC0000022`.
- **Targeted Validation CLI & Engine (`test_validation_cli.py`, `test_validation_engine.py`):** `16 passed, 4 failed` (1m 46s) — all 4 blocked by `G0` -> MSYS2 `cat.exe` `0xC0000022`.
- **Direct Click Baseline (`workspace/intake/click/tests`, without `Git\usr\bin` on `PATH`):** `637 passed, 12 skipped, 1 xfailed` (3.80s).
- **CLI Config Validation (`PYTHONPATH=src` + `.venv\Scripts\python.exe -m task_factory.cli config validate`):** Passed (`exit 0`).

---

## 9. Recommended Next Action

Make the smallest safe fix first: update `build_gate_subprocess_environment()` in `src/task_factory/validation/gates/base.py` to verify `cat.exe` actually executes before prepending `C:\Program Files\Git\usr\bin` to `PATH`. That single 4-line guard resolves all 4 `G0`/validation failures immediately without weakening any gate or test assertion.
