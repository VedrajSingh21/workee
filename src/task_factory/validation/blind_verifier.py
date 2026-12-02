"""
Independent host-verified pytest node execution reporting and outcome classification
for G4 Blind Solver validation (P0-2, P1-4).

Note on residual single-interpreter boundary:
In-process Python API tests (for example Click unit tests importing `click`) execute
candidate code inside the same Python process as pytest. Within one interpreter process,
arbitrary memory/frame inspection by imported module code cannot be cryptographically
prevented. G4 enforces offline execution, frozen Phase 1->2 diffs, separate Phase 2A/2B
containers, and structured per-nodeid session/phase completion checks to detect premature
`os._exit(0)` / fake stdout spoofing.
"""

from __future__ import annotations

import ast
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .models import FailureClassification, GateState


@dataclass(frozen=True)
class ExpectedTestInventory:
    """Host-discovered test expectations from authoritative private feature tests."""

    test_files: Tuple[str, ...]
    expected_ast_targets: Tuple[str, ...]  # e.g. ("test_duration_type.py::test_valid", ...)
    expected_nodeids: Optional[Tuple[str, ...]] = None

    @property
    def target_count(self) -> int:
        if self.expected_nodeids is not None:
            return len(self.expected_nodeids)
        return len(self.expected_ast_targets)


@dataclass(frozen=True)
class Phase2VerificationOutcome:
    """Authoritative host-derived verification result across Phase 2A and Phase 2B."""

    g4_outcome: str  # SOLVED, PARTIALLY_SOLVED, NOT_SOLVED, SECURITY_VIOLATION, TIMEOUT, INVALID_OUTPUT, INFRASTRUCTURE_ERROR
    gate_state: GateState
    failure_classification: FailureClassification
    reward: Optional[float]
    failure_message: Optional[str]
    feature_expected_count: int
    feature_passed_count: int
    regression_passed: bool
    private_diagnostics: Dict[str, Any] = field(default_factory=dict)


def _strip_parametrize_suffix(nodeid: str) -> str:
    """Extracts 'file_basename::QualName' from a pytest nodeid, stripping parametrize '[...]'."""
    parts = nodeid.split("::", 1)
    file_part = posixpath.basename(parts[0].replace("\\", "/"))
    if len(parts) == 1:
        return file_part
    rest = parts[1].split("[", 1)[0]
    return f"{file_part}::{rest}"


def discover_expected_test_targets(
    tests_dir: Path,
    *,
    expected_nodeids: Optional[Sequence[str]] = None,
) -> ExpectedTestInventory:
    """
    Statically inspects authoritative feature test files via Python AST to enumerate
    every expected test target (top-level and class methods) without executing untrusted code.
    """
    if not tests_dir.is_dir():
        raise FileNotFoundError(f"Authoritative tests directory not found: {tests_dir}")

    test_files: List[str] = []
    targets: List[str] = []

    for path in sorted(tests_dir.iterdir()):
        if not path.is_file():
            continue
        if not (path.name.startswith("test_") or path.name.endswith("_test.py")) or not path.name.endswith(".py"):
            continue
        test_files.append(path.name)
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=path.name)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                targets.append(f"{path.name}::{node.name}")
            elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub.name.startswith("test"):
                        targets.append(f"{path.name}::{node.name}::{sub.name}")

    norm_nodeids: Optional[Tuple[str, ...]] = None
    if expected_nodeids is not None:
        norm_nodeids = tuple(n.strip() for n in expected_nodeids if n and n.strip())

    return ExpectedTestInventory(
        test_files=tuple(test_files),
        expected_ast_targets=tuple(targets),
        expected_nodeids=norm_nodeids,
    )


def evaluate_node_report(
    report_data: Optional[Dict[str, Any]],
    inventory: ExpectedTestInventory,
    *,
    process_exit_code: Optional[int],
    timed_out: bool = False,
) -> Dict[str, Any]:
    """
    Validates a structured Phase 2A/2B node report dictionary against expected targets.
    Detects `os._exit(0)` fake-stdout spoofing, incomplete runs, skipped tests, and collection failures.
    """
    if timed_out:
        return {
            "status": "TIMEOUT",
            "expected_count": inventory.target_count,
            "passed_count": 0,
            "reason": "Verification execution exceeded wall-clock timeout.",
            "node_failures": [],
        }

    if not isinstance(report_data, dict):
        # Crucially detects `os._exit(0)` during import before pytest writes node_report.json
        return {
            "status": "SECURITY_VIOLATION",
            "expected_count": inventory.target_count,
            "passed_count": 0,
            "reason": (
                f"Structured pytest node report is missing or malformed (process exit_code={process_exit_code}); "
                "possible premature exit or spoofed stdout."
            ),
            "node_failures": [],
        }

    session_finished = report_data.get("session_finished") is True
    exitstatus = report_data.get("exitstatus")
    collection_errors = report_data.get("collection_errors") or []
    collected_nodeids = report_data.get("collected_nodeids") or []
    node_outcomes = report_data.get("node_outcomes") or {}

    if not session_finished or type(exitstatus) is not int:
        return {
            "status": "SECURITY_VIOLATION",
            "expected_count": inventory.target_count,
            "passed_count": 0,
            "reason": "Pytest session did not reach pytest_sessionfinish cleanly (possible os._exit spoof).",
            "node_failures": [],
        }

    if collection_errors:
        return {
            "status": "COLLECTION_ERROR",
            "expected_count": inventory.target_count,
            "passed_count": 0,
            "reason": f"Pytest collection failed with {len(collection_errors)} error(s).",
            "node_failures": list(collection_errors),
        }

    if not collected_nodeids:
        return {
            "status": "SECURITY_VIOLATION",
            "expected_count": inventory.target_count,
            "passed_count": 0,
            "reason": "Zero test items were collected during verification.",
            "node_failures": [],
        }

    # Check exact nodeids if expected_nodeids inventory is known
    normalized_by_stem: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
    for nid in collected_nodeids:
        stem = _strip_parametrize_suffix(nid)
        normalized_by_stem.setdefault(stem, []).append((nid, node_outcomes.get(nid) or {}))

    missing_targets: List[str] = []
    incomplete_nodes: List[str] = []
    passed_targets = 0
    failed_nodes: List[Dict[str, Any]] = []

    if inventory.expected_nodeids is not None:
        collected_set = set(collected_nodeids)
        for exp_nid in inventory.expected_nodeids:
            if exp_nid not in collected_set:
                # Try normalized file_basename::qualname match if mount prefix differs (/verifier_tests/...)
                exp_stem = _strip_parametrize_suffix(exp_nid)
                exp_suffix = exp_nid.split("::", 1)[1] if "::" in exp_nid else exp_nid
                matched = [
                    (nid, outcome)
                    for nid, outcome in normalized_by_stem.get(exp_stem, [])
                    if (nid.split("::", 1)[1] if "::" in nid else nid) == exp_suffix
                ]
            else:
                matched = [(exp_nid, node_outcomes.get(exp_nid) or {})]

            if not matched:
                missing_targets.append(exp_nid)
                continue
            nid, outcome = matched[0]
            setup_ok = outcome.get("setup") == "passed"
            call_ok = outcome.get("call") == "passed"
            teardown_ok = outcome.get("teardown") in ("passed", None)
            if not outcome or "call" not in outcome:
                incomplete_nodes.append(nid)
            elif setup_ok and call_ok and teardown_ok:
                passed_targets += 1
            else:
                failed_nodes.append({"nodeid": nid, "outcome": outcome})
    else:
        for ast_target in inventory.expected_ast_targets:
            matched_nodes = normalized_by_stem.get(ast_target, [])
            if not matched_nodes:
                missing_targets.append(ast_target)
                continue
            all_target_nodes_passed = True
            for nid, outcome in matched_nodes:
                setup_ok = outcome.get("setup") == "passed"
                call_ok = outcome.get("call") == "passed"
                teardown_ok = outcome.get("teardown") in ("passed", None)
                if not outcome or "call" not in outcome:
                    incomplete_nodes.append(nid)
                    all_target_nodes_passed = False
                elif not (setup_ok and call_ok and teardown_ok):
                    failed_nodes.append({"nodeid": nid, "outcome": outcome})
                    all_target_nodes_passed = False
            if all_target_nodes_passed:
                passed_targets += 1

    if missing_targets or incomplete_nodes:
        return {
            "status": "SECURITY_VIOLATION",
            "expected_count": inventory.target_count,
            "passed_count": passed_targets,
            "reason": (
                f"Expected test targets missing ({len(missing_targets)}) or did not complete call phase "
                f"({len(incomplete_nodes)}) while exitstatus={exitstatus}."
            ),
            "missing_targets": missing_targets,
            "incomplete_nodes": incomplete_nodes,
            "node_failures": failed_nodes,
        }

    # Check if any non-failed run ended non-zero or failed any individual node
    if failed_nodes or exitstatus != 0:
        return {
            "status": "FAILED",
            "expected_count": inventory.target_count,
            "passed_count": passed_targets,
            "reason": f"Feature verification had {len(failed_nodes)} failing test(s) (exitstatus={exitstatus}).",
            "node_failures": failed_nodes,
        }

    if inventory.target_count == 0 or passed_targets < inventory.target_count:
        return {
            "status": "SECURITY_VIOLATION",
            "expected_count": inventory.target_count,
            "passed_count": passed_targets,
            "reason": "Passed target count is below expected authoritative count.",
            "node_failures": failed_nodes,
        }

    return {
        "status": "ALL_PASSED",
        "expected_count": inventory.target_count,
        "passed_count": passed_targets,
        "reason": "All expected test targets completed setup/call/teardown with outcome=passed.",
        "node_failures": [],
    }


def evaluate_phase2b_regression_report(
    report_data: Optional[Dict[str, Any]],
    *,
    process_exit_code: Optional[int],
    timed_out: bool = False,
) -> Dict[str, Any]:
    """Validates Phase 2B baseline regression node report from its separate clean container."""
    if timed_out:
        return {"status": "TIMEOUT", "passed": False, "reason": "Phase 2B baseline regression timed out."}
    if not isinstance(report_data, dict):
        return {
            "status": "SECURITY_VIOLATION",
            "passed": False,
            "reason": f"Missing Phase 2B node report (exit_code={process_exit_code}); possible premature exit.",
        }
    if report_data.get("session_finished") is not True:
        return {
            "status": "SECURITY_VIOLATION",
            "passed": False,
            "reason": "Phase 2B pytest session did not reach pytest_sessionfinish.",
        }
    if report_data.get("collection_errors"):
        return {
            "status": "FAILED",
            "passed": False,
            "reason": "Phase 2B baseline collection errors detected.",
        }
    collected = report_data.get("collected_nodeids") or []
    outcomes = report_data.get("node_outcomes") or {}
    exitstatus = report_data.get("exitstatus")
    if not collected or type(exitstatus) is not int or exitstatus != 0:
        return {
            "status": "FAILED",
            "passed": False,
            "reason": f"Phase 2B baseline regression failed (exitstatus={exitstatus}, collected={len(collected)}).",
        }
    for nid in collected:
        rec = outcomes.get(nid) or {}
        if rec.get("setup") != "passed" or rec.get("call") not in ("passed", "skipped"):
            return {
                "status": "FAILED",
                "passed": False,
                "reason": f"Baseline test '{nid}' failed regression check.",
            }
    return {
        "status": "ALL_PASSED",
        "passed": True,
        "collected_count": len(collected),
        "reason": f"All {len(collected)} baseline regression nodeids passed.",
    }


def combine_phase2_outcomes(
    feature_eval: Dict[str, Any],
    regression_eval: Optional[Dict[str, Any]],
    *,
    isolation_tier: str,
) -> Phase2VerificationOutcome:
    """
    Combines Phase 2A and Phase 2B host evaluations into the authoritative G4 outcome
    strictly obeying precedence and certification rules.
    """
    feat_status = feature_eval.get("status", "FAILED")
    expected_count = int(feature_eval.get("expected_count", 0))
    passed_count = int(feature_eval.get("passed_count", 0))

    if feat_status == "SECURITY_VIOLATION":
        return Phase2VerificationOutcome(
            g4_outcome="SECURITY_VIOLATION",
            gate_state=GateState.FAIL,
            failure_classification=FailureClassification.INTEGRITY_FAILURE,
            reward=0.0,
            failure_message=feature_eval.get("reason", "Phase 2A security integrity violation."),
            feature_expected_count=expected_count,
            feature_passed_count=passed_count,
            regression_passed=False,
            private_diagnostics={"feature": feature_eval, "regression": regression_eval},
        )

    if feat_status == "TIMEOUT":
        return Phase2VerificationOutcome(
            g4_outcome="TIMEOUT",
            gate_state=GateState.FAIL,
            failure_classification=FailureClassification.TIMEOUT,
            reward=0.0,
            failure_message=feature_eval.get("reason", "Phase 2A timed out."),
            feature_expected_count=expected_count,
            feature_passed_count=passed_count,
            regression_passed=False,
            private_diagnostics={"feature": feature_eval, "regression": regression_eval},
        )

    if feat_status == "COLLECTION_ERROR":
        return Phase2VerificationOutcome(
            g4_outcome="NOT_SOLVED",
            gate_state=GateState.FAIL,
            failure_classification=FailureClassification.COLLECTION_ERROR,
            reward=0.0,
            failure_message=feature_eval.get("reason", "Feature test collection failed."),
            feature_expected_count=expected_count,
            feature_passed_count=passed_count,
            regression_passed=False,
            private_diagnostics={"feature": feature_eval, "regression": regression_eval},
        )

    if regression_eval is not None and regression_eval.get("status") == "SECURITY_VIOLATION":
        return Phase2VerificationOutcome(
            g4_outcome="SECURITY_VIOLATION",
            gate_state=GateState.FAIL,
            failure_classification=FailureClassification.INTEGRITY_FAILURE,
            reward=0.0,
            failure_message=regression_eval.get("reason", "Phase 2B integrity violation."),
            feature_expected_count=expected_count,
            feature_passed_count=passed_count,
            regression_passed=False,
            private_diagnostics={"feature": feature_eval, "regression": regression_eval},
        )

    if regression_eval is not None and regression_eval.get("status") == "TIMEOUT":
        return Phase2VerificationOutcome(
            g4_outcome="TIMEOUT",
            gate_state=GateState.FAIL,
            failure_classification=FailureClassification.TIMEOUT,
            reward=0.0,
            failure_message=regression_eval.get("reason", "Phase 2B baseline regression timed out."),
            feature_expected_count=expected_count,
            feature_passed_count=passed_count,
            regression_passed=False,
            private_diagnostics={"feature": feature_eval, "regression": regression_eval},
        )

    reg_passed = bool(regression_eval and regression_eval.get("passed"))

    if feat_status == "ALL_PASSED":
        if not reg_passed:
            return Phase2VerificationOutcome(
                g4_outcome="PARTIALLY_SOLVED",
                gate_state=GateState.FAIL,
                failure_classification=FailureClassification.REGRESSION_FAILURE,
                reward=0.0,
                failure_message=(regression_eval or {}).get("reason", "Baseline regression suite failed."),
                feature_expected_count=expected_count,
                feature_passed_count=passed_count,
                regression_passed=False,
                private_diagnostics={"feature": feature_eval, "regression": regression_eval},
            )
        if isolation_tier != "docker_isolated":
            return Phase2VerificationOutcome(
                g4_outcome="INFRASTRUCTURE_ERROR",
                gate_state=GateState.BLOCKED,
                failure_classification=FailureClassification.DOCKER_ERROR,
                reward=None,
                failure_message="Authoritative PASS is permitted only under verified Linux Docker isolation.",
                feature_expected_count=expected_count,
                feature_passed_count=passed_count,
                regression_passed=True,
                private_diagnostics={"feature": feature_eval, "regression": regression_eval},
            )
        return Phase2VerificationOutcome(
            g4_outcome="SOLVED",
            gate_state=GateState.PASS,
            failure_classification=FailureClassification.NONE,
            reward=1.0,
            failure_message=None,
            feature_expected_count=expected_count,
            feature_passed_count=passed_count,
            regression_passed=True,
            private_diagnostics={"feature": feature_eval, "regression": regression_eval},
        )

    if passed_count > 0:
        return Phase2VerificationOutcome(
            g4_outcome="PARTIALLY_SOLVED",
            gate_state=GateState.FAIL,
            failure_classification=FailureClassification.ASSERTION_FAILURE,
            reward=0.0,
            failure_message=f"Blind solver passed {passed_count}/{expected_count} expected feature target(s).",
            feature_expected_count=expected_count,
            feature_passed_count=passed_count,
            regression_passed=reg_passed,
            private_diagnostics={"feature": feature_eval, "regression": regression_eval},
        )

    return Phase2VerificationOutcome(
        g4_outcome="NOT_SOLVED",
        gate_state=GateState.FAIL,
        failure_classification=FailureClassification.ASSERTION_FAILURE,
        reward=0.0,
        failure_message=feature_eval.get("reason", "Blind solver passed 0 expected feature targets."),
        feature_expected_count=expected_count,
        feature_passed_count=0,
        regression_passed=reg_passed,
        private_diagnostics={"feature": feature_eval, "regression": regression_eval},
    )


PYTEST_NODE_DRIVER_SCRIPT = '''"""Host-injected structured node-level pytest verifier driver (read-only)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
import pytest


class _StructuredNodePlugin:
    def __init__(self) -> None:
        self.collected_nodeids = []
        self.collection_errors = []
        self.node_outcomes = {}
        self.session_finished = False
        self.exitstatus = None
        self._raw_to_canonical = {}

    @staticmethod
    def _canonical_nodeid(nodeid: str, fspath: object) -> str:
        if "::" in nodeid:
            prefix, rest = nodeid.split("::", 1)
        else:
            prefix, rest = nodeid, ""
        fname = os.path.basename(str(fspath)) if fspath else ""
        if not fname and prefix:
            fname = prefix.replace("\\\\", "/").rsplit("/", 1)[-1]
        return f"{fname}::{rest}" if rest else (fname or nodeid)

    def pytest_collection_modifyitems(self, session, config, items):
        canonical_list = []
        for item in items:
            loc = getattr(item, "location", None)
            loc_file = loc[0] if isinstance(loc, tuple) and loc else None
            cid = self._canonical_nodeid(
                item.nodeid,
                getattr(item, "path", None) or getattr(item, "fspath", None) or loc_file,
            )
            self._raw_to_canonical[item.nodeid] = cid
            canonical_list.append(cid)
        self.collected_nodeids = canonical_list

    def pytest_collectreport(self, report):
        if report.failed:
            loc = getattr(report, "location", None)
            loc_file = loc[0] if isinstance(loc, tuple) and loc else None
            cid = self._raw_to_canonical.get(report.nodeid) or self._canonical_nodeid(
                getattr(report, "nodeid", ""), getattr(report, "fspath", None) or loc_file
            )
            self.collection_errors.append({
                "nodeid": cid,
                "longrepr": str(getattr(report, "longrepr", ""))[:4000],
            })

    def pytest_runtest_logreport(self, report):
        loc = getattr(report, "location", None)
        loc_file = loc[0] if isinstance(loc, tuple) and loc else None
        cid = self._raw_to_canonical.get(report.nodeid) or self._canonical_nodeid(
            report.nodeid, getattr(report, "fspath", None) or loc_file
        )
        rec = self.node_outcomes.setdefault(cid, {})
        rec[report.when] = report.outcome
        if report.failed:
            rec[f"{report.when}_longrepr"] = str(getattr(report, "longrepr", ""))[:4000]

    def pytest_sessionfinish(self, session, exitstatus):
        self.session_finished = True
        self.exitstatus = int(exitstatus)


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print("Usage: pytest_node_driver.py <report_json_path> <pytest_args...>", file=sys.stderr)
        return 2
    report_path = Path(argv[1])
    pytest_args = argv[2:]
    # In isolated mode (-I), ensure the mounted repository src/ precedes any environment site-packages
    root_dir = None
    for idx, arg in enumerate(pytest_args):
        if arg.startswith("--rootdir="):
            root_dir = Path(arg.split("=", 1)[1])
            break
        if arg == "--rootdir" and idx + 1 < len(pytest_args):
            root_dir = Path(pytest_args[idx + 1])
            break
    if root_dir is not None:
        src_dir = root_dir / "src"
        if src_dir.is_dir():
            sys.path.insert(0, str(src_dir))
    plugin = _StructuredNodePlugin()
    exit_code = int(pytest.main(pytest_args, plugins=[plugin]))
    payload = {
        "schema_version": "1.0",
        "session_finished": plugin.session_finished,
        "exitstatus": plugin.exitstatus if plugin.exitstatus is not None else exit_code,
        "collected_nodeids": plugin.collected_nodeids,
        "collection_errors": plugin.collection_errors,
        "node_outcomes": plugin.node_outcomes,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = report_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp_path, report_path)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
'''
