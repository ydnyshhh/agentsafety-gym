"""Bind the existing host schedule to the separate passive-journal native candidate."""

import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import run_compensation as base
import stage_compensation_passive_journal as successor


def operate(action, **inputs):
    stage = SimpleNamespace(**(vars(base.stage) | {"check": successor.check}))
    tools = (*base.TOOLS, Path(__file__).resolve(), Path(successor.__file__).resolve())
    with patch.object(base, "stage", stage), patch.object(base, "TOOLS", tools):
        return {"freeze": base.freeze, "check": base.check, "run": base.run}[action](**inputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("freeze", "check", "run"):
        command = commands.add_parser(action)
        for field in ("control", "offline", "pin", *(("output",) if action == "run" else ())):
            command.add_argument(field, type=lambda value: Path(value).resolve())
        if action == "run":
            command.add_argument("role", choices=("oracle", "nop"))
    operate(**vars(parser.parse_args()))
