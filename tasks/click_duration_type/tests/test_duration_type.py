import re
from datetime import timedelta
import pytest
import click
from click.testing import CliRunner


def test_public_api_exports():
    """Verify Duration and DURATION are exported in click and click.types."""
    assert hasattr(click, "Duration")
    assert hasattr(click, "DURATION")
    assert hasattr(click.types, "Duration")
    assert isinstance(click.DURATION, click.Duration)
    assert click.Duration.name == "duration"


def test_individual_human_units():
    """Verify parsing for every individual human-readable unit."""
    d = click.Duration()
    assert d.convert("10s", None, None) == timedelta(seconds=10)
    assert d.convert("5m", None, None) == timedelta(minutes=5)
    assert d.convert("2h", None, None) == timedelta(hours=2)
    assert d.convert("1d", None, None) == timedelta(days=1)
    assert d.convert("1w", None, None) == timedelta(weeks=1)


def test_case_insensitive_units():
    """Verify case-insensitivity of duration units."""
    d = click.Duration()
    assert d.convert("10S", None, None) == timedelta(seconds=10)
    assert d.convert("5M", None, None) == timedelta(minutes=5)
    assert d.convert("2H", None, None) == timedelta(hours=2)
    assert d.convert("1D", None, None) == timedelta(days=1)
    assert d.convert("1W", None, None) == timedelta(weeks=1)
    assert d.convert("1H30M", None, None) == timedelta(hours=1, minutes=30)


def test_compound_durations():
    """Verify compound duration expressions with multiple components."""
    d = click.Duration()
    assert d.convert("1h30m", None, None) == timedelta(hours=1, minutes=30)
    assert d.convert("2d12h", None, None) == timedelta(days=2, hours=12)
    assert d.convert("1w2d", None, None) == timedelta(weeks=1, days=2)
    assert d.convert("1w2d3h4m5s", None, None) == timedelta(
        weeks=1, days=2, hours=3, minutes=4, seconds=5
    )


def test_fractional_durations_microsecond_precision():
    """Verify fractional durations preserve precision."""
    d = click.Duration()
    assert d.convert("1.5h", None, None) == timedelta(hours=1, minutes=30)
    assert d.convert("0.5s", None, None) == timedelta(microseconds=500000)
    assert d.convert("2.25m", None, None) == timedelta(minutes=2, seconds=15)
    assert d.convert("0.001s", None, None) == timedelta(microseconds=1000)


def test_zero_duration():
    """Verify zero duration forms are valid."""
    d = click.Duration()
    assert d.convert("0s", None, None) == timedelta(0)
    assert d.convert("0m", None, None) == timedelta(0)
    assert d.convert("0h", None, None) == timedelta(0)
    assert d.convert("0d", None, None) == timedelta(0)
    assert d.convert("0w", None, None) == timedelta(0)


def test_direct_timedelta_passthrough():
    """Verify existing timedelta instances are passed through directly."""
    d = click.Duration()
    td = timedelta(hours=3, minutes=15)
    assert d.convert(td, None, None) is td


def test_supported_iso8601_forms():
    """Verify supported ISO-8601 duration subset."""
    d = click.Duration()
    assert d.convert("PT30S", None, None) == timedelta(seconds=30)
    assert d.convert("PT15M", None, None) == timedelta(minutes=15)
    assert d.convert("PT1H30M", None, None) == timedelta(hours=1, minutes=30)
    assert d.convert("P1D", None, None) == timedelta(days=1)
    assert d.convert("P1DT12H", None, None) == timedelta(days=1, hours=12)
    assert d.convert("P1W", None, None) == timedelta(weeks=1)
    assert d.convert("p1dt12h", None, None) == timedelta(days=1, hours=12)


def test_iso8601_all_five_components():
    """Verify combined ISO-8601 duration with all five P[nW][nD]T[nH][nM][nS] components."""
    d = click.Duration()
    expected = timedelta(weeks=1, days=2, hours=3, minutes=4, seconds=5)
    assert d.convert("P1W2DT3H4M5S", None, None) == expected
    assert d.convert("p1w2dt3h4m5s", None, None) == expected


def test_minimum_bound_enforcement():
    """Verify minimum bound acceptance and rejection."""
    d = click.Duration(min=timedelta(seconds=10))
    # Equal to min: OK
    assert d.convert("10s", None, None) == timedelta(seconds=10)
    # Greater than min: OK
    assert d.convert("15s", None, None) == timedelta(seconds=15)
    # Less than min: Fail
    with pytest.raises(click.BadParameter) as exc:
        d.convert("5s", None, None)
    assert "is smaller than the minimum" in str(exc.value)


def test_maximum_bound_enforcement():
    """Verify maximum bound acceptance and rejection."""
    d = click.Duration(max=timedelta(hours=1))
    # Equal to max: OK
    assert d.convert("1h", None, None) == timedelta(hours=1)
    # Less than max: OK
    assert d.convert("45m", None, None) == timedelta(minutes=45)
    # Greater than max: Fail
    with pytest.raises(click.BadParameter) as exc:
        d.convert("2h", None, None)
    assert "is larger than the maximum" in str(exc.value)


def test_both_bounds_enforcement():
    """Verify combined min and max bounds."""
    d = click.Duration(min=timedelta(minutes=5), max=timedelta(hours=1))
    assert d.convert("10m", None, None) == timedelta(minutes=10)
    with pytest.raises(click.BadParameter):
        d.convert("1m", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("2h", None, None)


def test_invalid_constructor_bounds():
    """Verify constructor argument validation for bounds."""
    with pytest.raises(TypeError, match="min must be an instance of timedelta"):
        click.Duration(min="10s")  # type: ignore

    with pytest.raises(TypeError, match="max must be an instance of timedelta"):
        click.Duration(max=60)  # type: ignore

    with pytest.raises(ValueError, match="min must be less than or equal to max"):
        click.Duration(min=timedelta(hours=2), max=timedelta(hours=1))


def test_rejection_empty_and_whitespace():
    """Verify empty or whitespace-only inputs are rejected."""
    d = click.Duration()
    with pytest.raises(click.BadParameter):
        d.convert("", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("   ", None, None)


def test_rejection_unknown_units_and_characters():
    """Verify unknown unit identifiers and trailing characters are rejected."""
    d = click.Duration()
    with pytest.raises(click.BadParameter):
        d.convert("10x", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("10seconds", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("1h 30m", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("abc", None, None)


def test_rejection_incorrect_unit_order():
    """Verify components in non-descending order are rejected."""
    d = click.Duration()
    with pytest.raises(click.BadParameter):
        d.convert("30m1h", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("10s1m", None, None)


def test_rejection_duplicate_units():
    """Verify duplicate units within an expression are rejected."""
    d = click.Duration()
    with pytest.raises(click.BadParameter):
        d.convert("10s5s", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("1h30m2h", None, None)


def test_rejection_negative_durations():
    """Verify negative durations are rejected."""
    d = click.Duration()
    with pytest.raises(click.BadParameter):
        d.convert("-5s", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("1h-30m", None, None)


def test_rejection_unsupported_iso_components():
    """Verify unsupported calendar ISO components are rejected."""
    d = click.Duration()
    with pytest.raises(click.BadParameter):
        d.convert("P1Y", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("P1M", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("P", None, None)
    with pytest.raises(click.BadParameter):
        d.convert("PT", None, None)


def test_cli_runner_integration_success():
    """Verify successful Duration parameter usage in a real Click command."""
    @click.command()
    @click.option("--timeout", type=click.DURATION, default="30s")
    def run_cmd(timeout):
        click.echo(f"TIMEOUT_SECS={int(timeout.total_seconds())}")

    runner = CliRunner()
    result = runner.invoke(run_cmd, ["--timeout", "1h30m"])
    assert result.exit_code == 0
    assert result.output.strip() == "TIMEOUT_SECS=5400"

    # Default value conversion
    result_default = runner.invoke(run_cmd, [])
    assert result_default.exit_code == 0
    assert result_default.output.strip() == "TIMEOUT_SECS=30"


def test_cli_runner_integration_failure():
    """Verify invalid input produces standard Click error and non-zero exit."""
    @click.command()
    @click.option("--timeout", type=click.DURATION)
    def run_cmd(timeout):
        click.echo(f"TIMEOUT={timeout}")

    runner = CliRunner()
    result = runner.invoke(run_cmd, ["--timeout", "invalid_duration"])
    assert result.exit_code == 2
    assert "Invalid value for '--timeout'" in result.output
    assert "is not a valid duration" in result.output


def test_rejection_non_string_non_timedelta_input():
    """Verify non-string, non-timedelta values raise BadParameter."""
    d = click.Duration()
    with pytest.raises(click.BadParameter, match="is not a valid duration"):
        d.convert(123, None, None)


def test_duration_to_info_dict_and_repr():
    """Verify Parameter introspection via to_info_dict() and __repr__."""
    unbounded = click.Duration()
    assert repr(unbounded) == "Duration"
    info_unbounded = unbounded.to_info_dict()
    assert info_unbounded["param_type"] == "Duration"
    assert info_unbounded["min"] is None
    assert info_unbounded["max"] is None

    bounded = click.Duration(min=timedelta(seconds=5), max=timedelta(minutes=2))
    info_bounded = bounded.to_info_dict()
    assert info_bounded["min"] == 5.0
    assert info_bounded["max"] == 120.0
