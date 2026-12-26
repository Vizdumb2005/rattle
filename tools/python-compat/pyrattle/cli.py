"""Command line interface for pyrattle."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .bridge_server import DEFAULT_HOST, DEFAULT_PORT, BridgeError, serve
from .converter import ConvertError, convert_source


def default_output_name(source: str) -> str:
    path = Path(source)
    if path.exists():
        if path.is_dir():
            return path.name + "_rattle"
        if path.name == "__init__.py":
            return path.resolve().parent.name + "_rattle"
        return path.stem + "_rattle"
    return source.split(".")[-1] + "_rattle"


def add_convert_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "convert",
        help="convert a Python file or package into a Rattle crate",
    )
    parser.add_argument("source", help="Python file, package directory, or importable module name")
    parser.add_argument("-o", "--out", default="", help="output crate directory")
    parser.add_argument("--crate-name", default="", help="Rattle crate name")
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--bin", action="store_true", help="generate a binary crate (default for a .py file)")
    kind.add_argument("--lib", action="store_true", help="generate a library crate (default for a package)")
    parser.add_argument(
        "--bridge-address",
        default="127.0.0.1:7878",
        help="HOST:PORT used by generated code for CPython packages (default: 127.0.0.1:7878)",
    )


def add_bridge_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "bridge",
        help="run the localhost CPython JSON-lines bridge",
    )
    parser.add_argument("--host", default=DEFAULT_HOST, help="loopback host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="port (default: 7878)")
    parser.add_argument(
        "--allow-prefix",
        action="append",
        default=None,
        help="allow only this Python module or package prefix; repeat for more prefixes",
    )


def run_convert(args: argparse.Namespace) -> int:
    binary = None
    if args.bin:
        binary = True
    elif args.lib:
        binary = False
    output = Path(args.out or default_output_name(args.source))
    try:
        report = convert_source(
            source=args.source,
            output_dir=output,
            crate_name=args.crate_name,
            binary=binary,
            bridge_address=args.bridge_address,
        )
    except ConvertError as exc:
        print(f"pyrattle: {exc}", file=sys.stderr)
        return 1
    summary = report["summary"]
    print(f"pyrattle: wrote {output}")
    print(
        "pyrattle: "
        f"{summary['modules']} module(s), "
        f"{summary['converted']} converted, "
        f"{summary['partial']} partial, "
        f"{summary['issues']} issue(s)"
    )
    print(f"pyrattle: report at {output / 'compat_report.json'}")
    for module in report["modules"]:
        for issue in module["issues"]:
            print(
                f"  {module['python_module']}:{issue['line']}: [{issue['code']}] {issue['message']}",
                file=sys.stderr,
            )
    return 0


def run_bridge(args: argparse.Namespace) -> int:
    try:
        serve(host=args.host, port=args.port, allow_prefixes=args.allow_prefix)
    except BridgeError as exc:
        print(f"pyrattle: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"pyrattle: cannot start bridge: {exc}", file=sys.stderr)
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pyrattle",
        description="Convert Python packages to Rattle and bridge calls to CPython packages.",
    )
    subparsers = parser.add_subparsers(dest="command")
    add_convert_parser(subparsers)
    add_bridge_parser(subparsers)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "convert":
        return run_convert(args)
    if args.command == "bridge":
        return run_bridge(args)
    parser.print_help()
    return 0
