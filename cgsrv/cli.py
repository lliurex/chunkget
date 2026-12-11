"""Command line interface of cgsrv (spec 003).

For now this module only declares the commands and the arguments they read;
the handlers do nothing yet.
"""

import argparse
import sys

import cgsrv
from chunkget.errors import ChunkgetError, ExitCode
from chunkget.i18n import _


def build_parser():
    parser = argparse.ArgumentParser(
        prog="cgsrv",
        description=_("Local repository of the files that chunkget can download."),
    )
    parser.add_argument(
        "--version",
        action="version",
        version="cgsrv " + cgsrv.__version__,
        help=_("show the version and exit"),
    )
    commands = parser.add_subparsers(
        dest="command", required=True, metavar="{update,list,search}"
    )

    update = commands.add_parser(
        "update",
        help=_("update the pools from the configured origins"),
        description=_(
            "Update the pool of every enabled origin with the information "
            "published by that origin."
        ),
    )
    update.set_defaults(handler=_update)

    list_ = commands.add_parser(
        "list",
        help=_("list the files available in the pools"),
        description=_("List the files available in the pool of an origin."),
    )
    list_.add_argument(
        "origin",
        metavar="ORIGIN",
        nargs="?",
        help=_("origin to list (default: every enabled origin)"),
    )
    list_.set_defaults(handler=_list)

    search = commands.add_parser(
        "search",
        help=_("search the files available in the pools"),
        description=_(
            "Show the files of every enabled origin whose name matches a "
            "regular expression, ignoring case."
        ),
    )
    search.add_argument(
        "pattern",
        metavar="PATTERN",
        help=_("regular expression to search for"),
    )
    search.set_defaults(handler=_search)
    return parser


def _update(args):
    return ExitCode.OK


def _list(args):
    return ExitCode.OK


def _search(args):
    return ExitCode.OK


def main(argv=None):
    """Run the command line and return the exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    except SystemExit as stop:
        # argparse exits for --help, --version and usage errors (code 2).
        return 0 if stop.code is None else stop.code
    try:
        return int(args.handler(args))
    except ChunkgetError as error:
        # The message of an expected error is already translated.
        print(_("error: {message}").format(message=error), file=sys.stderr)
        return int(error.exit_code)
