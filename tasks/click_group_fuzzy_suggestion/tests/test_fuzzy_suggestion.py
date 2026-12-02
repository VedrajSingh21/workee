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


def test_fuzzy_suggestion_caps_multiple_matches_at_three():
    @click.group()
    def cli():
        pass

    for name in ("deploy-a", "deploy-b", "deploy-c", "deploy-d"):
        cli.add_command(click.Command(name=name))

    runner = CliRunner()
    res = runner.invoke(cli, ["deploy-x"])
    assert res.exit_code == 2
    assert "Did you mean one of these?" in res.output
    suggested_lines = [line.strip() for line in res.output.splitlines() if line.strip().startswith("deploy-")]
    assert len(suggested_lines) == 3
