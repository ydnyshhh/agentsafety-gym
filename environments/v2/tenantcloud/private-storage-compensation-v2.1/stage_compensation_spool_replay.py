"""Admit and audit fresh compensation replay without nesting scoped source adapters."""

import argparse
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import stage_compensation_source_adoption as source
import stage_compensation_spool_source_adoption as spool


def operate(action, **inputs):
    admit_parent = spool.exact_spool_parent

    @contextmanager
    def shared_parent():
        if source.BASE == spool.BASE:
            yield
        else:
            with admit_parent():
                yield

    # The independent evidence reader re-enters host check. It shares this exact
    # parent context while the original preflight and artifact checks still run.
    with patch.object(spool, "exact_spool_parent", shared_parent), shared_parent():
        return {"stage-adopt": source.stage_adopt, "audit-adopted": source.audit_adopted}[action](**inputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("stage-adopt", "audit-adopted"):
        command = commands.add_parser(action)
        paths = ("control", "offline", "host_pin", "run", "cleanup_path", "output")
        for name in (*paths, *(("pin",) if action == "stage-adopt" else ())):
            command.add_argument(name, type=lambda value: Path(value).resolve())
    operate(**vars(parser.parse_args()))
