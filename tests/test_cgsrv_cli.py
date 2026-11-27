import pytest

import cgsrv
from cgsrv import cli


def run(capsys, *argv):
    code = cli.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_version(capsys):
    code, out, err = run(capsys, "--version")
    assert code == 0
    assert out == "cgsrv %s\n" % cgsrv.__version__
    assert err == ""


def test_no_command_is_a_usage_error(capsys):
    code, out, err = run(capsys)
    assert code == 2
    assert out == ""
    assert "usage:" in err


def test_unknown_command_is_a_usage_error(capsys):
    code, out, err = run(capsys, "frobnicate")
    assert code == 2
    assert "frobnicate" in err


def test_help_lists_the_commands(capsys):
    code, out, err = run(capsys, "--help")
    assert code == 0
    for command in ("update", "list", "search"):
        assert command in out


def test_update_takes_no_arguments(capsys):
    assert run(capsys, "update")[0] == 0
    code, out, err = run(capsys, "update", "extra")
    assert code == 2


@pytest.mark.parametrize("argv", [("list",), ("list", "lliurex")])
def test_list_origin_is_optional(capsys, argv):
    assert run(capsys, *argv)[0] == 0


def test_list_accepts_at_most_one_origin(capsys):
    assert run(capsys, "list", "a", "b")[0] == 2


def test_search_needs_one_pattern(capsys):
    assert run(capsys, "search", "iso$")[0] == 0
    assert run(capsys, "search")[0] == 2
    assert run(capsys, "search", "a", "b")[0] == 2


def test_arguments_are_parsed_into_the_handler(capsys):
    args = cli.build_parser().parse_args(["list", "lliurex"])
    assert (args.command, args.origin) == ("list", "lliurex")
    args = cli.build_parser().parse_args(["list"])
    assert args.origin is None
    args = cli.build_parser().parse_args(["search", "iso"])
    assert (args.command, args.pattern) == ("search", "iso")
