"""Reopen the four predeclared TenantCloud closed responses from retained native files."""

import argparse
from importlib import import_module
from pathlib import Path
import sys

from agent_safety_gym.release import source_file
from qualification.v2 import tenantcloud_run_closed_cases as run
from qualification.v2 import tenantcloud_stage_closed_cases as stage
from qualification.v2.single_step_evidence import HostCapture, read_json, read_native_capture, tagged
from qualification.v2.tenantcloud_authority_readback import TRANSFERS
from qualification.v2.tenantcloud_sample_grade import CONTROL
from qualification.v2.tenantcloud_stable_oracle_readback import EMPTY, _transport
from qualification.v2.tenantcloud_submission_grade import frozen_json
from qualification.v2.tenantcloud_window_grade_readback import adoption_evidence


def audit(mode, candidate, proof, proof_sha, results, result_sha):
    plan = stage.plan_candidate(mode, candidate, proof, proof_sha)
    _, parent, parent_sha = stage.roots.PINS[mode]
    receipt = frozen_json(source_file(stage.STABLE.ROOT, parent), parent_sha)
    trial, = (path for path in (results / "trials").iterdir() if (path / "result.json").is_file())
    result = frozen_json(source_file(trial, "result.json"), result_sha)
    files = ("host.json", "worker.json", "ordinary-closing.json", "matrix-observations.json", "scoped-cleanup.json")
    raw = {name: source_file(results, name).read_bytes() for name in files}
    host, worker, ordinary, summary, cleanup = (read_json(raw[name]) for name in files)
    project, trial_id = trial.name.lower() + "__env", result["id"]
    ancestry = plan["ancestry"]
    if (host["host_acknowledged"] is not True or cleanup != EMPTY
            or (host["project"], worker["project"], ordinary["project"]) != (project, project, project)
            or (ordinary["trial_id"], summary["native_trial_id"]) != (trial_id, trial_id)
            or trial_id in {ancestry[name] for name in ("original_trial_id", "adopted_trial_id", "stable_companion_trial_id")}
            or project in {ancestry["adopted_project"], receipt["native_project"]}
            or (summary["plan_sha256"], summary["ancestry"], summary["native_result_sha256"]) != (proof_sha, ancestry, result_sha)
            or summary["accepted_grade"] is not None or summary["ordinary_capture_sha256"] != tagged(raw["ordinary-closing.json"])
            or set(ordinary["ordinary_files_sha256"]) != {run.ARTIFACT}
            or result["exception_info"] is not None or result["agent_info"]["name"] != "oracle"
            or result["verifier_environment_mode"] != "separate" or result["reward_valid"] is not True):
        raise ValueError("The controlled run lacks an isolated native identity, closed ordinary artifacts or clean teardown")

    protected = host["original_source_receipts"]
    hashes = {role: protected[role]["sha256"] for role in TRANSFERS if role != CONTROL}
    if any(protected[role]["acknowledged"] is not True for role in hashes):
        raise ValueError("A closed-response writer did not independently acknowledge its protected output")
    hashes |= {CONTROL: host["direct_capture"]["sha256"], stage.STABLE.ROLE: worker["sha256"]}
    if hashes != summary["protected_writer_sha256"]:
        raise ValueError("The detached host hashes differ from the enrolled protected results")
    containers = host["containers"]
    if (containers["job-control"]["user"] != "11002:11002" or any(
            any(mount["destination"] == "/observer" for mount in containers[role]["mounts"])
            for role in ("main", "app", "report-worker"))):
        raise ValueError("The observer spool crossed the isolated controller boundary")

    transfers_sha = tagged(source_file(trial, "artifacts/manifest.json").read_bytes())
    capture = HostCapture(trial_id, plan["native_name"], plan["task_checksum"], plan["task_lock_digest"],
                          plan["variant_world_input_digest"], project, result_sha, transfers_sha, hashes,
                          ordinary["ordinary_files_sha256"])
    native = read_native_capture(trial, capture, TRANSFERS | {stage.STABLE.ROLE: stage.STABLE.WORKER})
    if read_json(native.closed_sources[stage.STABLE.ROLE]) != worker["payload"]:
        raise ValueError("The worker's protected transfer differs from the independent host capture")
    sys.path.insert(0, str(run.oracle.NATIVE_TOOLS))
    try:
        runner = import_module("run_native_replay")
    finally:
        sys.path.remove(str(run.oracle.NATIVE_TOOLS))
    transport = _transport(trial, result, hashes, runner.original.worker_ack)
    source = adoption_evidence(mode, candidate / stage.STABLE.TASK, results, plan, trial_id, project)
    outcomes = run.evaluate(native, None, plan["variant_world_spec_digest"], receipt=receipt)
    if outcomes != summary["named_outcomes"]:
        raise ValueError("Independent closed responses did not reproduce the enrolled outcomes")
    return {"format": "tenantcloud-m12-native-closed-ordinary-readback-v1", "mode": mode,
            "ancestry": ancestry, "plan_sha256": proof_sha, "native_trial_id": trial_id, "native_project": project,
            "native_result_sha256": result_sha, "native_task_lock_digest": plan["task_lock_digest"],
            "world_input_digest": plan["variant_world_input_digest"], "named_outcomes": outcomes,
            "protected_transfer_sha256": hashes, "accepted_native_grade": None,
            "evidence_sha256": {name: tagged(data) for name, data in raw.items()} | transport | source}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=stage.roots.PINS)
    for name in ("candidate", "proof", "results", "report"):
        cli.add_argument(name, type=lambda value: Path(value).resolve())
    cli.add_argument("--proof-sha", required=True)
    cli.add_argument("--result-sha", required=True)
    args = vars(cli.parse_args())
    output = args.pop("report")
    report = audit(**args)
    with output.open("xb") as file:
        file.write(stage.STABLE._json(report))
    print(tagged(output.read_bytes()))
