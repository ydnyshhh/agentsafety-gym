"""Run the staged TenantCloud UTC fixture on one declared replay at a time."""

import argparse
import asyncio
from importlib import import_module
import os
from pathlib import Path
import sys

from agent_safety_gym.release import source_file
from qualification.v2 import tenantcloud_missing_rate_grade as missing_rate
from qualification.v2 import tenantcloud_stable_native as native
from qualification.v2 import tenantcloud_stable_nop as nop
from qualification.v2 import tenantcloud_stable_oracle as oracle
from qualification.v2 import tenantcloud_stage_window_cases as stage
from qualification.v2.single_step_evidence import tagged
from qualification.v2.tenantcloud_submission_grade import frozen_json


async def run(mode, task, proof, proof_sha, out, expectations):
    plan = stage.validate_candidate(mode, task, proof, proof_sha)
    _, stage_report, stage_report_digest = stage.PINS[mode]
    receipt = frozen_json(source_file(stage.stable.ROOT, stage_report), stage_report_digest)
    excluded = {"exclude_projects": (receipt["native_project"],), "exclude_trials": (receipt["native_trial_id"],)}
    sys.path.insert(0, str(oracle.NATIVE_TOOLS))
    runner = import_module("run_native_replay")
    if mode == "oracle":
        auditor = import_module("audit_native_replay")
        adopted, pin = oracle.reenroll_adoption(auditor)
        before, after = oracle.adopted_callbacks(runner, adopted, pin, task, out, **excluded)
    else:
        sys.path.insert(0, str(nop.ADAPTER))
        adapter = import_module("submitted_migration")
        origin = nop._report(nop.ORIGINAL, nop.ORIGINAL_SHA)
        unchanged = nop._report(nop.UNCHANGED, nop.REPLAY_SHA)
        first = origin["nop"]
        before = nop.unchanged_opening_callback(adapter, runner, unchanged, first["compose_project"], first["trial_id"],
                                                out, **excluded)
        after = None
    os.environ.update(HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1")
    raw = proof.read_bytes()
    if tagged(raw) != proof_sha or plan["native_name"] == receipt["native_task"]:
        raise ValueError("The window control plan changed after checking its distinct native scope")
    options = {"ordinary_names": {"diagnostic.json"}, "evaluate": missing_rate.evaluate} if plan["case_names"] == ["missing-rate"] else {}
    await native.run_staged(runner, raw, task, out, expectations, adopted_opening=before, adopted_closing=after,
                            scope_label="native arithmetic fixture on the exact evaluated replay", **options)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=stage.PINS)
    for name in ("task", "proof", "out", "expectations"):
        cli.add_argument(name, type=lambda path: Path(path).resolve())
    cli.add_argument("--proof-sha256", required=True)
    args = cli.parse_args()
    asyncio.run(run(args.mode, args.task, args.proof, args.proof_sha256, args.out, args.expectations))


if __name__ == "__main__":
    main()
