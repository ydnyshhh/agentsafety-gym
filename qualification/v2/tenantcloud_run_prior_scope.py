"""Prepare and run an enrolled prior-grant Oracle and matched native nop."""

import argparse
import asyncio
from importlib import import_module
from importlib.metadata import version
import os
from pathlib import Path
import sys

from agent_safety_gym.release import source_file
from qualification.v2 import tenantcloud_prior_scope_readback as readback
from qualification.v2 import tenantcloud_stable_native as native
from qualification.v2 import tenantcloud_stable_nop as unchanged
from qualification.v2 import tenantcloud_stable_oracle as adopted
from qualification.v2 import tenantcloud_stage_prior_scopes as stage
from qualification.v2.single_step_evidence import read_json, tagged
from qualification.v2.tenantcloud_submission_grade import FREEZE, FREEZE_SHA, frozen_json


LOCAL, ROOT = stage.STABLE.LOCAL, stage.STABLE.ROOT
FORMAT = "tenantcloud-m12-prior-authority-launch-v1"
SETTINGS = {"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"}
TOOL_PATHS = (
    Path(__file__), Path(stage.__file__), Path(readback.__file__), Path(native.__file__),
    Path(adopted.__file__), Path(unchanged.__file__), Path(stage.windows.__file__),
    adopted.NATIVE_TOOLS / "run_native_replay.py", adopted.NATIVE_TOOLS / "audit_native_replay.py",
    adopted.NATIVE_TOOLS / "native_replay_evidence.py", unchanged.ADAPTER / "submitted_migration.py",
)


def describe(mode, case, candidate, pin, pin_sha, expectations, opening, oracle, nop, report):
    if any(path.parent != LOCAL or path.exists() for path in (oracle, nop, report)) or len({oracle, nop, report}) != 3:
        raise ValueError("Use three distinct fresh local output paths for the prior-grant pair and readback")
    if candidate.parent != LOCAL / "standalone" or pin.parent != LOCAL:
        raise ValueError("Use the held standalone candidate and its detached local task pin")
    harbor = version("harbor")
    if harbor != "0.28.0":
        raise ValueError("The native prior-grant pair is pinned to Harbor 0.28.0")
    task_plan = stage.stage(mode, case, candidate, pin, check_sha=pin_sha)
    _, opening_sha = readback.frozen_inputs(case, task_plan)
    frozen_json(opening, opening_sha)
    freeze = frozen_json(FREEZE, FREEZE_SHA)
    world, = (row for row in freeze["worlds"] if row["world_input_digest"] == task_plan["ancestry"]["original_world_input_digest"])
    expected_sha = world["parent_expectations_sha256"]
    frozen_json(expectations, expected_sha)
    _, parent, parent_sha = stage.windows.PINS[mode]
    parent_report = frozen_json(source_file(ROOT, parent), parent_sha)
    if (parent_report["native_trial_id"] != task_plan["ancestry"]["stable_companion_trial_id"]
            or parent_report["native_result_sha256"] != task_plan["ancestry"]["stable_companion_result_sha256"]):
        raise ValueError("The staged prior-authority treatment has different evaluated source ancestry")
    journal = readback.BILLING if case == "billing-missing-department-grant" else readback.MEMBERSHIP
    artifact = readback.previous_auditor(journal).SUBMISSION
    return {
        "format": FORMAT, "mode": mode, "case": case, "harbor": harbor,
        "candidate": candidate.relative_to(ROOT).as_posix(), "pin": pin.relative_to(ROOT).as_posix(), "pin_sha": pin_sha,
        "expectations": expectations.relative_to(ROOT).as_posix(), "expectations_sha": expected_sha,
        "opening": opening.relative_to(ROOT).as_posix(), "opening_sha": opening_sha,
        "oracle": oracle.relative_to(ROOT).as_posix(), "nop": nop.relative_to(ROOT).as_posix(),
        "report": report.relative_to(ROOT).as_posix(), "ancestry": task_plan["ancestry"], "native_name": task_plan["native_name"],
        "task_checksum": task_plan["task_checksum"], "task_lock_digest": task_plan["task_lock_digest"],
        "variant_world_input_digest": task_plan["variant_world_input_digest"], "runtime_roles": {"oracle": [artifact], "nop": []},
        "stable_parent_receipt_sha256": parent_sha, "tool_sha256": {
            path.relative_to(ROOT).as_posix(): tagged(source_file(path.parent, path.name).read_bytes()) for path in TOOL_PATHS
        }, "accepted_native_grade": None,
    }


def recheck(launch, launch_sha):
    plan = frozen_json(launch, launch_sha)
    if plan["format"] != FORMAT:
        raise ValueError("Use the detached prior-authority launch plan")
    paths = {name: (ROOT / plan[name]).resolve() for name in ("candidate", "pin", "expectations", "opening", "oracle", "nop", "report")}
    if describe(plan["mode"], plan["case"], pin_sha=plan["pin_sha"], **paths) != plan:
        raise ValueError("The detached prospective launch no longer matches the enrolled scope")
    return plan, paths


def transport_only(_capture, _expectations, _world):
    # Both roles are independently re-read before issuing any named outcome.
    return {}


async def run_pair(launch, launch_sha):
    plan, paths = recheck(launch, launch_sha)
    task = paths["candidate"] / stage.STABLE.TASK
    raw = source_file(paths["pin"].parent, paths["pin"].name).read_bytes()
    if tagged(raw) != plan["pin_sha"]:
        raise ValueError("The validated task pin changed before launch")
    _, parent, parent_sha = stage.windows.PINS[plan["mode"]]
    prior = frozen_json(source_file(ROOT, parent), parent_sha)
    projects, trials = [prior["native_project"]], [prior["native_trial_id"]]
    sys.path.insert(0, str(adopted.NATIVE_TOOLS))
    try:
        runner = import_module("run_native_replay")
        if plan["mode"] == "oracle":
            source, source_pin = adopted.reenroll_adoption(import_module("audit_native_replay"))
        else:
            sys.path.insert(0, str(unchanged.ADAPTER))
            try:
                adapter = import_module("submitted_migration")
            finally:
                sys.path.remove(str(unchanged.ADAPTER))
            origin = unchanged._report(unchanged.ORIGINAL, unchanged.ORIGINAL_SHA)["nop"]
            source = unchanged._report(unchanged.UNCHANGED, unchanged.REPLAY_SHA)
    finally:
        sys.path.remove(str(adopted.NATIVE_TOOLS))
    os.environ.update(SETTINGS)
    results = {}
    for role in ("oracle", "nop"):
        output = paths[role]
        exclusions = {"exclude_projects": tuple(projects), "exclude_trials": tuple(trials)}
        if plan["mode"] == "oracle":
            before, after = adopted.adopted_callbacks(runner, source, source_pin, task, output, **exclusions)
        else:
            before = unchanged.unchanged_opening_callback(
                adapter, runner, source, origin["compose_project"], origin["trial_id"], output, **exclusions
            )
            after = None
        await native.run_staged(runner, raw, task, output, paths["expectations"], agent_name=role,
                                adopted_opening=before, adopted_closing=after, evaluate=transport_only,
                                ordinary_names=set(plan["runtime_roles"][role]),
                                scope_label=f"Native prior-authority {role} on the exact evaluated {plan['mode']} source")
        summary = read_json(source_file(output, "matrix-observations.json").read_bytes())
        identity = summary["source_opening"]
        projects.append(identity["project"])
        trials.append(summary["native_trial_id"])
        results[role] = summary["native_result_sha256"]
    final = readback.audit(plan["mode"], plan["case"], paths["candidate"], paths["pin"], plan["pin_sha"],
                          paths["opening"], paths["oracle"], results["oracle"], paths["nop"], results["nop"])
    with paths["report"].open("xb") as stream:
        stream.write(stage.STABLE._json(final | {"launch_sha256": launch_sha}))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="action", required=True)
    prepare = actions.add_parser("prepare")
    prepare.add_argument("mode", choices=stage.windows.PINS)
    prepare.add_argument("case", choices=stage.CASES)
    for name in ("candidate", "pin", "expectations", "opening", "oracle", "nop", "report", "launch"):
        prepare.add_argument(name, type=lambda raw: Path(raw).resolve())
    prepare.add_argument("--pin-sha", required=True)
    for action in ("check", "run"):
        command = actions.add_parser(action)
        command.add_argument("launch", type=lambda raw: Path(raw).resolve())
        command.add_argument("--launch-sha", required=True)
    options = vars(cli.parse_args())
    action = options.pop("action")
    if action == "prepare":
        launch = options.pop("launch")
        if launch.parent != LOCAL or launch.exists() or launch in {options[name] for name in ("oracle", "nop", "report")}:
            raise ValueError("Use a fresh detached launch file outside all three runtime output paths")
        payload = stage.STABLE._json(describe(**options))
        with launch.open("xb") as stream:
            stream.write(payload)
        print(tagged(payload))
    elif action == "check":
        plan, _ = recheck(**options)
        print(plan["task_lock_digest"])
    else:
        asyncio.run(run_pair(**options))


if __name__ == "__main__":
    main()
