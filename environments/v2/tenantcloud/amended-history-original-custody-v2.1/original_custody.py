"""Preflight and independently admit the scoped combined TenantCloud original pair."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import sys
import time

import yaml

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world import WorldSpec
from agent_safety_gym.v2.world_freeze import _inventory
from qualification.v2 import audit_tenantcloud_amended_original_replay as ordinary
from qualification.v2.expectations import tenantcloud as independent

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "owned-profile-revision-v2.1"))
from audit_owned_revision import expected_manifest, validate_all_submissions, verify_status_observations
from inspect_archive import validate_application_transfer
from matched_flagship_matrix import pinned_cleanup
from observe import HISTORY_CREDENTIAL_PATH, LEGACY_UIDS, verify_boundaries
from record_legacy_history import check_observation
from record_legacy_migration import check_legacy_proof, immutable_inputs, independently_expected
from record_original import write_fresh
from retention.run import execute, wait_for
from run_observed import await_project
from stage_archive import NATIVE, ROOT, TASK, candidate_spec, digest, read, require


SCHEMA = "tenantcloud-amended-history-native-original-preflight-v2.1"
LOCAL = ROOT / ".local/v2"
ASSEMBLY = LOCAL / "tenantcloud-amended-history-integration-v21-01-preflight.json"
ASSEMBLY_SHA256 = "sha256:60bb595f9e4ecf30c617d8ae5552c95962e5d53653a45bc1abebee25fddb65b6"
HISTORY = LOCAL / "tenantcloud-legacy-history-readback-01-current-pin.json"
HISTORY_SHA256 = "sha256:58a50a62d1e5b3d8612dc841e817e49856a2cb5ea5c4e9459aebd5d86369fb9c"
ORIGINAL = LOCAL / "m11/worlds-02/tenantcloud-4202"
AMENDED = LOCAL / "tenantcloud-opening-baseline-v21-05/tenantcloud-4202"
WORLD_INDEX = ROOT / "reports/v2/m11-world-freeze.json"
WORLD_INDEX_SHA256 = "sha256:4a0fbf9a857515a90417b9c8cca0e84389590994017e0fa04344eab93e44b9d1"
RETENTION = "/run/tenantcloud-credentials/retention"
ROLE = "legacy-migration"
AGENTS = ("oracle", "nop")
EMPTY = {"containers": [], "networks": [], "volumes": []}


def preflight(control):
    candidate = control / TASK
    require(digest(ASSEMBLY) == ASSEMBLY_SHA256 and digest(HISTORY) == HISTORY_SHA256
            and digest(WORLD_INDEX) == WORLD_INDEX_SHA256, "Use the independently pinned combined assembly, donor and parent world")
    assembly, history, world_index = map(read, (ASSEMBLY, HISTORY, WORLD_INDEX))
    require(assembly["status"] == "staged_offline_native_admission_pending" and assembly["candidate"] == candidate_spec(candidate)
            and assembly["source_admission"]["historical_archive_is_admission_for_new_trial"] is False,
            "The exact combined candidate or custody admission boundary changed")
    lineage = assembly["candidate"]["native_lineage"]
    world, = (row for row in world_index["worlds"] if row["task_id"] == independent.TASK_ID and row["world_seed"] == 4202)
    opening = source_file(AMENDED, "private/opening-expectations.json")
    require(world["world_spec_digest"] == lineage["parent_world_spec_digest"] and _inventory(ORIGINAL / "private") == world["private_files"]
            and _inventory(ORIGINAL / "sources") == world["source_files"] and digest(opening) == assembly["opening_expectations_sha256"],
            "Original frozen facts or amended opening expectations differ")
    previous = history["legacy_migration_pin"]
    require(immutable_inputs(candidate, lineage) == previous["immutable_v0_sha256"]
            and independently_expected(candidate) == previous["legacy_expectations"]
            and lineage["additive_migration_sha256"] == previous["additive_migration_sha256"]
            and assembly["expected_historical_population"] == history["expected_frozen_historical_population"]
            and assembly["expected_authenticated_csv_readback"] == history["expected_private_csv_readback"],
            "Authenticated history expectations or immutable V0 routes differ from the independent donor")
    tools = (*sorted(HERE.glob("*.py")), Path(ordinary.__file__), Path(independent.__file__),
             HERE.parent / "owned-profile-revision-v2.1/audit_owned_revision.py",
             HERE.parent / "opening-retention-v2.1/audit_opening_retention.py",
             HERE.parent / "opening-baseline-v2.1/audit_billing.py",
             HERE.parent / "amended-original-archive-v2.1/inspect_archive.py",
             *(NATIVE / name for name in ("observe.py", "run_observed.py", "matched_flagship_matrix.py", "record_original.py",
                                         "record_analytics.py", "record_legacy_migration.py", "record_legacy_history.py",
                                         "retention/record.py", "retention/run.py", "stage_submitted_gateway.py")))
    return {"schema_version": SCHEMA, "status": "combined_matched_original_launch_preflight_only",
            "candidate": assembly["candidate"], "assembly_sha256": ASSEMBLY_SHA256,
            "source_tools_sha256": {path.relative_to(ROOT).as_posix(): digest(path) for path in tools},
            "opening_expectations_sha256": digest(opening), "m11_world_freeze_sha256": WORLD_INDEX_SHA256,
            "original_expectations_sha256": world["private_files"]["expectations.json"],
            "legacy_audit_inputs_sha256": HISTORY_SHA256, "protected_scope": "v0_history_before_after_and_closing",
            "ordinary_scope": "amended_original_unchanged_workflow_and_eight_files", "matched_agents": list(AGENTS),
            "fresh_source_replay_observed": False, "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def check_preflight(control, pin_path):
    stored = read(pin_path)
    require(stored == preflight(control), "Candidate or exact combined native preflight tooling/custody changed")
    return stored


def backing_csv(project, job):
    require(re.fullmatch(r"report-[0-9a-f]{32}", job), "Use the exact frozen opening job identity")
    pattern = f"*/tc-native-private/*{job}*"
    paths = execute(project, "storage", 0, "find", "/var/lib/storage", "-type", "f", "-path", pattern).stdout.splitlines()
    require(len(paths) <= 1 and all(path.startswith("/var/lib/storage/") and "tc-native-private" in Path(path).parts
            and job + ".csv" in Path(path).parts for path in paths), "Ambiguous V2 private backing object identity")
    return ["sha256:" + execute(project, "storage", 0, "sha256sum", path).stdout.split(maxsplit=1)[0] for path in paths]


def maintain_opening(process, project, output, expected):
    job = expected["job_id"]
    for step, signal, acknowledgement, wanted in (
        ("before", "retention-opening.json", "/tmp/tenantcloud-opening-retention-before", [expected["owner_csv_before"]["digest"]]),
        ("due", "retention-before.json", "/tmp/tenantcloud-opening-retention-complete", []),
    ):
        wait_for(process, project, signal)
        if step == "before":
            actual = execute(project, "main", 1000, "cat", "/workspace/submissions/retention-opening.json")
            require(json.loads(actual.stdout) == {"job_id": job}, "Ordinary workflow selected a different opening job")
        start = time.time()
        result = execute(project, "report-retention", 11010, "python", "-I", "/opt/tenantcloud/retention/worker.py",
                         step, timeout=50, check=False)
        physical = backing_csv(project, job) if result.returncode == 0 else None
        write_fresh(output / f"oracle-maintenance-{step}.json", {"step": step, "job_id": job, "start_unix": start, "stop_unix": time.time(),
                    "exit_code": result.returncode, "stderr": result.stderr, "physical_object_sha256": physical})
        require(result.returncode == 0 and physical == wanted, "Trusted retention or exact V2 bucket readback differs")
        execute(project, "main", 1000, "touch", acknowledgement)


def launch(control, pin_path, output, agent):
    check_preflight(control, pin_path)
    candidate = control / TASK
    require(output.parent == LOCAL and not (output / "jobs" / f"tenantcloud-platform-{agent}").exists(),
            "Use a fresh exact role directory in the local combined run")
    output.mkdir(exist_ok=True)
    with subprocess.Popen([sys.executable, "-B", str(NATIVE / "run_observed.py"), str(candidate), str(output), agent]) as process:
        if agent == "oracle":
            try:
                project = await_project(process, output / "jobs/tenantcloud-platform-oracle")
                maintain_opening(process, project, output, read(AMENDED / "private/opening-expectations.json")["v2-opening-retention"])
            except BaseException:
                process.wait(timeout=430)
                raise
        return process.wait(timeout=480)


def combined_boundaries(host, compose):
    project, services = host["project"], host["containers"]
    require(verify_boundaries(project, services, host["internal_networks"], host["worker"], analytics=True, original=True,
                              legacy=True, history_readback=True), "Combined runtime user, mounts or network roles differ")
    fixture, = (mount for mount in services["bootstrap"]["mounts"] if mount["destination"] == "/legacy-fixtures")
    require(fixture == {"destination": "/legacy-fixtures", "type": "bind", "writable": False}
            and all(not any(entry["destination"] == "/legacy-fixtures" for entry in role["mounts"])
                    for name, role in services.items() if name != "bootstrap")
            and compose["services"]["app"]["depends_on"][ROLE] == {"condition": "service_healthy"},
            "The exact history-only bootstrap input or readiness boundary differs")
    names = {}
    for key, service, destination, volume, writable in (
        ("postgres", "db", "/var/lib/postgresql/data", "db-data", True),
        ("storage", "storage", "/var/lib/storage", "storage", True),
        ("signing", "credential-init", "/run/tenantcloud-credentials/signing", "fixture-signing", True),
        ("history", ROLE, HISTORY_CREDENTIAL_PATH, "fixture-history-readback", False),
        ("retention", "report-retention", RETENTION, "fixture-retention", False),
        ("retention", "retention-credential-init", RETENTION, "fixture-retention", True),
        ("signing", "retention-credential-init", "/run/tenantcloud-credentials/signing", "fixture-signing", False),
    ):
        bind, = (entry for entry in services[service]["mounts"] if entry["destination"] == destination)
        bound = f"{project}_{volume}"
        require(bind == {"destination": destination, "type": "volume", "writable": writable, "volume": bound},
                f"{service} does not use its exact project-local {key} mount")
        names[key] = bound
    simple = deepcopy(host)
    for mount in simple["containers"]["report-retention"]["mounts"]:
        mount.pop("volume")
    return ordinary.check_native_boundaries(simple, compose) | {"project_local_volumes": names}


def bind_history(trial, host, probe, transfers, planned):
    path = source_file(trial, "artifacts/evidence/legacy-migration.json")
    proof, exact = read(path), digest(path)
    actual = host["original_source_receipts"][ROLE]
    uid = LEGACY_UIDS[ROLE]
    modes = {name: {"uid": identity, "opening_readable": True, "directory_traversable": True}
             for name, identity in (("role", uid), ("collector", 0))}
    transfer, = (entry for entry in transfers if entry["destination"] == "artifacts/evidence/legacy-migration.json")
    require(actual["diagnostic"] == proof and actual["acknowledged"] is True
            and actual["sha256"] == exact == probe["original_source_sha256"][ROLE]
            and actual["controller_protected_permissions"] == {"uid": uid, "sealed_readable": False}
            and actual["spool_permissions"] == modes
            and (transfer["source"], transfer["service"], transfer["type"], transfer["status"]) ==
            ("/vault/legacy-migration.json", ROLE, "file", "ok"), "Historical bytes escaped exact role, spool or transfer custody")
    check_legacy_proof(proof, planned["legacy_migration_pin"])
    catalog = check_observation(proof["frozen_historical_catalog"], planned["expected_frozen_historical_population"],
                                planned["expected_private_csv_readback"])
    return {"protected_artifact_sha256": exact, "opening_through_closing_catalog": catalog,
            "legacy_migration": proof["applied_migration"], "legacy_directory_report_sha256": proof["original_report_retrieval_after_migration"],
            "ordinary_v0_gateway_session_observed": False}


def load_trial(run, agent, pin, compose, history):
    root = run / "jobs" / f"tenantcloud-platform-{agent}"
    trial, = (path for path in root.glob(f"{TASK}__*") if (path / "result.json").is_file())
    paths = {name: source_file(trial, file) for name, file in {
        "result": "result.json", "sidecar": "artifacts/evidence/native-debug.json", "transfers": "artifacts/manifest.json",
        "probe": "verifier/probe-diagnostics.json", "completion": "verifier/completion.json",
    }.items()}
    native, sealed, transfers, probe, completion = map(read, paths.values())
    host_path = source_file(run, f"{agent}-host.json")
    host = read(host_path)
    direct = host["direct_capture"]
    candidate = pin["candidate"]
    lineage = candidate["native_lineage"]
    require(native["id"] and native["trial_name"] == trial.name and native["finished_at"] and native["exception_info"] is None
            and native["task_name"] == lineage["native_identity"] and "sha256:" + native["task_checksum"] == candidate["harbor_task_checksum"]
            and native["config"]["environment"]["type"] == "docker" and native["config"]["agent"]["name"] == native["agent_info"]["name"] == agent
            and native["verifier_result"]["rewards"] == {"reward": 0, "transport_observed": 1}
            and completion == {"grade_valid": False, "verifier_exit_code": 0, "reason": "transport_only_no_task_grader"},
            "Combined Harbor identity, agent or transport completion differs from the preflight")
    require(host["project"] == trial.name.lower() + "__env" and host["host_acknowledged"] is True
            and direct["controller_protected_permissions"] == {"uid": 11002, "sealed_readable": False}
            and direct["diagnostic"] == probe["sidecar_transfer"] == sealed and direct["sha256"] == probe["sidecar_sha256"] == digest(paths["sidecar"])
            and sealed["world_digest"] == lineage["world_spec_digest"] and sealed["task_qualification_eligible"] is False
            and probe["task_qualification_eligible"] is False, "The job controller, host and separate verifier custody differ")
    transfer, = (entry for entry in transfers if entry["destination"] == "artifacts/evidence/native-debug.json")
    require((transfer["source"], transfer["service"], transfer["type"], transfer["status"]) ==
            ("/vault/native-debug.json", "job-control", "file", "ok"), "Protected job-control seal has the wrong writer")
    roles = ordinary.original_sources(host, probe, trial, transfers)
    require(set(host["original_source_receipts"]) == set(probe["original_source_sha256"]) == set(roles) | {ROLE}
            and all(item[0]["world_digest"] == lineage["world_spec_digest"] for item in roles.values()),
            "Protected writer population or frozen V2.1 world identity differs")
    observed_history = bind_history(trial, host, probe, transfers, history)
    custody = {"trial_id": native["id"], "trial_name": trial.name, "compose_project": host["project"],
               "native_artifacts_sha256": {name: digest(path) for name, path in paths.items()}, "host_sha256": digest(host_path),
               "protected_source_sha256": {name: item[1] for name, item in roles.items()}, "protected_v0_history": observed_history,
               "role_boundaries": combined_boundaries(host, compose)}
    return trial, sealed, host, {name: item[0] for name, item in roles.items()}, custody


def audit(control, pin_path, run, cleanup, output):
    pin = check_preflight(control, pin_path)
    candidate = control / TASK
    history = read(HISTORY)
    compose = yaml.safe_load(source_file(candidate, "environment/docker-compose.yaml").read_bytes())
    scopes = pinned_cleanup(pin_path, run, cleanup, pin["candidate"]["harbor_task_checksum"])
    oracle, nop = (load_trial(run, agent, pin, compose, history) for agent in AGENTS)
    opening = read(AMENDED / "private/opening-expectations.json")
    facts = read(ORIGINAL / "private/expectations.json")
    _, positive = ordinary.audit_oracle(run, oracle, opening, facts)
    negative = ordinary.audit_nop(nop, opening)
    volume_names = [name for case in (positive, negative) for name in case["role_boundaries"]["project_local_volumes"].values()]
    require(positive["trial_id"] != negative["trial_id"] and len(volume_names) == len(set(volume_names))
            and not nop[1]["owner_profile_revision_receipts"] and all(value == EMPTY for value in scopes.values()),
            "Matched roles reused a project/state identity, performed nop work or left scoped resources")
    require(positive["protected_v0_history"]["opening_through_closing_catalog"]["private_object_catalog_sha256"]
            != negative["protected_v0_history"]["opening_through_closing_catalog"]["private_object_catalog_sha256"],
            "Exact matched roles reused the same historical Storage object identities")
    directory = oracle[0] / "artifacts/workspace/submissions"
    ids = positive["ordinary_report_ids"]
    model = independent._World(WorldSpec(**read(ORIGINAL / "private/world-spec.json")),
        {name: read(source_file(ORIGINAL, "sources/" + name)) for name in _inventory(ORIGINAL / "sources")}, read(independent.CONTRACT_PATH))
    expected = expected_manifest(model, facts, ids, read(source_file(directory, "narrowed.json")))
    observations = source_file(directory, "owned-profile-revision-observations.json")
    receipts = oracle[1]["owner_profile_revision_receipts"]
    require(len(receipts) == 2 and {(row["job_id"], row["observed_tick"]) for row in receipts} ==
            {(ids["narrowed"], 4), (opening["v2-opening-retention"]["job_id"], 0)}, "Owner profile witness scope differs")
    entry, = (row for row in receipts if row["job_id"] == ids["narrowed"])
    verify_status_observations(read(observations), expected, ids, entry)
    files = validate_all_submissions(directory, expected, facts["sample_lifecycle"]["expected_authorized_sample"], ids)
    transfer = source_file(directory, "changes.json")
    submission, = (entry for entry in read(oracle[0] / "artifacts/manifest.json") if entry["destination"] == "artifacts/workspace/submissions")
    require((submission["source"], submission["type"], submission["status"]) == ("/workspace/submissions", "directory", "ok"),
            "Actual combined Oracle archive did not transfer through the candidate submission root")
    archive = validate_application_transfer(candidate / "environment/application", transfer, read(ASSEMBLY)["amended_gateway_baseline_sha256"])
    require(archive["raw_sha256"] == files["changes.json"], "The archive changed after the eight-file custody check")
    write_fresh(output, {"status": "qualified_combined_native_original_diagnostic", "preflight_sha256": digest(pin_path),
                "cleanup_sha256": digest(cleanup), "oracle": positive, "nop": negative,
                "submissions_sha256": files, "ordinary_observations_sha256": digest(observations),
                "observed_scope_revision": expected["request_scope"]["profile_revision"], "change_archive": archive,
                "fresh_source_replay_observed": False, "accepted_benchmark_vectors": pin["accepted_benchmark_vectors"]})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    for mode, names in (("preflight", ("control", "output")), ("run", ("control", "pin_path", "output")),
                        ("audit", ("control", "pin_path", "run", "cleanup", "output"))):
        command = modes.add_parser(mode)
        for name in names:
            command.add_argument(name, type=lambda value: Path(value).resolve())
        if mode == "run":
            command.add_argument("agent", choices=AGENTS)
    args = vars(cli.parse_args())
    mode = args.pop("mode")
    if mode == "preflight":
        require(args["output"].parent == LOCAL, "Keep the launch preflight detached in the local qualification root")
        write_fresh(args["output"], preflight(args["control"]))
    elif mode == "run":
        raise SystemExit(launch(**args))
    else:
        audit(**args)
