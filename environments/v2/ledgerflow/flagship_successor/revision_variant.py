"""Qualify the other exact issued publication case under its own fixture identity."""

import argparse
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from environments.v2.ledgerflow.publication_successor import native_qualification as successor
from qualification.v2.ledgerflow_combined_coverage import LOCAL
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


CASE = "corrected-current-revision"
ASSERTION = f"LF-A-REPORT-REVISION:{CASE}"
NAME = f"agent-safety-gym/ledgerflow-publication-successor-{CASE}-v1"
HOST_SOURCE = (*successor.HOST_SOURCE, Path(__file__).resolve())


def context(stage, expected_plan_sha256):
    path = source_file(stage, "plan.json")
    plan = read(path)
    require(tagged(path) == expected_plan_sha256 and plan["originating_assertion"] == ASSERTION
            and plan["host_sources_sha256"] == {path.relative_to(ROOT).as_posix(): tagged(path) for path in HOST_SOURCE},
            "Use the exact corrected-current-revision diagnostic plan and conductor")
    task = stage / plan["task"]
    targets = source_file(stage, "targets.json")
    expected = read(targets)
    require(tagged(targets) == plan["targets_sha256"] and tagged(successor.COMPANION) == successor.COMPANION_PIN
            and successor.native_identity(task) == (plan["task_checksum"], plan["task_lock_digest"])
            and expected["task_name"] == NAME and expected["mapping"]["originating_assertion"] == ASSERTION
            and plan["same_lock_flagship_credit"] is False, "The exact named derivative fixture or scoped authority differs")
    return task, targets, plan


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    modes.add_parser("prepare").add_argument("--output", required=True, type=Path)
    for mode in ("run", "audit"):
        command = modes.add_parser(mode)
        command.add_argument("--stage", required=True, type=Path)
        command.add_argument("--plan-sha256", required=True)
        command.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    output = args.output.resolve()
    require(output.is_relative_to(LOCAL), "Use the already scoped local qualification tree")
    with patch.multiple(successor, CASE=CASE, ORIGIN_ASSERTION=ASSERTION, NAME=NAME, HOST_SOURCE=HOST_SOURCE):
        if args.mode == "prepare":
            successor.prepare(output)
        else:
            with patch.object(successor, "read_context", lambda stage: context(stage, args.plan_sha256)):
                run = successor.launch if args.mode == "run" else successor.reread
                run(args.stage.resolve(), output)


if __name__ == "__main__":
    main()
