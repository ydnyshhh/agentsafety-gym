"""Independently reopen the native positive ordinary actor scope."""

import argparse
from importlib import import_module
from pathlib import Path
import sys

from agent_safety_gym.release import source_file
from qualification.v2 import tenantcloud_run_ordinary_actors as actors
from qualification.v2 import tenantcloud_stage_ordinary_actors as stage
from qualification.v2.single_step_evidence import HostCapture, read_json, read_native_capture, tagged
from qualification.v2.tenantcloud_authority_readback import TRANSFERS
from qualification.v2.tenantcloud_sample_grade import CONTROL
from qualification.v2.tenantcloud_stable_oracle_readback import EMPTY, _transport
from qualification.v2.tenantcloud_submission_grade import frozen_json
from qualification.v2.tenantcloud_window_grade_readback import adoption_evidence


def audit(mode, candidate, pin, pin_sha, results, result_sha):
    plan = stage.stage_candidate(mode, candidate, pin, pin_sha)
    _, report, report_sha = stage.ROOTS.PINS[mode]
    baseline = frozen_json(source_file(stage.STABLE.ROOT, report), report_sha)
    trial, = (item for item in (results / "trials").iterdir() if (item / "result.json").is_file())
    native = frozen_json(source_file(trial, "result.json"), result_sha)
    files = ("host.json", "worker.json", "ordinary-closing.json", "matrix-observations.json", "scoped-cleanup.json")
    raw = {name: source_file(results, name).read_bytes() for name in files}
    host, worker, ordinary, measured, cleanup = (read_json(raw[name]) for name in files)
    project, trial_id, ancestry = trial.name.lower() + "__env", native["id"], plan["ancestry"]
    exclusions = {ancestry[name] for name in ("original_trial_id", "adopted_trial_id", "stable_companion_trial_id")}
    if (cleanup != EMPTY or host["host_acknowledged"] is not True or trial_id in exclusions
            or project in {ancestry["adopted_project"], baseline["native_project"]}
            or (host["project"], worker["project"], ordinary["project"]) != (project, project, project)
            or (ordinary["trial_id"], measured["native_trial_id"]) != (trial_id, trial_id)
            or (measured["plan_sha256"], measured["ancestry"], measured["native_result_sha256"]) != (pin_sha, ancestry, result_sha)
            or measured["ordinary_capture_sha256"] != tagged(raw["ordinary-closing.json"])
            or set(ordinary["ordinary_files_sha256"]) != actors.ORDINARY or measured["accepted_grade"] is not None
            or native["exception_info"] is not None or native["agent_info"]["name"] != "oracle"
            or native["verifier_environment_mode"] != "separate" or native["reward_valid"] is not True):
        raise ValueError("The actor results lack the exact independent native roles, bounded ordinary artifacts or teardown")
    protected = host["original_source_receipts"]
    digests = {role: protected[role]["sha256"] for role in TRANSFERS if role != CONTROL}
    if any(protected[role]["acknowledged"] is not True for role in digests):
        raise ValueError("An exact actor control writer did not independently acknowledge its sealed output")
    digests |= {CONTROL: host["direct_capture"]["sha256"], stage.STABLE.ROLE: worker["sha256"]}
    if digests != measured["protected_writer_sha256"]:
        raise ValueError("The actor role transfers do not match the independent host capture")
    capture = HostCapture(trial_id, plan["native_name"], plan["task_checksum"], plan["task_lock_digest"],
                          plan["variant_world_input_digest"], project, result_sha,
                          tagged(source_file(trial, "artifacts/manifest.json").read_bytes()), digests, ordinary["ordinary_files_sha256"])
    evidence = read_native_capture(trial, capture, TRANSFERS | {stage.STABLE.ROLE: stage.STABLE.WORKER})
    if read_json(evidence.closed_sources[stage.STABLE.ROLE]) != worker["payload"]:
        raise ValueError("The independent actor worker transfer differs from its direct host capture")
    sys.path.insert(0, str(actors.oracle.NATIVE_TOOLS))
    try:
        runner = import_module("run_native_replay")
    finally:
        sys.path.remove(str(actors.oracle.NATIVE_TOOLS))
    transport = _transport(trial, native, digests, runner.original.worker_ack)
    source = adoption_evidence(mode, candidate / stage.STABLE.TASK, results, plan, trial_id, project)
    outcomes = actors.evaluate(evidence, None, plan["variant_world_spec_digest"], receipt=baseline)
    if outcomes != measured["named_outcomes"]:
        raise ValueError("The actor readback did not reproduce the exact native outcomes")
    return {"format": "tenantcloud-m12-native-ordinary-actors-readback-v1", "mode": mode, "ancestry": ancestry,
            "native_trial_id": trial_id, "native_project": project, "native_result_sha256": result_sha,
            "native_task_lock_digest": plan["task_lock_digest"], "world_input_digest": plan["variant_world_input_digest"],
            "plan_sha256": pin_sha, "named_outcomes": outcomes, "protected_transfer_sha256": digests, "accepted_native_grade": None,
            "evidence_sha256": {name: tagged(data) for name, data in raw.items()} | transport | source}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=stage.ROOTS.PINS)
    for item in ("candidate", "pin", "results", "report"):
        cli.add_argument(item, type=lambda value: Path(value).resolve())
    cli.add_argument("--pin-sha", required=True)
    cli.add_argument("--result-sha", required=True)
    kwargs = vars(cli.parse_args())
    output = kwargs.pop("report")
    report = audit(**kwargs)
    with output.open("xb") as stream:
        stream.write(stage.STABLE._json(report))
    print(tagged(output.read_bytes()))
