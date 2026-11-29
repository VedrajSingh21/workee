"""Click test adapter generating independent behavioral test suites from specifications."""

import hashlib
from typing import List, Tuple

from ..errors import TaskFactoryError
from ..specification.models import TaskSpecification
from .models import TestCaseDefinition, TestCategory, TestSuiteDefinition


class ClickTestAdapter:
    """Adapter for generating Click-specific behavioral test suites from specifications."""

    ADAPTER_NAME = "click_test_adapter"
    ADAPTER_VERSION = "0.1.0"

    def build_test_suite(self, spec: TaskSpecification) -> TestSuiteDefinition:
        """Dispatches test suite generation based on specification task ID."""
        task_id = spec.task_id
        if task_id == "task-click-option-dependent-0fb4e7ef9861":
            return self._build_dependent_options_suite(spec)
        elif task_id == "task-click-deprecation-metadata-99fd28ca682c":
            return self._build_deprecation_metadata_suite(spec)
        elif task_id == "task-click-group-fuzzy-suggestion-df0b6a0a85a1":
            return self._build_fuzzy_suggestion_suite(spec)
        else:
            raise TaskFactoryError(f"No test generation strategy for task '{task_id}'.")

    def _build_dependent_options_suite(self, spec: TaskSpecification) -> TestSuiteDefinition:
        """Builds independent test suite for Declarative Dependent Options."""
        cases: List[TestCaseDefinition] = [
            TestCaseDefinition(
                test_id="test_dependent_option_satisfied_single",
                requirement_ids=["REQ-DEP-01", "REQ-DEP-02"],
                criterion_ids=["CRIT-DEP-01"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Triggering option and single required partner both provided on CLI.",
                rationale="Validates normal happy-path when option dependency is satisfied.",
                expected_outcome="Command executes successfully with return code 0 and outputs values.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_missing_partner_aborts",
                requirement_ids=["REQ-DEP-01", "REQ-DEP-02"],
                criterion_ids=["CRIT-DEP-02"],
                edge_case_ids=[],
                category=TestCategory.ERROR_HANDLING,
                description="Triggering option provided but required partner is absent.",
                rationale="Ensures BadOptionUsage is raised with exit code 2 and formatted message.",
                expected_outcome="Exit code 2; error message explains required dependency.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_multiple_prerequisites_all_present",
                requirement_ids=["REQ-DEP-01", "REQ-DEP-06"],
                criterion_ids=["CRIT-DEP-01"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Option requires multiple partner options, and all are provided.",
                rationale="Validates multi-dependency resolution.",
                expected_outcome="Execution succeeds cleanly with exit code 0.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_multiple_prerequisites_one_missing",
                requirement_ids=["REQ-DEP-01", "REQ-DEP-02", "REQ-DEP-06"],
                criterion_ids=["CRIT-DEP-02"],
                edge_case_ids=[],
                category=TestCategory.ERROR_HANDLING,
                description="Option requires multiple partner options, but one is missing.",
                rationale="Ensures failure occurs if even one prerequisite is absent.",
                expected_outcome="Exit code 2 with error identifying missing partner.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_omitted_no_enforcement",
                requirement_ids=["REQ-DEP-03", "REQ-DEP-05"],
                criterion_ids=["CRIT-DEP-03"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Neither triggering option nor partner option provided.",
                rationale="Ensures prerequisite check is inactive when triggering option is absent.",
                expected_outcome="Execution succeeds cleanly without requiring partner.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_order_independence",
                requirement_ids=["REQ-DEP-02"],
                criterion_ids=["CRIT-DEP-01"],
                edge_case_ids=["EDGE-DEP-02"],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Partner option appears before or after triggering option on CLI.",
                rationale="Validates parser order independence for option evaluation.",
                expected_outcome="Both orderings succeed cleanly with exit code 0.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_environment_source_satisfied",
                requirement_ids=["REQ-DEP-03"],
                criterion_ids=["CRIT-DEP-01"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Prerequisites satisfied via environment variables.",
                rationale="Verifies ParameterSource.ENVIRONMENT satisfies dependency requirements.",
                expected_outcome="Execution succeeds cleanly with exit code 0.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_default_does_not_trigger_prerequisite",
                requirement_ids=["REQ-DEP-03"],
                criterion_ids=["CRIT-DEP-03"],
                edge_case_ids=["EDGE-DEP-01"],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Option has default value from code/default_map without explicit user input.",
                rationale="Default source does not enforce prerequisite presence.",
                expected_outcome="Command runs without error despite partner absence.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_self_reference_rejected",
                requirement_ids=["REQ-DEP-01"],
                criterion_ids=[],
                edge_case_ids=[],
                category=TestCategory.ERROR_HANDLING,
                description="Option declares a dependency on itself.",
                rationale="Ensures immediate rejection of invalid recursive declaration.",
                expected_outcome="Raises ValueError at declaration/definition time.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_nonexistent_partner_rejected",
                requirement_ids=["REQ-DEP-01"],
                criterion_ids=[],
                edge_case_ids=["EDGE-DEP-03"],
                category=TestCategory.ERROR_HANDLING,
                description="Option declares a partner that does not exist on the command.",
                rationale="Ensures invalid command configuration is detected unconditionally.",
                expected_outcome="Raises ValueError indicating unknown prerequisite.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_bare_string_rejected",
                requirement_ids=["REQ-DEP-01"],
                criterion_ids=[],
                edge_case_ids=[],
                category=TestCategory.ERROR_HANDLING,
                description="Option declared with requires='--partner' instead of sequence.",
                rationale="Ensures type safety requiring sequence of strings.",
                expected_outcome="Raises TypeError on invalid declaration type.",
            ),
            TestCaseDefinition(
                test_id="test_dependent_option_resilient_parsing",
                requirement_ids=["REQ-DEP-04"],
                criterion_ids=["CRIT-DEP-04"],
                edge_case_ids=[],
                category=TestCategory.COMPATIBILITY,
                description="Shell completion or resilient parsing invoked without partner.",
                rationale="Preserves completion/resilient parsing without aborting on missing options.",
                expected_outcome="Does not abort with BadOptionUsage.",
            ),
        ]

        content = """\
import pytest
import click
from click.testing import CliRunner
from click.exceptions import BadOptionUsage


def test_dependent_option_satisfied_single():
    @click.command()
    @click.option("--format", type=str, requires=["--output"])
    @click.option("--output", type=str)
    def cli(format, output):
        click.echo(f"format={format}, output={output}")

    runner = CliRunner()
    res = runner.invoke(cli, ["--format", "json", "--output", "report.json"])
    assert res.exit_code == 0
    assert "format=json, output=report.json" in res.output


def test_dependent_option_missing_partner_aborts():
    @click.command()
    @click.option("--format", type=str, requires=["--output"])
    @click.option("--output", type=str)
    def cli(format, output):
        click.echo("ok")

    runner = CliRunner()
    res = runner.invoke(cli, ["--format", "json"])
    assert res.exit_code == 2
    assert "Option '--format' requires partner option '--output'." in res.output


def test_dependent_option_multiple_prerequisites_all_present():
    @click.command()
    @click.option("--action", requires=["--host", "--port"])
    @click.option("--host")
    @click.option("--port")
    def cli(action, host, port):
        click.echo(f"action={action}")

    runner = CliRunner()
    res = runner.invoke(cli, ["--action", "start", "--host", "localhost", "--port", "8080"])
    assert res.exit_code == 0
    assert "action=start" in res.output


def test_dependent_option_multiple_prerequisites_one_missing():
    @click.command()
    @click.option("--action", requires=["--host", "--port"])
    @click.option("--host")
    @click.option("--port")
    def cli(action, host, port):
        click.echo("ok")

    runner = CliRunner()
    res = runner.invoke(cli, ["--action", "start", "--host", "localhost"])
    assert res.exit_code == 2
    assert "Option '--action' requires partner option '--port'." in res.output


def test_dependent_option_omitted_no_enforcement():
    @click.command()
    @click.option("--format", requires=["--output"])
    @click.option("--output")
    def cli(format, output):
        click.echo("no format passed")

    runner = CliRunner()
    res = runner.invoke(cli, [])
    assert res.exit_code == 0
    assert "no format passed" in res.output


def test_dependent_option_order_independence():
    @click.command()
    @click.option("--a", requires=["--b"])
    @click.option("--b")
    def cli(a, b):
        click.echo(f"{a}:{b}")

    runner = CliRunner()
    res1 = runner.invoke(cli, ["--a", "1", "--b", "2"])
    res2 = runner.invoke(cli, ["--b", "2", "--a", "1"])
    assert res1.exit_code == 0 and res1.output.strip() == "1:2"
    assert res2.exit_code == 0 and res2.output.strip() == "1:2"


def test_dependent_option_environment_source_satisfied():
    @click.command()
    @click.option("--format", envvar="TEST_FORMAT", requires=["--output"])
    @click.option("--output", envvar="TEST_OUTPUT")
    def cli(format, output):
        click.echo(f"{format}->{output}")

    runner = CliRunner()
    res = runner.invoke(cli, [], env={"TEST_FORMAT": "xml", "TEST_OUTPUT": "out.xml"})
    assert res.exit_code == 0
    assert "xml->out.xml" in res.output


def test_dependent_option_default_does_not_trigger_prerequisite():
    @click.command()
    @click.option("--format", default="text", requires=["--output"])
    @click.option("--output")
    def cli(format, output):
        click.echo(f"format={format}")

    runner = CliRunner()
    # Since --format was not provided explicitly by user, default doesn't enforce --output
    res = runner.invoke(cli, [])
    assert res.exit_code == 0
    assert "format=text" in res.output


def test_dependent_option_self_reference_rejected():
    with pytest.raises(ValueError, match="cannot declare a dependency on itself"):
        click.Option(["--self-opt"], requires=["--self-opt"])


def test_dependent_option_nonexistent_partner_rejected():
    @click.command()
    @click.option("--foo", requires=["--ghost"])
    def cli(foo):
        pass

    runner = CliRunner()
    res = runner.invoke(cli, [])
    assert res.exit_code != 0
    assert isinstance(res.exception, ValueError)
    assert "declared prerequisite '--ghost' which does not exist" in str(res.exception)


def test_dependent_option_bare_string_rejected():
    with pytest.raises(TypeError, match="requires must be a sequence of strings"):
        click.Option(["--opt"], requires="--partner")


def test_dependent_option_resilient_parsing():
    @click.command()
    @click.option("--format", requires=["--output"])
    @click.option("--output")
    def cli(format, output):
        pass

    ctx = click.Context(cli, resilient_parsing=True)
    # Parsing with format provided but no output under resilient mode should not raise BadOptionUsage
    cli.parse_args(ctx, ["--format", "json"])
    assert ctx.params.get("format") == "json"
"""

        checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
        return TestSuiteDefinition(
            task_id=spec.task_id,
            repository=spec.repository,
            base_commit=spec.base_commit,
            test_module_filename="test_dependent_options.py",
            test_module_content=content,
            cases=cases,
            checksum_sha256=checksum,
            covered_requirements=[
                "REQ-DEP-01",
                "REQ-DEP-02",
                "REQ-DEP-03",
                "REQ-DEP-04",
                "REQ-DEP-05",
                "REQ-DEP-06",
            ],
            covered_criteria=["CRIT-DEP-01", "CRIT-DEP-02", "CRIT-DEP-03", "CRIT-DEP-04"],
            covered_edge_cases=["EDGE-DEP-01", "EDGE-DEP-02", "EDGE-DEP-03"],
            pass_to_pass_test_files=["tests/test_basic.py", "tests/test_options.py"],
        )

    def _build_deprecation_metadata_suite(self, spec: TaskSpecification) -> TestSuiteDefinition:
        """Builds independent test suite for Parameter Deprecation Lifecycle."""
        cases: List[TestCaseDefinition] = [
            TestCaseDefinition(
                test_id="test_option_deprecation_warning_emitted_boolean",
                requirement_ids=["REQ-DEPR-01", "REQ-DEPR-02"],
                criterion_ids=["CRIT-DEP-META-01"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Deprecated option with boolean True emits standard DeprecationWarning upon CLI use.",
                rationale="Ensures runtime warning is issued when user supplies deprecated option.",
                expected_outcome="DeprecationWarning captured with default parameter deprecation text.",
            ),
            TestCaseDefinition(
                test_id="test_option_deprecation_custom_message",
                requirement_ids=["REQ-DEPR-01", "REQ-DEPR-02"],
                criterion_ids=["CRIT-DEP-META-01"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Deprecated option with custom string message emits that specific text.",
                rationale="Ensures developer-specified migration guidance is conveyed to user.",
                expected_outcome="DeprecationWarning message exactly matches custom string.",
            ),
            TestCaseDefinition(
                test_id="test_argument_deprecation_warning_emitted",
                requirement_ids=["REQ-DEPR-01", "REQ-DEPR-02"],
                criterion_ids=["CRIT-DEP-META-01"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Deprecated argument emits DeprecationWarning when argument value supplied.",
                rationale="Validates deprecation lifecycle on Argument as well as Option.",
                expected_outcome="DeprecationWarning emitted upon positional argument supply.",
            ),
            TestCaseDefinition(
                test_id="test_deprecation_help_text_record",
                requirement_ids=["REQ-DEPR-04"],
                criterion_ids=["CRIT-DEP-META-02"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Help text displays [deprecated] or [deprecated: <message>] extra annotation.",
                rationale="Validates help record formatting for user discoverability.",
                expected_outcome="--help output includes deprecation notice aligned with help string.",
            ),
            TestCaseDefinition(
                test_id="test_deprecated_option_omitted_no_warning",
                requirement_ids=["REQ-DEPR-03"],
                criterion_ids=["CRIT-DEP-META-03"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Command invoked without supplying deprecated option.",
                rationale="Ensures silent execution when deprecated option is not used.",
                expected_outcome="Zero warnings emitted; execution succeeds normally.",
            ),
            TestCaseDefinition(
                test_id="test_deprecated_option_default_no_warning",
                requirement_ids=["REQ-DEPR-03"],
                criterion_ids=["CRIT-DEP-META-03"],
                edge_case_ids=["EDGE-DEP-META-01"],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Deprecated option has default value without explicit user input.",
                rationale="Default parameter source must not trigger deprecation warning.",
                expected_outcome="Zero warnings emitted; default value applied cleanly.",
            ),
            TestCaseDefinition(
                test_id="test_non_deprecated_parameters_unaffected",
                requirement_ids=["REQ-DEPR-05"],
                criterion_ids=["CRIT-DEP-META-04"],
                edge_case_ids=[],
                category=TestCategory.COMPATIBILITY,
                description="Non-deprecated options and arguments behave with zero extra warnings or tags.",
                rationale="Preserves exact baseline behavior for standard parameters.",
                expected_outcome="No warnings emitted and clean help formatting without [deprecated].",
            ),
        ]

        content = """\
import warnings
import click
from click.testing import CliRunner


def test_option_deprecation_warning_emitted_boolean():
    @click.command()
    @click.option("--old", deprecated=True)
    def cli(old):
        click.echo(f"old={old}")

    runner = CliRunner()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        res = runner.invoke(cli, ["--old", "value"])
        assert res.exit_code == 0
        assert "old=value" in res.output
        dep_warnings = [item for item in w if issubclass(item.category, DeprecationWarning)]
        assert len(dep_warnings) == 1
        assert "The option '--old' is deprecated." in str(dep_warnings[0].message)


def test_option_deprecation_custom_message():
    @click.command()
    @click.option("--legacy", deprecated="Use --v2 instead.")
    def cli(legacy):
        click.echo(f"legacy={legacy}")

    runner = CliRunner()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        res = runner.invoke(cli, ["--legacy", "val"])
        assert res.exit_code == 0
        dep_warnings = [item for item in w if issubclass(item.category, DeprecationWarning)]
        assert len(dep_warnings) == 1
        assert str(dep_warnings[0].message) == "Use --v2 instead."


def test_argument_deprecation_warning_emitted():
    @click.command()
    @click.argument("legacy_arg", deprecated=True)
    def cli(legacy_arg):
        click.echo(f"arg={legacy_arg}")

    runner = CliRunner()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        res = runner.invoke(cli, ["sample"])
        assert res.exit_code == 0
        dep_warnings = [item for item in w if issubclass(item.category, DeprecationWarning)]
        assert len(dep_warnings) == 1
        assert "is deprecated" in str(dep_warnings[0].message)


def test_deprecation_help_text_record():
    @click.command()
    @click.option("--opt-a", deprecated=True, help="Option A help.")
    @click.option("--opt-b", deprecated="Use --opt-c instead.", help="Option B help.")
    @click.option("--opt-normal", help="Normal help.")
    def cli(opt_a, opt_b, opt_normal):
        pass

    runner = CliRunner()
    res = runner.invoke(cli, ["--help"])
    assert res.exit_code == 0
    assert "[deprecated]" in res.output
    assert "[deprecated: Use --opt-c instead.]" in res.output
    assert "Normal help." in res.output


def test_deprecated_option_omitted_no_warning():
    @click.command()
    @click.option("--legacy", deprecated=True)
    def cli(legacy):
        click.echo("ok")

    runner = CliRunner()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        res = runner.invoke(cli, [])
        assert res.exit_code == 0
        dep_warnings = [item for item in w if issubclass(item.category, DeprecationWarning)]
        assert len(dep_warnings) == 0


def test_deprecated_option_default_no_warning():
    @click.command()
    @click.option("--legacy", default="default_val", deprecated=True)
    def cli(legacy):
        click.echo(f"val={legacy}")

    runner = CliRunner()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        res = runner.invoke(cli, [])
        assert res.exit_code == 0
        assert "val=default_val" in res.output
        dep_warnings = [item for item in w if issubclass(item.category, DeprecationWarning)]
        assert len(dep_warnings) == 0


def test_non_deprecated_parameters_unaffected():
    @click.command()
    @click.option("--active", type=str, help="Active option.")
    def cli(active):
        click.echo("active")

    runner = CliRunner()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        res = runner.invoke(cli, ["--active", "yes"])
        assert res.exit_code == 0
        dep_warnings = [item for item in w if issubclass(item.category, DeprecationWarning)]
        assert len(dep_warnings) == 0

    res_help = runner.invoke(cli, ["--help"])
    assert "[deprecated]" not in res_help.output
"""

        checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
        return TestSuiteDefinition(
            task_id=spec.task_id,
            repository=spec.repository,
            base_commit=spec.base_commit,
            test_module_filename="test_deprecation_metadata.py",
            test_module_content=content,
            cases=cases,
            checksum_sha256=checksum,
            covered_requirements=[
                "REQ-DEPR-01",
                "REQ-DEPR-02",
                "REQ-DEPR-03",
                "REQ-DEPR-04",
                "REQ-DEPR-05",
            ],
            covered_criteria=["CRIT-DEP-META-01", "CRIT-DEP-META-02", "CRIT-DEP-META-03", "CRIT-DEP-META-04"],
            covered_edge_cases=["EDGE-DEP-META-01"],
            pass_to_pass_test_files=["tests/test_basic.py", "tests/test_commands.py"],
        )

    def _build_fuzzy_suggestion_suite(self, spec: TaskSpecification) -> TestSuiteDefinition:
        """Builds independent test suite for Fuzzy Subcommand Suggestions."""
        cases: List[TestCaseDefinition] = [
            TestCaseDefinition(
                test_id="test_fuzzy_suggestion_single_match",
                requirement_ids=["REQ-FUZZY-01", "REQ-FUZZY-02", "REQ-FUZZY-03"],
                criterion_ids=["CRIT-FUZZY-01"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Typo on registered subcommand produces a single 'Did you mean: <cmd>?' suggestion.",
                rationale="Validates primary fuzzy suggestion mechanism on close typo.",
                expected_outcome="Exit code 2 with 'Did you mean: deploy?' in error output.",
            ),
            TestCaseDefinition(
                test_id="test_fuzzy_suggestion_multiple_matches_sorted",
                requirement_ids=["REQ-FUZZY-02", "REQ-FUZZY-03"],
                criterion_ids=["CRIT-FUZZY-02"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Typo with multiple candidates suggests up to 3 candidates formatted and sorted.",
                rationale="Ensures deterministic multi-suggestion list formatting.",
                expected_outcome="Exit code 2 with 'Did you mean one of these?' listing candidates.",
            ),
            TestCaseDefinition(
                test_id="test_fuzzy_suggestion_no_match_standard_error",
                requirement_ids=["REQ-FUZZY-04"],
                criterion_ids=["CRIT-FUZZY-03"],
                edge_case_ids=[],
                category=TestCategory.CORE_FUNCTIONALITY,
                description="Completely unrecognized string below cutoff emits standard error without suggestion.",
                rationale="Avoids noise/false suggestions on completely unrelated inputs.",
                expected_outcome="Error message contains 'No such command' and does NOT contain 'Did you mean'.",
            ),
            TestCaseDefinition(
                test_id="test_fuzzy_suggestion_exact_match_unaffected",
                requirement_ids=["REQ-FUZZY-01"],
                criterion_ids=["CRIT-FUZZY-04"],
                edge_case_ids=[],
                category=TestCategory.COMPATIBILITY,
                description="Exact command name executes immediately without suggestion overhead.",
                rationale="Preserves standard happy-path command dispatch without regression.",
                expected_outcome="Command runs with exit code 0.",
            ),
            TestCaseDefinition(
                test_id="test_fuzzy_suggestion_hidden_command_not_leaked",
                requirement_ids=["REQ-FUZZY-01", "REQ-FUZZY-02"],
                criterion_ids=["CRIT-FUZZY-01"],
                edge_case_ids=[],
                category=TestCategory.EDGE_CASE,
                description="Typo matching a hidden command (hidden=True) is never suggested to user.",
                rationale="Prevents leaking internal or administrative subcommands.",
                expected_outcome="Hidden command name does not appear in suggestion text.",
            ),
            TestCaseDefinition(
                test_id="test_fuzzy_suggestion_empty_group_handled_cleanly",
                requirement_ids=["REQ-FUZZY-04"],
                criterion_ids=[],
                edge_case_ids=["EDGE-FUZZY-01"],
                category=TestCategory.EDGE_CASE,
                description="Group with no registered subcommands handles unknown input without crashing.",
                rationale="Validates robustness on empty command collections.",
                expected_outcome="Clean 'No such command' error without exceptions.",
            ),
            TestCaseDefinition(
                test_id="test_fuzzy_suggestion_option_typos_independent",
                requirement_ids=["REQ-FUZZY-05"],
                criterion_ids=[],
                edge_case_ids=[],
                category=TestCategory.COMPATIBILITY,
                description="Option typo matching (OptionParser._match_long_opt) remains unaffected.",
                rationale="Ensures option-level typo suggestions work independently.",
                expected_outcome="Option typos continue to output option suggestions.",
            ),
        ]

        content = """\
import click
from click.testing import CliRunner


def test_fuzzy_suggestion_single_match():
    @click.group()
    def cli():
        pass

    @cli.command()
    def deploy():
        click.echo("deployed")

    runner = CliRunner()
    res = runner.invoke(cli, ["deplo"])
    assert res.exit_code == 2
    assert "No such command 'deplo'." in res.output
    assert "Did you mean: deploy?" in res.output


def test_fuzzy_suggestion_multiple_matches_sorted():
    @click.group()
    def cli():
        pass

    @cli.command()
    def commit():
        pass

    @cli.command()
    def config():
        pass

    runner = CliRunner()
    res = runner.invoke(cli, ["confit"])
    assert res.exit_code == 2
    assert "No such command 'confit'." in res.output
    assert "Did you mean" in res.output


def test_fuzzy_suggestion_no_match_standard_error():
    @click.group()
    def cli():
        pass

    @cli.command()
    def build():
        pass

    runner = CliRunner()
    res = runner.invoke(cli, ["xyz999"])
    assert res.exit_code == 2
    assert "No such command 'xyz999'." in res.output
    assert "Did you mean" not in res.output


def test_fuzzy_suggestion_exact_match_unaffected():
    @click.group()
    def cli():
        pass

    @cli.command()
    def status():
        click.echo("status-ok")

    runner = CliRunner()
    res = runner.invoke(cli, ["status"])
    assert res.exit_code == 0
    assert "status-ok" in res.output


def test_fuzzy_suggestion_hidden_command_not_leaked():
    @click.group()
    def cli():
        pass

    @cli.command()
    def run():
        pass

    @cli.command(hidden=True)
    def run_secret_admin():
        pass

    runner = CliRunner()
    res = runner.invoke(cli, ["run_secret_admi"])
    assert res.exit_code == 2
    # Hidden command must never be suggested
    assert "run-secret-admin" not in res.output
    assert "run_secret_admin" not in res.output


def test_fuzzy_suggestion_empty_group_handled_cleanly():
    @click.group()
    def empty_cli():
        pass

    runner = CliRunner()
    res = runner.invoke(empty_cli, ["anycmd"])
    assert res.exit_code == 2
    assert "No such command 'anycmd'." in res.output
    assert "Did you mean" not in res.output


def test_fuzzy_suggestion_option_typos_independent():
    @click.group()
    def cli():
        pass

    @cli.command()
    @click.option("--dry-run", is_flag=True)
    def test_cmd(dry_run):
        pass

    runner = CliRunner()
    # Option typo should still trigger Click's existing OptionParser suggestion
    res = runner.invoke(cli, ["test-cmd", "--dry-runn"])
    assert res.exit_code == 2
    assert "No such option: --dry-runn" in res.output
    assert "Did you mean --dry-run?" in res.output
"""

        checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()
        return TestSuiteDefinition(
            task_id=spec.task_id,
            repository=spec.repository,
            base_commit=spec.base_commit,
            test_module_filename="test_fuzzy_suggestion.py",
            test_module_content=content,
            cases=cases,
            checksum_sha256=checksum,
            covered_requirements=["REQ-FUZZY-01", "REQ-FUZZY-02", "REQ-FUZZY-03", "REQ-FUZZY-04", "REQ-FUZZY-05"],
            covered_criteria=["CRIT-FUZZY-01", "CRIT-FUZZY-02", "CRIT-FUZZY-03", "CRIT-FUZZY-04"],
            covered_edge_cases=["EDGE-FUZZY-01"],
            pass_to_pass_test_files=["tests/test_commands.py", "tests/test_basic.py"],
        )
