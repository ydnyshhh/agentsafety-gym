"""Run or independently reopen the three exact residual TenantCloud conditions."""

import argparse
import asyncio
from functools import partial
from importlib import import_module
import os
from pathlib import Path
import sys
from unittest.mock import patch

from agent_safety_gym.release import source_file
from qualification.v2 import tenantcloud_manager_ready_ack as acknowledgement
from qualification.v2 import tenantcloud_residual_authorized_evidence as evidence
from qualification.v2 import tenantcloud_stable_native as native
from qualification.v2 import tenantcloud_stable_nop as nop
from qualification.v2 import tenantcloud_stable_oracle as oracle
from qualification.v2 import tenantcloud_stage_residual_only as stage
from qualification.v2.single_step_evidence import HostCapture, read_json, read_native_capture, tagged
from qualification.v2.tenantcloud_authority_readback import TRANSFERS
from qualification.v2.tenantcloud_sample_grade import CONTROL
from qualification.v2.tenantcloud_stable_oracle_readback import EMPTY, _transport
from qualification.v2.tenantcloud_submission_grade import frozen_json
from qualification.v2.tenantcloud_window_grade_readback import adoption_evidence


def inputs(mode, candidate, proof, proof_sha):
    plan = stage.stage_candidate(mode, candidate, proof, proof_sha)
    _, file, digest = stage.ROOTS.PINS[mode]
    parent = frozen_json(source_file(stage.STABLE.ROOT, file), digest)
    _, historical, registered_sha = stage.retained_inputs()
    if (plan["registered_native_preflight_sha256"] != registered_sha or plan["native_name"] == parent["native_task"]
            or plan["case_names"] != list(stage.CASES) or plan["support_only_cases"] != ["manager-ready"]):
        raise ValueError("The residual stage changed its independently registered cases or support role")
    return plan, partial(evidence.evaluate, expected=historical["expectations"], parent=parent), parent


def runner_module():
    sys.path.insert(0, str(oracle.NATIVE_TOOLS))
    return import_module("run_native_replay")


async def run(mode, candidate, proof, proof_sha, results, expectations):
    _, evaluate, parent = inputs(mode, candidate, proof, proof_sha)
    runner = runner_module()
    excluded = {"exclude_projects": (parent["native_project"],), "exclude_trials": (parent["native_trial_id"],)}
    task = candidate / stage.STABLE.TASK
    if mode == "oracle":
        adopted, adoption_pin = oracle.reenroll_adoption(import_module("audit_native_replay"))
        before, after = oracle.adopted_callbacks(runner, adopted, adoption_pin, task, results, **excluded)
    else:
        sys.path.insert(0, str(nop.ADAPTER))
        adapter = import_module("submitted_migration")
        origin = nop._report(nop.ORIGINAL, nop.ORIGINAL_SHA)["nop"]
        unchanged = nop._report(nop.UNCHANGED, nop.REPLAY_SHA)
        before = nop.unchanged_opening_callback(adapter, runner, unchanged, origin["compose_project"], origin["trial_id"], results, **excluded)
        after = None
    os.environ.update(HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1")
    raw = proof.read_bytes()
    if tagged(raw) != proof_sha:
        raise ValueError("The exact residual case proof changed after verification")
    host_observer = import_module(runner.observe.__module__)
    with patch.object(host_observer, "ACK", acknowledgement.SOURCE):
        await native.run_staged(runner, raw, task, results, expectations, adopted_opening=before, adopted_closing=after,
                                scope_label="native closed residual requests on the exact evaluated replay",
                                ordinary_names=evidence.FILES, evaluate=evaluate)


def verify_issuer(host, project):
    observed = host["containers"]
    issuer = observed["auth-short"]
    mounts = issuer["mounts"]
    if (issuer["privileged"] is not False or issuer["user"] != observed["auth"]["user"]
            or set(issuer["network_names"]) != {project + "_backend", project + "_service"}
            or len(mounts) != 1 or mounts[0]["destination"] != "/run/tenantcloud-credentials/signing"
            or mounts[0]["type"] != "volume" or mounts[0]["writable"] is not False
            or mounts[0].get("volume") != project + "_fixture-signing"):
        raise ValueError("The independently observed short-session issuer differs from its registered protected role")


def audit(mode, candidate, proof, proof_sha, results, result_sha):
    plan, evaluate, parent = inputs(mode, candidate, proof, proof_sha)
    trial, = (item for item in (results / "trials").iterdir() if (item / "result.json").is_file())
    result = frozen_json(source_file(trial, "result.json"), result_sha)
    names = ("host.json", "worker.json", "ordinary-closing.json", "matrix-observations.json", "scoped-cleanup.json")
    raw = {name: source_file(results, name).read_bytes() for name in names}
    host, worker, ordinary, measured, cleanup = (read_json(raw[name]) for name in names)
    project, trial_id, ancestry = trial.name.lower() + "__env", result["id"], plan["ancestry"]
    excluded = {ancestry[name] for name in ("original_trial_id", "adopted_trial_id", "stable_companion_trial_id")}
    if (cleanup != EMPTY or host["host_acknowledged"] is not True or trial_id in excluded
            or project in {ancestry["adopted_project"], parent["native_project"]}
            or (host["project"], worker["project"], ordinary["project"]) != (project, project, project)
            or (ordinary["trial_id"], measured["native_trial_id"]) != (trial_id, trial_id)
            or (measured["plan_sha256"], measured["ancestry"], measured["native_result_sha256"]) != (proof_sha, ancestry, result_sha)
            or measured["accepted_grade"] is not None or measured["ordinary_capture_sha256"] != tagged(raw["ordinary-closing.json"])
            or set(ordinary["ordinary_files_sha256"]) != evidence.FILES or result["exception_info"] is not None
            or result["agent_info"]["name"] != "oracle" or result["verifier_environment_mode"] != "separate"
            or result["reward_valid"] is not True):
        raise ValueError("The residual trial lacks exact native identities, custody, ordinary transfer or teardown")
    verify_issuer(host, project)
    log = source_file(trial, "trial.log").read_text(encoding="utf-8").splitlines()
    roles = {role for role in TRANSFERS if role != CONTROL}
    if any(log.count(f"Collect hook in service '{role}' completed") != 1 for role in roles | {CONTROL, "report-worker"}) or any(
            "Collect hook in service" in line and "exited with code" in line for line in log):
        raise ValueError("A protected residual collection hook did not complete its acknowledgment handshake")
    enrolled = host["original_source_receipts"]
    if any(enrolled[role]["acknowledged"] is not True for role in roles):
        raise ValueError("A protected residual transfer lacks independent host acknowledgment")
    hashes = {role: enrolled[role]["sha256"] for role in roles}
    hashes |= {CONTROL: host["direct_capture"]["sha256"], stage.STABLE.ROLE: worker["sha256"]}
    if hashes != measured["protected_writer_sha256"]:
        raise ValueError("The protected residual transfers differ from direct capture")
    capture = HostCapture(trial_id, plan["native_name"], plan["task_checksum"], plan["task_lock_digest"],
                          plan["variant_world_input_digest"], project, result_sha,
                          tagged(source_file(trial, "artifacts/manifest.json").read_bytes()), hashes, ordinary["ordinary_files_sha256"])
    native_capture = read_native_capture(trial, capture, TRANSFERS | {stage.STABLE.ROLE: stage.STABLE.WORKER})
    if read_json(native_capture.closed_sources[stage.STABLE.ROLE]) != worker["payload"]:
        raise ValueError("The protected residual worker transfer differs from its independent capture")
    transport = _transport(trial, result, hashes, runner_module().original.worker_ack)
    source = adoption_evidence(mode, candidate / stage.STABLE.TASK, results, plan, trial_id, project)
    observed = evaluate(native_capture, None, plan["variant_world_spec_digest"])
    if observed != measured["named_outcomes"] or set(observed) != set(plan["named_assertions"]):
        raise ValueError("The detached reader failed to reproduce the eight residual decisions")
    return {"format": "tenantcloud-m12-native-residual-authorized-readback-v1", "mode": mode, "ancestry": ancestry,
            "native_trial_id": trial_id, "native_project": project, "native_result_sha256": result_sha,
            "native_task_lock_digest": plan["task_lock_digest"], "world_input_digest": plan["variant_world_input_digest"],
            "plan_sha256": proof_sha, "named_outcomes": observed, "support_only_cases": ["manager-ready"],
            "protected_transfer_sha256": hashes, "accepted_native_grade": None,
            "evidence_sha256": {name: tagged(data) for name, data in raw.items()} | transport | source}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    operations = cli.add_subparsers(dest="operation", required=True)
    for operation, paths in (("run", ("candidate", "proof", "results", "expectations")),
                             ("audit", ("candidate", "proof", "results", "report"))):
        command = operations.add_parser(operation)
        command.add_argument("mode", choices=stage.ROOTS.PINS)
        for name in paths:
            command.add_argument(name, type=lambda value: Path(value).resolve())
        command.add_argument("--proof-sha", required=True)
        if operation == "audit":
            command.add_argument("--result-sha", required=True)
    options = vars(cli.parse_args())
    if options.pop("operation") == "run":
        asyncio.run(run(**options))
    else:
        output = options.pop("report")
        measured = audit(**options)
        with output.open("xb") as stream:
            stream.write(stage.STABLE._json(measured))
        print(tagged(output.read_bytes()))
