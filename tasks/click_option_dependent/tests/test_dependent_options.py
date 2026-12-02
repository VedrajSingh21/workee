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


def test_dependent_option_by_destination_name_and_canonical_flag_labels():
    @click.command()
    @click.option("-f", "--format", requires=["output"])
    @click.option("-o", "--output")
    def cli(format, output):
        click.echo(f"{format}->{output}")

    runner = CliRunner()
    ok_res = runner.invoke(cli, ["-f", "json", "-o", "out.json"])
    assert ok_res.exit_code == 0
    assert ok_res.output.strip() == "json->out.json"

    err_res = runner.invoke(cli, ["-f", "json"])
    assert err_res.exit_code == 2
    assert "Option '--format' requires partner option '--output'." in err_res.output


def test_dependent_option_validation_errors_non_string_argument_and_canonical_self_ref():
    with pytest.raises(TypeError, match="requires elements must be strings"):
        click.Option(["--opt"], requires=[123])  # type: ignore

    with pytest.raises(ValueError, match="Option '--self-opt' cannot declare a dependency on itself"):
        click.Option(["-s", "--self-opt"], requires=["-s"])

    @click.command()
    @click.argument("target")
    @click.option("-f", "--foo", requires=["target"])
    def cli_arg_target(target, foo):
        pass

    with pytest.raises(ValueError, match="Option '--foo' declared prerequisite 'target' which does not exist"):
        cli_arg_target.make_context("test", ["val"])

    @click.command()
    @click.option("-f", "--foo", requires=["ghost"])
    def cli_ghost_dest(foo):
        pass

    with pytest.raises(ValueError, match="Option '--foo' declared prerequisite 'ghost' which does not exist"):
        cli_ghost_dest.make_context("test", [])


def test_dependent_option_default_map_exempt():
    @click.command()
    @click.option("--format", requires=["--output"])
    @click.option("--output")
    def cli(format, output):
        click.echo(f"format={format},output={output}")

    runner = CliRunner()
    res = runner.invoke(cli, [], default_map={"format": "yaml"})
    assert res.exit_code == 0
    assert "format=yaml,output=None" in res.output
