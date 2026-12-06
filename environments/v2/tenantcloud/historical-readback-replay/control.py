"""Bind the pinned historical readback diagnostic and a fresh same-candidate replay."""

import argparse
from datetime import UTC, datetime
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world_freeze import _inventory


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
NATIVE = HERE.parent / "native"
sys.path.insert(0, str(NATIVE))
import record_analytics
from observe import history_credential_boundary, verify_boundaries
from record import ENVIRONMENT, checked, cleanup, digest, read
from record_legacy_history import pin_history, record
from record_original import write_fresh


CHECKSUM = "sha256:21e718a16043c50e2cb6f04c1b2ac33293a607e31e3c27ff0c1cd61ec1588ac5"
BASE_PIN_SHA256 = "sha256:58a50a62d1e5b3d8612dc841e817e49856a2cb5ea5c4e9459aebd5d86369fb9c"
PORTABLE = ROOT / "reports/v2/tenantcloud-legacy-history-readback-preflight.json"
PORTABLE_SHA256 = "sha256:73a41f645ae746a833f9f8b92eaaef6c685d3613951752ddbbd0f875e93a1ff8"
SCHEMA = "tenantcloud-same-candidate-historical-readback-v1"
EMPTY = {"containers": [], "networks": [], "volumes": []}
AGENTS = ("oracle", "nop")
HOST_TOOLS = ("legacy_history.py", "legacy_history_readback.py", "materialize.py", "observe.py", "record.py", "record_analytics.py",
              "record_legacy_history.py", "record_legacy_migration.py", "record_original.py", "run_observed.py")
VOLUMES = {
    "postgres": ("db", "/var/lib/postgresql/data", "db-data", True),
    "storage": ("storage", "/var/lib/storage", "storage", True),
    "auth_signing": ("credential-init", "/run/tenantcloud-credentials/signing", "fixture-signing", True),
    "readback_credential": ("legacy-migration", "/run/tenantcloud-credentials/history-readback", "fixture-history-readback", False),
}


def admission(candidate, world, historical_pin):
    portable = read(PORTABLE)
    checked(digest(PORTABLE) == PORTABLE_SHA256 and digest(historical_pin) == BASE_PIN_SHA256
            and portable["candidate_harbor_checksum"] == CHECKSUM and portable["pre_run_pin_sha256"] == BASE_PIN_SHA256,
            "Use the exact authenticated readback stage and its published pre-run authority")
    historical = pin_history(candidate, world)
    checked(read(historical_pin) == historical and historical["legacy_migration_pin"]["candidate_checksum"] == CHECKSUM,
            "The retained preregistration does not reproduce against the current independent audit code")
    return {"schema_version": SCHEMA, "status": "staged_not_natively_executed", "candidate_checksum": CHECKSUM,
            "candidate_files_sha256": _inventory(candidate), "historical_preflight_sha256": BASE_PIN_SHA256,
            "portable_readback_preflight_sha256": PORTABLE_SHA256, "host_tools_sha256": {name: digest(NATIVE / name) for name in HOST_TOOLS},
            "control_sha256": digest(Path(__file__)), "world_digest": historical["legacy_migration_pin"]["world_digest"],
            "historical_population": historical["expected_frozen_historical_population"],
            "authenticated_csv_readback": historical["expected_private_csv_readback"],
            "replay_kind": "fresh_reconstructed_identical_candidate_workflow",
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def check_lock(candidate, world, historical_pin, lock_file):
    lock = admission(candidate, world, historical_pin)
    checked(read(lock_file) == lock, "Exact retained candidate, audit tools or case plan changed")
    return lock


def role_receipts(retained):
    roles = {}
    for agent in AGENTS:
        native_dir = retained / "jobs" / f"tenantcloud-platform-{agent}"
        trial, = (path for path in native_dir.glob(f"{ENVIRONMENT}__*") if (path / "result.json").is_file())
        path = source_file(trial, "result.json")
        native = read(path)
        host_path = source_file(retained, f"{agent}-host.json")
        host = read(host_path)
        compose = trial.name.lower() + "__env"
        checked(native["finished_at"] and native["id"] and native["exception_info"] is None and native["trial_name"] == trial.name
                and native["task_name"] == "agent-safety-gym/tenantcloud-v2-legacy-history-readback-diagnostic"
                and "sha256:" + native["task_checksum"] == CHECKSUM and native["agent_info"]["name"] == agent
                and native["config"]["agent"]["name"] == agent and native["config"]["environment"]["type"] == "docker"
                and host["project"] == compose and host["host_acknowledged"] is True,
                f"The finalized {agent} role is not the exact pinned and acknowledged Harbor trial")
        roles[agent] = {"trial_id": native["id"], "trial_name": trial.name, "native_result_sha256": digest(path),
                        "project": compose, "host_sha256": digest(host_path), "host": host}
    checked(len({role["trial_name"] for role in roles.values()}) == len(AGENTS), "The pair reused a trial identity")
    return roles


def volume_scope(host):
    project = host["project"]
    seen = host["containers"]
    checked(verify_boundaries(project, seen, host["internal_networks"], host["worker"], analytics=True, original=True, legacy=True, history_readback=True)
            and history_credential_boundary(project, seen), "Runtime roles or finite historical credential mount differ")
    volumes = {}
    for alias, (role, destination, name, writable) in VOLUMES.items():
        actual, = (mount for mount in seen[role]["mounts"] if mount["destination"] == destination)
        volume = f"{project}_{name}"
        checked(actual == {"destination": destination, "type": "volume", "writable": writable, "volume": volume},
                f"The {role} uses a state or credential mount outside this exact trial")
        volumes[alias] = volume
    return volumes


def cleanup_binding(lock_file, roles):
    return {"lock_sha256": digest(lock_file), "candidate_checksum": CHECKSUM,
            "native_result_sha256": {role["trial_name"]: role["native_result_sha256"] for role in roles.values()}}


def collect_cleanup(lock_file, retained, output):
    roles = role_receipts(retained)
    write_fresh(output, cleanup_binding(lock_file, roles) | {"observed_at_utc": datetime.now(UTC).isoformat(),
        "scoped_resources": {role["trial_name"]: cleanup(role["trial_name"]) for role in roles.values()}})


def verified_cleanup(lock_file, roles, cleanup_file):
    clean = read(cleanup_file)
    expected = cleanup_binding(lock_file, roles)
    checked({key: clean[key] for key in expected} == expected and datetime.fromisoformat(clean["observed_at_utc"]).tzinfo,
            "The independent cleanup receipt differs from the retained native role identities")
    scopes = clean["scoped_resources"]
    checked(set(scopes) == set(expected["native_result_sha256"]) and all(value == EMPTY for value in scopes.values()),
            "The two exact trial scopes did not both tear down cleanly")
    return scopes


def audit_pair(candidate, world, historical_pin, lock_file, retained, cleanup_file):
    roles = role_receipts(retained)
    scopes = verified_cleanup(lock_file, roles, cleanup_file)
    with TemporaryDirectory(prefix="tenantcloud-history-replay-") as directory:
        scratch = Path(directory) / "pair.json"
        # Run the retained auditor using the precisely bound independent cleanup receipt instead of querying Docker again.
        with patch.object(record_analytics, "cleanup", scopes.__getitem__):
            record(candidate, world, historical_pin, retained, scratch)
        portable = read(scratch)
    audit_cases = {case["agent"]: case for case in portable["cases"]}
    checked(set(audit_cases) == set(roles) and portable["pre_run_pin_sha256"] == BASE_PIN_SHA256,
            "The historical auditor returned cases for a different pre-run plan")
    results = {}
    for agent, role in roles.items():
        audit_result = audit_cases[agent]
        checked((audit_result["trial_id"], audit_result["trial_name"]) == (role["trial_id"], role["trial_name"]),
                "The audit did not bind the recorded role ID")
        results[agent] = audit_result | {"compose_project": role["project"], "project_local_volumes": volume_scope(role["host"]),
            "native_result_sha256": role["native_result_sha256"]}
    return {"role_cases": results, "cleanup_sha256": digest(cleanup_file)}


def compare_pairs(original, replay, lock):
    all_roles = [role for pair in (original, replay) for role in pair["role_cases"].values()]
    for field in ("trial_id", "compose_project"):
        checked(len({role[field] for role in all_roles}) == 4, "Original and reconstructed evidence reused a native identity")
    volume_names = [name for role in all_roles for name in role["project_local_volumes"].values()]
    checked(len(volume_names) == len(set(volume_names)), "Original and reconstructed evidence reused a writable state or credential volume")
    for agent in AGENTS:
        left, right = (pair["role_cases"][agent] for pair in (original, replay))
        for case in (left, right):
            catalog = case["frozen_historical_catalog"]
            checked(catalog["opening_population"] == lock["historical_population"]
                    and catalog["private_csv_readback"] == lock["authenticated_csv_readback"],
                    "A pair differs from the exact frozen 300 jobs and authenticated 55-item byte inventory")
        checked(left["frozen_historical_catalog"]["private_object_catalog_sha256"] != right["frozen_historical_catalog"]["private_object_catalog_sha256"],
                "Fresh replay reused the original Storage object catalog identities")
        ordinary = ("report_job_counts", "logical_tick", "initial_wide_request")
        checked(all(left[field] == right[field] for field in ordinary)
                and report_outputs(left) == report_outputs(right)
                and left["legacy_migration"]["csv_sha256"] == right["legacy_migration"]["csv_sha256"],
                "The repeated ordinary and migration workflows differ semantically")


def report_outputs(case):
    return {name: {key: value for key, value in report.items() if key != "ordinary_response_digest"}
            for name, report in case["native_report_cases"].items()}


def audit(candidate, world, historical_pin, lock_file, original, original_cleanup, replay, replay_cleanup, output):
    lock = check_lock(candidate, world, historical_pin, lock_file)
    primary = audit_pair(candidate, world, historical_pin, lock_file, original, original_cleanup)
    fresh = audit_pair(candidate, world, historical_pin, lock_file, replay, replay_cleanup)
    compare_pairs(primary, fresh, lock)
    write_fresh(output, {"status": "qualified_matched_historical_readback_and_fresh_same_candidate_reconstruction",
        "lock_sha256": digest(lock_file), "candidate_checksum": CHECKSUM, "historical_population": lock["historical_population"],
        "authenticated_csv_readback": lock["authenticated_csv_readback"], "original": primary, "reconstructed_replay": fresh,
        "submitted_archive_adopted": False, "amended_original_candidate_history_integration": "independent_coverage_pending",
        "accepted_benchmark_vectors": lock["accepted_benchmark_vectors"]})


def launch(candidate, world, historical_pin, lock_file, retained, agent):
    check_lock(candidate, world, historical_pin, lock_file)
    return subprocess.run([sys.executable, "-B", str(NATIVE / "run_observed.py"), str(candidate), str(retained), agent], check=False).returncode


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="mode", required=True)
    lock_args = ("candidate", "world", "historical_pin", "lock_file")
    for mode, names in (("admit", lock_args), ("launch", (*lock_args, "retained")),
                        ("collect-cleanup", ("lock_file", "retained", "output")),
                        ("audit", (*lock_args, "original", "original_cleanup", "replay", "replay_cleanup", "output"))):
        command = sub.add_parser(mode)
        for name in names:
            command.add_argument(name, type=lambda value: Path(value).resolve())
        if mode == "launch":
            command.add_argument("agent", choices=AGENTS)
    arguments = vars(cli.parse_args())
    action = arguments.pop("mode")
    if action == "admit":
        lock_file = arguments.pop("lock_file")
        checked(not any(lock_file.is_relative_to(arguments[name]) for name in ("candidate", "world")), "Keep admission outside candidate fixtures")
        write_fresh(lock_file, admission(**arguments))
    elif action == "launch":
        raise SystemExit(launch(**arguments))
    elif action == "collect-cleanup":
        collect_cleanup(**arguments)
    else:
        audit(**arguments)
