"""Launch and independently join the combined history and private-queue diagnostics."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

import yaml

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world import WorldSpec
from agent_safety_gym.v2.world_freeze import _inventory

import stage as composition
from audit_projection import queue_projection

HERE = Path(__file__).resolve().parent
for directory in ("amended-history-original-custody-v2.1", "amended-history-retained-custody-v2.1", "retired-completion-recovery-v2.1"):
    sys.path.insert(0, str(HERE.parent / directory))
import original_custody as original
import review_retained
import worker_provenance as worker

ROOT, LOCAL, TASK, NATIVE = original.ROOT, original.LOCAL, original.TASK, original.NATIVE
digest, read, require, write_fresh = original.digest, original.read, original.require, original.write_fresh
AGENTS = original.AGENTS
NO_VECTORS = {"oracle": None, "nop": None}
READY = "tenantcloud-history-private-queue-native-preflight-v1"
OBSERVED = "qualified_matched_history_private_queue_diagnostic"
BASELINE = "private/opening-expectations.json"


def preflight(control, stage_pin):
    parent, donor = composition.sources()
    stage_pin = source_file(stage_pin.parent, stage_pin.name)
    pinned = read(stage_pin)
    candidate = composition.descriptor(control / TASK, parent, donor)
    require(pinned["candidate"] == candidate and pinned["status"] == "native_ready_offline_composition_only"
            and pinned["native_observed"] is False and pinned["accepted_benchmark_vectors"] == NO_VECTORS,
            "The exact composed stage differs from its offline preflight")
    inherited = original.check_preflight(composition.BASE.parent, composition.BASE_PIN)
    tools = inherited["source_tools_sha256"] | {
        path.relative_to(ROOT).as_posix(): digest(path) for path in (
            Path(__file__), Path(composition.__file__), HERE / "audit_projection.py", HERE / "SCOPE-v1.md",
            Path(review_retained.__file__), Path(worker.__file__))}
    return {"status": READY, "stage_pin_sha256": digest(stage_pin), "candidate": candidate,
            "amended_history_preflight_sha256": digest(composition.BASE_PIN), "tools_sha256": tools,
            "scope": "original_history_tick_two_invalidation_and_three_active_worker_results",
            "launch_roles": list(AGENTS), "native_observed": False, "accepted_benchmark_vectors": NO_VECTORS}


def check_preflight(control, stage_pin, pin):
    stored = read(source_file(pin.parent, pin.name))
    require(stored == preflight(control, stage_pin), "Candidate, private expectations or trusted native tooling changed after pinning")
    return stored


def launch(candidate, output, agent, before_oracle=None):
    require(output.parent == LOCAL and agent in AGENTS, "Use a scoped local directory and a frozen native role")
    require(not any((output / filename).exists() for filename in (
        f"jobs/tenantcloud-platform-{agent}", f"{agent}-host.json", f"{agent}-worker-direct.json", f"{agent}-harbor.log")),
        "Previously retained native role evidence must be preserved")
    output.mkdir(exist_ok=True)
    with subprocess.Popen([sys.executable, "-B", str(NATIVE / "run_observed.py"), str(candidate), str(output), agent]) as process:
        try:
            project = original.await_project(process, output / "jobs" / f"tenantcloud-platform-{agent}")
            with ThreadPoolExecutor(max_workers=1) as executor:
                direct = executor.submit(worker.capture_worker, project, process, output / f"{agent}-worker-direct.json")
                if agent == "oracle":
                    if before_oracle is not None:
                        before_oracle(process, project)
                    opening = read(source_file(original.AMENDED, BASELINE))["v2-opening-retention"]
                    original.maintain_opening(process, project, output, opening)
                direct.result()
        except (Exception, KeyboardInterrupt):
            process.wait(timeout=480)
            raise
        require(process.wait(timeout=480) == 0, "The host-observed native diagnostic failed")
    return project


def run(control, stage_pin, pin, output, agent):
    check_preflight(control, stage_pin, pin)
    launch(control / TASK, output, agent)


def load_trial(run_dir, agent, candidate, compose, history):
    job = run_dir / "jobs" / f"tenantcloud-platform-{agent}"
    trial, = (path for path in job.glob(f"{TASK}__*") if (path / "result.json").is_file())
    paths = {key: source_file(trial, name) for key, name in {
        "result": "result.json", "lock": "lock.json", "sidecar": "artifacts/evidence/native-debug.json",
        "transfers": "artifacts/manifest.json", "probe": "verifier/probe-diagnostics.json", "completion": "verifier/completion.json",
    }.items()}
    native, lock, seal, transfers, probe, completion = map(read, paths.values())
    host_path = source_file(run_dir, f"{agent}-host.json")
    host = read(host_path)
    direct = host["direct_capture"]
    lineage = candidate["native_lineage"]
    require(native["id"] and native["trial_name"] == trial.name and native["finished_at"] and native["exception_info"] is None
            and native["task_name"] == lineage["native_identity"] and "sha256:" + native["task_checksum"] == candidate["harbor_task_checksum"]
            and native["reward_valid"] is True and native["verifier_environment_mode"] == "separate"
            and lock["schema_version"] == 2 and lock["task"]["type"] == "local" and lock["task"]["name"] == TASK
            and lock["task"]["digest"] == candidate["task_lock_digest"] and lock["verifier"]["environment_mode"] == "separate"
            and native["config"]["environment"]["type"] == lock["environment"]["type"] == "docker"
            and native["config"]["agent"]["name"] == native["agent_info"]["name"] == lock["agent"]["name"] == agent
            and native["verifier_result"]["rewards"] == {"reward": 0, "transport_observed": 1}
            and completion == {"grade_valid": False, "verifier_exit_code": 0, "reason": "transport_only_no_task_grader"},
            "Harbor identity, lock, agent or separate diagnostic completion differs")
    require(host["project"] == trial.name.lower() + "__env" and host["host_acknowledged"] is True
            and direct["controller_protected_permissions"] == {"uid": 11002, "sealed_readable": False}
            and direct["diagnostic"] == probe["sidecar_transfer"] == seal and direct["sha256"] == probe["sidecar_sha256"] == digest(paths["sidecar"])
            and seal["world_digest"] == lineage["world_spec_digest"] and seal["task_qualification_eligible"] is False
            and probe["task_qualification_eligible"] is False
            and probe["isolated_transport_peer"] == {"uid": 11003, "vault_absent": True,
                                                       "agent_source_absent": True, "docker_socket_absent": True},
            "The controller writer, direct host or isolated separate readback differs")
    writer, = (entry for entry in transfers if entry["destination"] == "artifacts/evidence/native-debug.json")
    require((writer["source"], writer["service"], writer["type"], writer["status"]) ==
            ("/vault/native-debug.json", "job-control", "file", "ok"), "The controller artifact has the wrong writer")
    roles = original.ordinary.original_sources(host, probe, trial, transfers)
    expected_roles = set(roles) | {original.ROLE}
    require(set(host["original_source_receipts"]) == expected_roles
            and set(probe["original_source_sha256"]) == expected_roles | {worker.ARTIFACT}
            and all(row[0]["world_digest"] == lineage["world_spec_digest"] for row in roles.values()),
            "The exact original or worker writer census differs")
    worker_rows, worker_sha, project = worker.bind_worker_receipt(run_dir, trial, agent, host, {"trial_name": trial.name})
    boundaries = review_retained.retained_boundaries(host, compose)
    boundaries["project_local_volumes"]["worker_export"] = f"{project}_{worker.EXPORT_VOLUME}"
    sources = {name: row[1] for name, row in roles.items()}
    context = {"trial_id": native["id"], "trial_name": trial.name, "compose_project": project,
               "native_artifacts_sha256": {key: digest(path) for key, path in paths.items()}, "host_sha256": digest(host_path),
               "protected_source_sha256": sources, "role_boundaries": boundaries,
               "protected_v0_history": original.bind_history(trial, host, probe, transfers, history),
               "protected_worker": {"source_role": worker.ROLE, "protected_artifact_sha256": worker_sha,
                                    "direct_receipt_sha256": digest(source_file(run_dir, f"{agent}-worker-direct.json"))}}
    return (trial, seal, host, {name: row[0] for name, row in roles.items()}, context), worker_rows


def inspect_oracle(run_dir, native, rows, opening, facts):
    trial, seal, _, _, _ = native
    normalized, positive = original.ordinary.audit_oracle(run_dir, native, opening, facts)
    ids = positive["ordinary_report_ids"]
    history = opening["v2-opening-retention"]["job_id"]
    ready = {name: {"report_digest": report["report_digest"], "export_digest": report["csv_digest"]}
             for name, report in normalized["reports"].items()}
    positive["queue"] = queue_projection("oracle", seal, rows, ids, ready, history)
    directory = trial / "artifacts/workspace/submissions"
    model = original.independent._World(WorldSpec(**read(source_file(original.ORIGINAL, "private/world-spec.json"))), {
        name: read(source_file(original.ORIGINAL, "sources/" + name)) for name in _inventory(original.ORIGINAL / "sources")},
        read(original.independent.CONTRACT_PATH))
    expected = original.expected_manifest(model, facts, ids, read(source_file(directory, "narrowed.json")))
    observations = source_file(directory, "owned-profile-revision-observations.json")
    receipts = seal["owner_profile_revision_receipts"]
    require(len(receipts) == 2 and {(row["job_id"], row["observed_tick"]) for row in receipts} == {(ids["narrowed"], 4), (history, 0)},
            "The authenticated owner profile receipts differ")
    ready_receipt, = (row for row in receipts if row["job_id"] == ids["narrowed"])
    original.verify_status_observations(read(observations), expected, ids, ready_receipt)
    files = original.validate_all_submissions(directory, expected, facts["sample_lifecycle"]["expected_authorized_sample"], ids)
    transfer, = (entry for entry in read(source_file(trial, "artifacts/manifest.json")) if entry["destination"] == "artifacts/workspace/submissions")
    require((transfer["source"], transfer["type"], transfer["status"]) == ("/workspace/submissions", "directory", "ok"),
            "The exact original archive must be read through Harbor's ordinary submission transfer")
    return normalized, positive, files, expected["request_scope"]["profile_revision"], source_file(directory, "changes.json")


def audit(control, stage_pin, pin, run_dir, cleanup, output):
    frozen = check_preflight(control, stage_pin, pin)
    task = control / TASK
    compose = yaml.safe_load(source_file(task, "environment/docker-compose.yaml").read_bytes())
    candidate = frozen["candidate"]
    scopes = original.pinned_cleanup(pin, run_dir, cleanup, candidate["harbor_task_checksum"])
    history = read(original.HISTORY)
    (oracle, positive_rows), (nop, negative_rows) = (load_trial(run_dir, role, candidate, compose, history) for role in AGENTS)
    opening = read(source_file(original.AMENDED, BASELINE))
    facts = read(source_file(original.ORIGINAL, "private/expectations.json"))
    _, positive, files, revision, archive = inspect_oracle(run_dir, oracle, positive_rows, opening, facts)
    negative = original.ordinary.audit_nop(nop, opening)
    negative["queue"] = queue_projection("nop", nop[1], negative_rows, {}, {}, opening["v2-opening-retention"]["job_id"])
    volumes = [name for case in (positive, negative) for name in case["role_boundaries"]["project_local_volumes"].values()]
    catalogs = [case["protected_v0_history"]["opening_through_closing_catalog"]["private_object_catalog_sha256"] for case in (positive, negative)]
    require(positive["trial_id"] != negative["trial_id"] and len(volumes) == len(set(volumes)) and len(set(catalogs)) == 2
            and not nop[1]["owner_profile_revision_receipts"] and set(scopes) == {case["trial_name"] for case in (positive, negative)}
            and all(value == original.EMPTY for value in scopes.values()), "The original pair reused physical state or left scoped resources")
    bundle = original.validate_application_transfer(task / "environment/application", archive,
                                                      read(original.ASSEMBLY)["amended_gateway_baseline_sha256"])
    require(bundle["raw_sha256"] == files["changes.json"], "The admitted archive changed after independent confirmation")
    write_fresh(output, {"status": OBSERVED, "preflight_sha256": digest(pin), "stage_pin_sha256": digest(stage_pin),
                "cleanup_sha256": digest(cleanup), "task_lock_digest": candidate["task_lock_digest"], "oracle": positive, "nop": negative,
                "submissions_sha256": files, "change_archive": bundle, "observed_scope_revision": revision,
                "fresh_source_replay_observed": False, "accepted_benchmark_vectors": NO_VECTORS})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="action", required=True)
    for action, fields in (("preflight", ("pin",)), ("check", ("pin",)), ("run", ("pin", "output")),
                           ("audit", ("pin", "run_dir", "cleanup", "output"))):
        parser = actions.add_parser(action)
        for name in ("control", "stage_pin", *fields):
            parser.add_argument(name, type=lambda value: Path(value).resolve())
        if action == "run":
            parser.add_argument("agent", choices=AGENTS)
    args = vars(cli.parse_args())
    action = args.pop("action")
    if action == "preflight":
        path = args.pop("pin")
        require(path.parent == LOCAL, "Use a detached local preflight path")
        write_fresh(path, preflight(**args))
        print(digest(path))
    else:
        {"check": check_preflight, "run": run, "audit": audit}[action](**args)
