import os
import pytest
import click
from click.core import ParameterSource
from click.testing import CliRunner


@pytest.fixture
def runner():
    return CliRunner()


def test_tc01_cli_vs_cli_conflict_two_options(runner):
    @click.command()
    @click.option("--json", is_flag=True, mutually_exclusive=["--csv"])
    @click.option("--csv", is_flag=True)
    def cli(json, csv):
        click.echo(f"json={json} csv={csv}")

    res = runner.invoke(cli, ["--json", "--csv"])
    assert res.exit_code == 2
    assert "Error: Option '--json' is mutually exclusive with option '--csv'." in res.output


def test_tc02_cli_multi_way_conflict_three_options(runner):
    @click.command()
    @click.option("--a", is_flag=True, mutually_exclusive=["--b", "--c"])
    @click.option("--b", is_flag=True)
    @click.option("--c", is_flag=True)
    def cli(a, b, c):
        pass

    res = runner.invoke(cli, ["--a", "--b", "--c"])
    assert res.exit_code == 2
    assert "Error: Option '--a' is mutually exclusive with options '--b', '--c'." in res.output


def test_tc03_single_option_provided(runner):
    @click.command()
    @click.option("--json", is_flag=True, mutually_exclusive=["--csv"])
    @click.option("--csv", is_flag=True)
    def cli(json, csv):
        click.echo(f"json={json} csv={csv}")

    res = runner.invoke(cli, ["--json"])
    assert res.exit_code == 0
    assert "json=True csv=False" in res.output


def test_tc04_neither_option_provided(runner):
    @click.command()
    @click.option("--json", is_flag=True, mutually_exclusive=["--csv"])
    @click.option("--csv", is_flag=True)
    def cli(json, csv):
        click.echo(f"json={json} csv={csv}")

    res = runner.invoke(cli, [])
    assert res.exit_code == 0
    assert "json=False csv=False" in res.output


def test_tc05_cli_vs_envvar_conflict(runner):
    @click.command()
    @click.option("--json", is_flag=True, mutually_exclusive=["--csv"])
    @click.option("--csv", is_flag=True, envvar="TEST_CSV")
    def cli(json, csv):
        pass

    res = runner.invoke(cli, ["--json"], env={"TEST_CSV": "1"})
    assert res.exit_code == 2
    assert "Error: Option '--json' is mutually exclusive with option '--csv'." in res.output


def test_tc06_two_envvars_conflict(runner):
    @click.command()
    @click.option("--json", is_flag=True, envvar="TEST_JSON", mutually_exclusive=["--csv"])
    @click.option("--csv", is_flag=True, envvar="TEST_CSV")
    def cli(json, csv):
        pass

    res = runner.invoke(cli, [], env={"TEST_JSON": "1", "TEST_CSV": "1"})
    assert res.exit_code == 2
    assert "Error: Option '--json' is mutually exclusive with option '--csv'." in res.output


def test_tc07_prompt_suppressed_by_cli_order_a_b(runner):
    @click.command()
    @click.option("--a", prompt=True, mutually_exclusive=["--b"])
    @click.option("--b")
    def cli(a, b):
        click.echo(f"a={a} b={b}")

    res = runner.invoke(cli, ["--b", "b_val"], input="unexpected\n")
    assert res.exit_code == 0
    assert "a=None b=b_val" in res.output
    assert "A:" not in res.output


def test_tc08_prompt_suppressed_by_cli_order_b_a(runner):
    @click.command()
    @click.option("--b", mutually_exclusive=["--a"])
    @click.option("--a", prompt=True)
    def cli(b, a):
        click.echo(f"a={a} b={b}")

    res = runner.invoke(cli, ["--b", "b_val"], input="unexpected\n")
    assert res.exit_code == 0
    assert "a=None b=b_val" in res.output
    assert "A:" not in res.output


def test_tc09_prompt_suppressed_by_envvar_order_a_b(runner):
    @click.command()
    @click.option("--a", prompt=True, mutually_exclusive=["--b"])
    @click.option("--b", envvar="TEST_B")
    def cli(a, b):
        click.echo(f"a={a} b={b}")

    res = runner.invoke(cli, [], env={"TEST_B": "b_env"}, input="unexpected\n")
    assert res.exit_code == 0
    assert "a=None b=b_env" in res.output
    assert "A:" not in res.output


def test_tc10_prompt_suppressed_by_envvar_order_b_a(runner):
    @click.command()
    @click.option("--b", envvar="TEST_B", mutually_exclusive=["--a"])
    @click.option("--a", prompt=True)
    def cli(b, a):
        click.echo(f"a={a} b={b}")

    res = runner.invoke(cli, [], env={"TEST_B": "b_env"}, input="unexpected\n")
    assert res.exit_code == 0
    assert "a=None b=b_env" in res.output
    assert "A:" not in res.output


def test_tc11_prompt_active_when_partner_absent(runner):
    @click.command()
    @click.option("--a", prompt=True, mutually_exclusive=["--b"])
    @click.option("--b")
    def cli(a, b):
        click.echo(f"a={a} b={b}")

    res = runner.invoke(cli, [], input="hello\n")
    assert res.exit_code == 0
    assert "a=hello b=None" in res.output


def test_tc12_prompt_accepted_default_source(runner):
    captured_source = None

    @click.command()
    @click.option("--a", prompt=True, default="d_val", mutually_exclusive=["--b"])
    @click.option("--b")
    @click.pass_context
    def cli(ctx, a, b):
        nonlocal captured_source
        captured_source = ctx.get_parameter_source("a")
        click.echo(f"a={a} b={b}")

    res = runner.invoke(cli, [], input="\n")
    assert res.exit_code == 0
    assert "a=d_val b=None" in res.output
    assert captured_source is ParameterSource.PROMPT


def test_tc13_two_prompted_options_conflict(runner):
    @click.command()
    @click.option("--a", prompt=True, mutually_exclusive=["--b"])
    @click.option("--b", prompt=True)
    def cli(a, b):
        pass

    res = runner.invoke(cli, [], input="valA\nvalB\n")
    assert res.exit_code == 2
    assert "Error: Option '--a' is mutually exclusive with option '--b'." in res.output


def test_tc14_default_map_does_not_conflict(runner):
    @click.command()
    @click.option("--a", mutually_exclusive=["--b"])
    @click.option("--b")
    def cli(a, b):
        click.echo(f"a={a} b={b}")

    res = runner.invoke(cli, ["--a", "val_a"], default_map={"b": "mapped_b"})
    assert res.exit_code == 0
    assert "a=val_a b=mapped_b" in res.output


def test_tc15_both_from_default_map_no_conflict(runner):
    @click.command()
    @click.option("--a", mutually_exclusive=["--b"])
    @click.option("--b")
    def cli(a, b):
        click.echo(f"a={a} b={b}")

    res = runner.invoke(cli, [], default_map={"a": "map_a", "b": "map_b"})
    assert res.exit_code == 0
    assert "a=map_a b=map_b" in res.output


def test_tc16_empty_envvar_does_not_trigger_mutex(runner):
    @click.command()
    @click.option("--a", mutually_exclusive=["--b"])
    @click.option("--b", envvar="TEST_B")
    def cli(a, b):
        click.echo(f"a={a} b={b}")

    res = runner.invoke(cli, ["--a", "val_a"], env={"TEST_B": ""})
    assert res.exit_code == 0
    assert "a=val_a b=None" in res.output


def test_tc17_auto_envvar_triggers_mutex(runner):
    @click.command()
    @click.option("--a", mutually_exclusive=["--b"])
    @click.option("--b")
    def cli(a, b):
        pass

    res = runner.invoke(cli, ["--a", "val_a"], env={"APP_B": "auto_val"}, auto_envvar_prefix="APP")
    assert res.exit_code == 2
    assert "Error: Option '--a' is mutually exclusive with option '--b'." in res.output


def test_tc18_allow_from_autoenv_false(runner):
    @click.command()
    @click.option("--a", mutually_exclusive=["--b"])
    @click.option("--b", allow_from_autoenv=False)
    def cli(a, b):
        click.echo(f"a={a} b={b}")

    res = runner.invoke(cli, ["--a", "val_a"], env={"APP_B": "auto_val"}, auto_envvar_prefix="APP")
    assert res.exit_code == 0
    assert "a=val_a b=None" in res.output


def test_tc19_negative_boolean_flag_conflict(runner):
    @click.command()
    @click.option("--sync/--no-sync", default=True, mutually_exclusive=["--async-mode"])
    @click.option("--async-mode", is_flag=True)
    def cli(sync, async_mode):
        pass

    res = runner.invoke(cli, ["--no-sync", "--async-mode"])
    assert res.exit_code == 2
    assert "Error: Option '--sync' is mutually exclusive with option '--async-mode'." in res.output


def test_tc20_count_flag_non_zero_conflict(runner):
    @click.command()
    @click.option("-v", "--verbose", count=True, mutually_exclusive=["--quiet"])
    @click.option("--quiet", is_flag=True)
    def cli(verbose, quiet):
        pass

    res = runner.invoke(cli, ["-v", "--quiet"])
    assert res.exit_code == 2
    assert "Error: Option '--verbose' is mutually exclusive with option '--quiet'." in res.output


def test_tc21_count_flag_zero_default_no_conflict(runner):
    @click.command()
    @click.option("-v", "--verbose", count=True, mutually_exclusive=["--quiet"])
    @click.option("--quiet", is_flag=True)
    def cli(verbose, quiet):
        click.echo(f"verbose={verbose} quiet={quiet}")

    res = runner.invoke(cli, ["--quiet"])
    assert res.exit_code == 0
    assert "verbose=0 quiet=True" in res.output


def test_tc22_multiple_option_empty_no_conflict(runner):
    @click.command()
    @click.option("--tag", multiple=True, mutually_exclusive=["--no-tags"])
    @click.option("--no-tags", is_flag=True)
    def cli(tag, no_tags):
        click.echo(f"tag={tag} no_tags={no_tags}")

    res = runner.invoke(cli, ["--no-tags"])
    assert res.exit_code == 0
    assert "tag=() no_tags=True" in res.output


def test_tc23_required_prompted_option_partner_cli(runner):
    @click.command()
    @click.option("--a", prompt=True, required=True, mutually_exclusive=["--b"])
    @click.option("--b")
    def cli(a, b):
        pass

    res = runner.invoke(cli, ["--b", "val_b"])
    assert res.exit_code == 2
    assert "Error: Missing option '--a'." in res.output


def test_tc24_required_prompted_option_partner_env(runner):
    @click.command()
    @click.option("--a", prompt=True, required=True, mutually_exclusive=["--b"])
    @click.option("--b", envvar="TEST_B")
    def cli(a, b):
        pass

    res = runner.invoke(cli, [], env={"TEST_B": "val_b"})
    assert res.exit_code == 2
    assert "Error: Missing option '--a'." in res.output


def test_tc25_target_is_argument_error():
    @click.command()
    @click.argument("arg")
    @click.option("--opt", mutually_exclusive=["arg"])
    def cli(arg, opt):
        pass

    with pytest.raises(ValueError, match="is an Argument. Mutually exclusive targets must be Options."):
        cli.make_context("test", ["foo"])


def test_tc26_unknown_target_error():
    @click.command()
    @click.option("--opt", mutually_exclusive=["--nonexistent"])
    def cli(opt):
        pass

    with pytest.raises(ValueError, match="declared mutually exclusive target '--nonexistent' which does not exist"):
        cli.make_context("test", [])


def test_tc27_self_reference_error():
    with pytest.raises(ValueError, match="cannot be mutually exclusive with itself"):
        click.Option(["--opt"], mutually_exclusive=["--opt"])


def test_tc28_bare_string_rejected():
    with pytest.raises(TypeError, match="mutually_exclusive must be a sequence of strings, not a bare string"):
        click.Option(["--opt"], mutually_exclusive="--other")


def test_tc29_ambiguous_identifier_resolution(runner):
    # Option 1: flag --a with dest 'dest_b'
    # Option 2: flag --b with dest 'dest_b2'
    @click.command()
    @click.option("--a", "dest_b", mutually_exclusive=["--b"])
    @click.option("--b", "dest_b2")
    def cli(dest_b, dest_b2):
        pass

    res = runner.invoke(cli, ["--a", "1", "--b", "2"])
    assert res.exit_code == 2
    assert "Error: Option '--a' is mutually exclusive with option '--b'." in res.output


def test_tc30_secondary_flag_alias_target(runner):
    @click.command()
    @click.option("--sync/--no-sync", default=True)
    @click.option("--other", is_flag=True, mutually_exclusive=["--no-sync"])
    def cli(sync, other):
        pass

    res = runner.invoke(cli, ["--no-sync", "--other"])
    assert res.exit_code == 2
    assert "Error: Option '--sync' is mutually exclusive with option '--other'." in res.output


def test_tc31_short_flag_alias_target(runner):
    @click.command()
    @click.option("-j", "--json", is_flag=True)
    @click.option("-c", "--csv", is_flag=True, mutually_exclusive=["-j"])
    def cli(json, csv):
        pass

    res = runner.invoke(cli, ["-j", "-c"])
    assert res.exit_code == 2
    assert "Error: Option '--json' is mutually exclusive with option '--csv'." in res.output


def test_tc32_expose_value_false_support(runner):
    @click.command()
    @click.option("--token", expose_value=False, mutually_exclusive=["--no-auth"])
    @click.option("--no-auth", is_flag=True)
    def cli(no_auth):
        click.echo(f"no_auth={no_auth}")

    res = runner.invoke(cli, ["--token", "secret", "--no-auth"])
    assert res.exit_code == 2
    assert "Error: Option '--token' is mutually exclusive with option '--no-auth'." in res.output


# === TG01 - TG08 Graph and Advanced Edge-Case Tests ===

def test_tg01_graph_pairwise_ab_active(runner):
    @click.command()
    @click.option("--a", mutually_exclusive=["--b"])
    @click.option("--b", mutually_exclusive=["--c"])
    @click.option("--c")
    def cli(a, b, c):
        click.echo(f"a={a} b={b} c={c}")

    res = runner.invoke(cli, ["--a", "1", "--b", "2"])
    assert res.exit_code == 2
    assert "Error: Option '--a' is mutually exclusive with option '--b'." in res.output


def test_tg02_graph_pairwise_bc_active(runner):
    @click.command()
    @click.option("--a", mutually_exclusive=["--b"])
    @click.option("--b", mutually_exclusive=["--c"])
    @click.option("--c")
    def cli(a, b, c):
        click.echo(f"a={a} b={b} c={c}")

    res = runner.invoke(cli, ["--b", "2", "--c", "3"])
    assert res.exit_code == 2
    assert "Error: Option '--b' is mutually exclusive with option '--c'." in res.output


def test_tg03_graph_non_transitive_ac(runner):
    @click.command()
    @click.option("--a", mutually_exclusive=["--b"])
    @click.option("--b", mutually_exclusive=["--c"])
    @click.option("--c")
    def cli(a, b, c):
        click.echo(f"a={a} b={b} c={c}")

    res = runner.invoke(cli, ["--a", "1", "--c", "3"])
    assert res.exit_code == 0
    assert "a=1 b=None c=3" in res.output


def test_tg04_graph_all_three_abc_anchor_b(runner):
    @click.command()
    @click.option("--a", mutually_exclusive=["--b"])
    @click.option("--b", mutually_exclusive=["--c"])
    @click.option("--c")
    def cli(a, b, c):
        click.echo(f"a={a} b={b} c={c}")

    # Invocation order puts --b first on CLI
    res = runner.invoke(cli, ["--b", "2", "--a", "1", "--c", "3"])
    assert res.exit_code == 2
    assert "Error: Option '--b' is mutually exclusive with options '--a', '--c'." in res.output


def test_tg05_duplicate_and_reciprocal_declarations(runner):
    @click.command()
    @click.option("--a", mutually_exclusive=["--b", "--b", "b"])
    @click.option("--b", mutually_exclusive=["--a"])
    def cli(a, b):
        pass

    res = runner.invoke(cli, ["--a", "1", "--b", "2"])
    assert res.exit_code == 2
    assert "Error: Option '--a' is mutually exclusive with option '--b'." in res.output


def test_tg06_expose_value_false_cli(runner):
    @click.command()
    @click.option("--token", expose_value=False, mutually_exclusive=["--no-auth"])
    @click.option("--no-auth", is_flag=True)
    def cli(no_auth):
        pass

    res = runner.invoke(cli, ["--token", "xyz", "--no-auth"])
    assert res.exit_code == 2
    assert "Error: Option '--token' is mutually exclusive with option '--no-auth'." in res.output


def test_tg07_expose_value_false_envvar(runner):
    @click.command()
    @click.option("--token", expose_value=False, envvar="TEST_TOKEN", mutually_exclusive=["--no-auth"])
    @click.option("--no-auth", is_flag=True)
    def cli(no_auth):
        pass

    res = runner.invoke(cli, ["--no-auth"], env={"TEST_TOKEN": "xyz"})
    assert res.exit_code == 2
    assert "Error: Option '--no-auth' is mutually exclusive with option '--token'." in res.output


def test_tg08_prompt_suppression_with_expose_value_false(runner):
    @click.command()
    @click.option("--a", prompt=True, expose_value=False, mutually_exclusive=["--b"])
    @click.option("--b")
    def cli(b):
        click.echo(f"b={b}")

    res = runner.invoke(cli, ["--b", "val_b"], input="unexpected\n")
    assert res.exit_code == 0
    assert "b=val_b" in res.output
    assert "A:" not in res.output


def test_tg09_non_string_element_and_unknown_dest_name_rejected():
    with pytest.raises(TypeError, match="mutually_exclusive elements must be strings"):
        click.Option(["--opt"], mutually_exclusive=[123])  # type: ignore

    @click.command()
    @click.option("-o", "--opt", mutually_exclusive=["ghost_dest"])
    def cli(opt):
        pass

    with pytest.raises(ValueError, match="Option '--opt' declared mutually exclusive target 'ghost_dest' which does not exist"):
        cli.make_context("test", [])


def test_tg10_canonical_long_flag_labels_and_alphabetical_partner_ordering(runner):
    with pytest.raises(ValueError, match="Option '--opt' cannot be mutually exclusive with itself"):
        click.Option(["-o", "--opt"], mutually_exclusive=["-o"])

    @click.command()
    @click.option("-x", "--anchor", mutually_exclusive=["-z", "-a"])
    @click.option("-z", "--alpha")
    @click.option("-a", "--zebra")
    def cli(anchor, alpha, zebra):
        pass

    res = runner.invoke(cli, ["--anchor", "1", "--zebra", "2", "--alpha", "3"])
    assert res.exit_code == 2
    assert "Option '--anchor' is mutually exclusive with options '--alpha', '--zebra'." in res.output
