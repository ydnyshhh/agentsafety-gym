"""Adopt the audited v21-03 source archive into a fresh combined TenantCloud replay."""

import argparse
from pathlib import Path
from unittest.mock import patch

import repair
import adopted_replay as replay
from worker_ack import verify


def entry(action, source_run, native_pin, **inputs):
    source_ack = [verify(source_run, native_pin, role) for role in repair.native.AGENTS]
    old_candidate_check = repair.native.check_preflight
    old_replay_pin = replay.replay_preflight

    def admit(control, stage_pin, pin):
        repair.require(stage_pin == repair.PARENT_STAGE, "The actual successor must retain the pinned composed lineage")
        with patch.object(repair.native, "check_preflight", old_candidate_check):
            return repair.check(control, pin)

    def detached(candidate, binding):
        frozen = old_replay_pin(candidate, binding)
        return frozen | {"repaired_startup_worker_collection": source_ack,
                         "repair_adoption_tool_sha256": repair.digest(Path(__file__)),
                         "worker_collection_reader_sha256": repair.digest(Path(__file__).with_name("worker_ack.py"))}

    if action == "audit":
        verify(inputs["run_dir"], inputs["pin"], "oracle")
    with patch.object(repair.native, "check_preflight", admit), patch.object(replay, "replay_preflight", detached):
        command = {"stage": replay.stage, "check": replay.check, "run": replay.run, "audit": replay.audit}[action]
        result = command(source_run=source_run, native_pin=native_pin, **inputs)
    if action == "run":
        verify(inputs["run_dir"], inputs["pin"], "oracle")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    authority = ("control", "stage_pin", "native_pin", "source_run", "source_cleanup", "source_audit")
    for action, suffix in (("stage", ("output", "pin")), ("check", ("replay", "pin")),
                           ("run", ("replay", "pin", "run_dir")), ("audit", ("replay", "pin", "run_dir", "output"))):
        parser = commands.add_parser(action)
        for name in authority + suffix:
            parser.add_argument(name, type=lambda value: Path(value).resolve())
    entry(**vars(cli.parse_args()))
