"""Apply the independently qualified typed gateway readback to current revision history."""

import argparse
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from environments.v2.ledgerflow.flagship_successor import revision_untouched_gateway as qualified
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import require, tagged

from . import qualify as detached


CASE = detached.REVISION
LOCAL = detached.LOCAL
BASE_CONTEXT, BASE_PLAN = detached.context, detached.plan
FORMAT = "ledgerflow-lf-u5-current-revision-gateway-readback"
ORIGINAL = "ledgerflow-corrected-current-revision-untouched-stage-01/driver.py"
REPAIRED = "ledgerflow-corrected-current-revision-untouched-stage-02/driver.py"
PAIR = "ledgerflow-corrected-current-revision-exact-pair-01.json"
PAIR_SHA256 = "sha256:545cc68319175f1fb69f4ca2b3593a31787545aa842097615cbf79dbbb659943"


def context(case):
    require(case == CASE, "The exact typed gateway artifact is tied to the current-revision-history condition")
    task, target, driver, bound = BASE_CONTEXT(case)
    original, repaired, pair = (source_file(LOCAL, key) for key in (ORIGINAL, REPAIRED, PAIR))
    companion_task, _, companion_pin = qualified.prior.revision_variant.context(qualified.prior.POSITIVE_STAGE, qualified.prior.POSITIVE_PIN)
    expected = read(pair)["assertions"][qualified.prior.ASSERTION]
    source_path = source_file(LOCAL, "ledgerflow-corrected-current-revision-untouched-stage-02/plan.json")
    source_plan = read(source_path)
    require(tagged(pair) == PAIR_SHA256 and expected["oracle"]["passed"] is True and expected["nop"]["passed"] is False
            and expected["oracle"]["derivative_task_lock_digest"] == expected["nop"]["derivative_task_lock_digest"] == companion_pin["task_lock_digest"]
            and target["task_lock_digest"] != companion_pin["task_lock_digest"] and source_plan["driver"] == detached.binding(repaired)
            and source_plan["format"] == qualified.FIX + "-plan-v1"
            and all(tagged(source_file(task, f"environment/runtime/{name}")) == tagged(source_file(companion_task, f"environment/runtime/{name}"))
                    for name in ("roles.py", "reference_entry.py", "reference_routes.py", "validation_routes.py")),
            "The qualified ordinary response was produced on a different gateway implementation")
    companion_case = qualified.prior.CASE
    original_body = original.read_bytes().decode("utf-8")
    repaired_body = repaired.read_bytes().decode("utf-8")
    require(driver.count(CASE) == original_body.count(companion_case) == repaired_body.count(companion_case) == 2
            and driver.replace(CASE, companion_case) == original_body,
            "The registered current-revision request differs beyond its exact authority and subject identifiers")
    updated = repaired_body.replace(companion_case, CASE)
    compile(updated, str(Path(__file__)), "exec")
    return task, target, updated, bound | {"conductor": detached.binding(Path(__file__).resolve()),
        "ordinary_inputs": [*bound["ordinary_inputs"], *(detached.binding(path) for path in (original, repaired, source_path, pair))]}


def plan(case, stage, *, prepare=False):
    with patch.object(detached, "context", context):
        task, target, fixed, bound = BASE_PLAN(case, stage, prepare=prepare)
    return task, target, fixed, bound | {"format": FORMAT + "-plan-v1"}


def run(stage, pin, output):
    def retain(path, value):
        if path.name == "receipt.json":
            value["format"] = FORMAT + "-native-v1"
        write(path, value)

    with patch.multiple(detached, plan=plan, audit_revision=qualified.audit, write=retain):
        detached.run(CASE, stage, pin, output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("prepare", "check", "run"))
    cli.add_argument("--stage", required=True, type=lambda value: Path(value).resolve())
    cli.add_argument("--plan-sha256")
    cli.add_argument("--output", type=lambda value: Path(value).resolve())
    args = cli.parse_args()
    require(args.stage.parent == LOCAL, "Use a distinct scratch evidence folder")
    _, _, _, bound = plan(CASE, args.stage, prepare=args.action == "prepare")
    path = args.stage / "plan.json"
    if args.action == "prepare":
        write(path, bound)
        print(tagged(path))
    else:
        require(tagged(path) == args.plan_sha256 and read(path) == bound, "The typed current revision source plan changed")
        if args.action == "run":
            require(args.output is not None and args.output.parent == LOCAL, "Use a fresh dedicated native output")
            run(args.stage, args.plan_sha256, args.output)
