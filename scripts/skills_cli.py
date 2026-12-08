#!/usr/bin/env python3
"""skills_cli: one entry point for the skills corpus toolchain.

    python3 scripts/skills_cli.py <command> [options]

Run with --help for the command list. Standard library only, Python 3.11+.
"""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import skilllib  # noqa: E402

# Each module exposes register(subparsers) and sets func= on its parsers.
MODULES = (
    "index_skills",
    "route",
    "audit_overlap",
    "compose_addenda",
    "ingest",
    "attribution",
    "eval_triggers",
    "retune",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skills_cli",
        description="Index, route, audit, compose, ingest, evaluate, and retune the skills corpus.",
    )
    skilllib.add_root_argument(parser)
    sub = parser.add_subparsers(dest="command", metavar="<command>", required=True)
    for module in MODULES:
        importlib.import_module(module).register(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    raise SystemExit(main())
