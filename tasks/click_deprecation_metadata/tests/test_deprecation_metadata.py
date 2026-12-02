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
    @click.argument("target")
    def cli(active, target):
        click.echo(f"active={active},target={target}")

    runner = CliRunner()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        res = runner.invoke(cli, ["--active", "yes", "item"])
        assert res.exit_code == 0
        dep_warnings = [item for item in w if issubclass(item.category, DeprecationWarning)]
        assert len(dep_warnings) == 0

    res_help = runner.invoke(cli, ["--help"])
    assert "[deprecated]" not in res_help.output


def test_option_deprecation_short_and_long_uses_canonical_flag():
    @click.command()
    @click.option("-o", "--old", deprecated=True)
    def cli(old):
        click.echo(f"old={old}")

    runner = CliRunner()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        res = runner.invoke(cli, ["-o", "v1"])
        assert res.exit_code == 0
        dep_warnings = [item for item in w if issubclass(item.category, DeprecationWarning)]
        assert len(dep_warnings) == 1
        assert "The option '--old' is deprecated." in str(dep_warnings[0].message)


def test_deprecated_option_environment_and_prompt_sources():
    @click.command()
    @click.option("--env-old", envvar="OLD_ENV_VAR", deprecated=True)
    @click.option("--prompt-old", prompt=True, deprecated=True)
    def cli(env_old, prompt_old):
        click.echo(f"{env_old}:{prompt_old}")

    runner = CliRunner()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        res = runner.invoke(cli, [], env={"OLD_ENV_VAR": "from_env"}, input="from_prompt\n")
        assert res.exit_code == 0
        dep_warnings = [item for item in w if issubclass(item.category, DeprecationWarning)]
        assert len(dep_warnings) == 2
        messages = {str(item.message) for item in dep_warnings}
        assert "The option '--env-old' is deprecated." in messages
        assert "The option '--prompt-old' is deprecated." in messages
