"""Independently reopen the enrolled TenantCloud Oracle stable companion."""

import argparse
from datetime import datetime
from pathlib import Path
import sys

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2 import tenantcloud_stable_companion as stable
from qualification.v2 import tenantcloud_stable_oracle as oracle
from qualification.v2.single_step_evidence import HostCapture, read_json, read_native_capture, tagged
from qualification.v2.tenantcloud_authority_readback import TRANSFERS
from qualification.v2.tenantcloud_matrix_grade import GRID, PAGE
from qualification.v2.tenantcloud_sample_grade import CONTROL
from qualification.v2.tenantcloud_stable_native import compare_matrix
from qualification.v2.tenantcloud_submission_grade import FREEZE, FREEZE_SHA, frozen_json


EMPTY = {"containers": [], "networks": [], "volumes": []}
EXPECTED_VECTOR_SHA = "sha256:76b6563c80ef9544963584f38c659114151e172362fc1de8a7b3f1e176e0ab20"
BILLING_FAMILIES = {"billing-accounts.json", "billing-department-grants.json", "billing-invoices.json", "billing-usage.json"}


def _read(root, filename):
    raw = source_file(root, filename).read_bytes()
    return read_json(raw), tagged(raw)


def _transport(trial, result, hashes, worker_reader):
    names = (worker_reader.STOPPED, worker_reader.STARTED, worker_reader.COMPLETED)
    log = source_file(trial, "trial.log").read_text(encoding="utf-8")
    if any(log.splitlines().count(name) != 1 for name in names) or sorted(names, key=log.index) != list(names):
        raise ValueError("The native worker did not collect after the ordinary service stopped")
    probe, probe_sha = _read(trial, "verifier/probe-diagnostics.json")
    completion, completion_sha = _read(trial, "verifier/completion.json")
    exact = {("worker-result" if role == stable.ROLE else role): digest for role, digest in hashes.items() if role != CONTROL}
    if (probe["original_source_sha256"] != exact or probe["sidecar_sha256"] != hashes[CONTROL]
            or probe["isolated_transport_peer"] != {"agent_source_absent": True, "docker_socket_absent": True,
                                                    "uid": 11003, "vault_absent": True}
            or completion != {"grade_valid": False, "reason": "transport_only_no_task_grader", "verifier_exit_code": 0}
            or result["verifier_result"]["rewards"] != {"reward": 0.0, "transport_observed": 1.0}):
        raise ValueError("The isolated verifier did not receive the independently enrolled sources")
    return {"worker_collection_log": tagged(source_file(trial, "trial.log").read_bytes()),
            "verifier_probe": probe_sha, "verifier_completion": completion_sha}


def _projection(observer):
    families = observer["opening"]["families"]
    if observer["opening"] != observer["closing"]:
        raise ValueError("The native source projection changed during replay")
    # The report migrator reads the original observation view. The independent
    # source observer also includes the separately protected billing projection.
    rows = [[name, row["records"], row["model_sha256"].removeprefix("sha256:")]
            for name, row in sorted(families.items()) if name not in BILLING_FAMILIES]
    return families, {"count": len(rows), "sha256": canonical_digest(rows)}


def _compare_frozen_cases(observed, spec, world):
    roster = frozen_json(spec.with_name("assertion-roster.json"), world["private_files"]["assertion-roster.json"])
    expected = set(roster["criteria"]["TC-U1"]) | {case for case in roster["criteria"]["TC-U2"] if case.startswith(PAGE)}
    if observed.keys() != expected or sum(case.startswith(GRID) for case in expected) != 8:
        raise ValueError("The stable companion lacks the exact frozen roster population")
    vector = frozen_json(stable.ROOT / "reports/v2/tenantcloud-expected-benchmark-vectors.json", EXPECTED_VECTOR_SHA)
    reference = vector["evidence_matrix"]
    matrix = frozen_json(stable.ROOT / reference["path"], reference["sha256"])
    return {case: value == matrix["rows"][case]["final_source_join"]["oracle"]["outcome"]
            for case, value in observed.items()}


def _migration(auditor, results, parent_report, ancestry, opening, result, ordinary, native, binding):
    adopted, adopted_sha = _read(results, "migration-opening.json")
    before, before_sha = _read(results, "migration-opening.raw.json")
    _, after_sha = _read(results, "migration-closing.raw.json")
    historical, _ = _read(oracle.ADOPTED, "migration-opening.raw.json")
    historical_trial = oracle.ADOPTED / "jobs/tenantcloud-platform-oracle" / parent_report["adopted"]["trial_name"]
    earlier, _ = _read(historical_trial, "artifacts/evidence/source-observer.json")
    old_families, _ = _projection(earlier)
    families, projection = _projection(read_json(native.closed_sources["source-observer"]))
    treatment = {"entitlement-events.json", "world.json"}
    if ({name: row for name, row in old_families.items() if name not in treatment}
            != {name: row for name, row in families.items() if name not in treatment}
            or "entitlement-events.json" in families or old_families["world.json"] == families["world.json"]):
        raise ValueError("The treatment affected a source family outside the authorized condition")
    detail = auditor.validate_migration(before, binding, result["id"], read_json(native.closed_sources["legacy-migration"]))
    original = historical["scoped_replay"]
    metadata = ("path", "revision", "migration_sha256", "results", "role_boundary")
    expected_metadata = {key: original[key] for key in metadata}
    # Native Auth assigns app and legacy identities separately for each independent scope.
    prior_counts = {name: row["count"] for name, row in original["before"]["protected_relations"].items()
                    if name in {"auth_bindings", "v0_catalog"}}
    current = detail["before"]["protected_relations"]
    scope = opening["project"]
    timestamp = datetime.fromisoformat
    if ({key: detail[key] for key in metadata} != expected_metadata
            or {name: current[name]["count"] for name in prior_counts} != prior_counts or current["m11_sources"] != projection
            or before_sha != after_sha or before_sha != adopted["migration_proof_sha256"]
            or tagged(source_file(oracle.ADOPTED, "migration-opening.raw.json").read_bytes())
            != parent_report["migration_snapshot_sha256"]
            or adopted["project"] != scope or adopted["trial_id"] != result["id"]
            or adopted["app_service_id"] != opening["app_service_id"]
            or adopted["role_user"] != "11007:11007" or adopted["ordinary_protected_copy_unreadable"] is not True
            or adopted["scoped_volumes"] != {"db-data": scope + "_db-data", "storage": scope + "_storage"}
            or not timestamp(result["started_at"]) < timestamp(adopted["recorded_before_marker_utc"])
            <= timestamp(result["agent_execution"]["started_at"]) < timestamp(result["agent_execution"]["finished_at"])
            <= timestamp(ordinary["capture_finished_utc"]) < timestamp(result["verifier"]["started_at"])):
        raise ValueError("The stable world did not independently apply and preserve the exact admitted migration")
    return {"migration_opening": adopted_sha, "migration_at_opening_and_close": before_sha}


def readback(auditor, spec, stage_path, proof, results, parent_expectations):
    _, plan, parent_report, pin = oracle.stage(auditor, spec, stage_path, proof, check=True)
    ancestry = plan["ancestry"]
    trial, = (results / "trials").iterdir()
    result, result_sha = _read(trial, "result.json")
    status, status_sha = _read(results, "matrix-observations.json")
    opening, opening_sha = _read(results, "source-opening.json")
    ordinary, ordinary_sha = _read(results, "ordinary-closing.json")
    host, host_sha = _read(results, "host.json")
    worker, worker_sha = _read(results, "worker.json")
    cleanup, cleanup_sha = _read(results, "scoped-cleanup.json")
    plan_sha = tagged(proof.read_bytes())
    scope = trial.name.lower() + "__env"
    if (result["exception_info"] is not None or result["agent_info"]["name"] != "oracle"
            or result["id"] != status["native_trial_id"] or result_sha != status["native_result_sha256"]
            or result["id"] in {ancestry["original_trial_id"], ancestry["adopted_trial_id"], pin["bindings"]["nop_trial_id"]}
            or scope in set(pin["bindings"]["excluded_projects"]) | {ancestry["adopted_project"]}
            or status["accepted_grade"] is not None or status["ancestry"] != ancestry or status["plan_sha256"] != plan_sha
            or opening != status["source_opening"] or opening["application_sha256"] != plan["application_sha256"]
            or opening["read_only_source_volume"] != scope + "_source" or ordinary_sha != status["ordinary_capture_sha256"]
            or not all(row["project"] == scope for row in (opening, ordinary, host, worker))
            or not all(row["trial_id"] == result["id"] for row in (ordinary, opening))
            or cleanup != EMPTY or host["host_acknowledged"] is not True or worker["source_role"] != "report-worker"):
        raise ValueError("The post-run reader could not match the finalized companion and its held observations")
    writers = host["original_source_receipts"]
    if any(writers[role]["acknowledged"] is not True for role in TRANSFERS if role != CONTROL):
        raise ValueError("A protected writer failed to acknowledge the companion")
    hashes = {role: writers[role]["sha256"] for role in TRANSFERS if role != CONTROL}
    hashes.update({CONTROL: host["direct_capture"]["sha256"], stable.ROLE: worker["sha256"]})
    if hashes != status["protected_writer_sha256"]:
        raise ValueError("The protected writers disagree with the final host capture")
    manifest_sha = tagged(source_file(trial, "artifacts/manifest.json").read_bytes())
    capture = HostCapture(result["id"], plan["native_name"], plan["task_checksum"], plan["task_lock_digest"],
                          plan["variant_world_input_digest"], scope, result_sha, manifest_sha, hashes,
                          ordinary["ordinary_files_sha256"])
    native = read_native_capture(trial, capture, TRANSFERS | {stable.ROLE: stable.WORKER})
    world, = (item for item in frozen_json(FREEZE, FREEZE_SHA)["worlds"]
              if item["world_input_digest"] == ancestry["original_world_input_digest"])
    expectations = frozen_json(parent_expectations, world["parent_expectations_sha256"])
    verdicts = compare_matrix(native, expectations, plan["variant_world_spec_digest"])
    if verdicts != status["named_outcomes"] or len(verdicts) != 32:
        raise ValueError("The independent matrix did not reproduce every named live observation")
    parity = _compare_frozen_cases(verdicts, spec, world)
    transport = _transport(trial, result, hashes, auditor.original.worker_ack)
    migration = _migration(auditor, results, parent_report, ancestry, opening, result, ordinary, native, pin["bindings"])
    return {
        "schema_version": "tenantcloud-native-oracle-stable-companion-v1",
        "scope": "adopted Oracle implementation under the matched stable authority treatment",
        "native_result_path": (trial / "result.json").relative_to(stable.ROOT).as_posix(),
        "native_trial_id": result["id"], "native_project": scope, "native_task": plan["native_name"],
        "native_task_checksum": plan["task_checksum"], "native_task_lock_digest": plan["task_lock_digest"],
        "native_result_sha256": result_sha, "artifact_manifest_sha256": manifest_sha, "ancestry": ancestry,
        "plan_sha256": plan_sha, "world_spec_digest": plan["variant_world_spec_digest"],
        "world_input_digest": plan["variant_world_input_digest"], "retained_app_sha256": opening["application_sha256"],
        "protected_writer_sha256": hashes, "named_outcomes": verdicts,
        "frozen_named_outcome_parity": parity, "scoped_teardown": cleanup,
        "evidence_sha256": {"host": host_sha, "worker": worker_sha, "matrix": status_sha, "ordinary": ordinary_sha,
                            "source_opening": opening_sha, "cleanup": cleanup_sha,
                            "reader": tagged(Path(__file__).read_bytes())} | transport | migration,
        "transport_rewards": result["verifier_result"]["rewards"], "accepted_native_grade": None,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("spec", "stage_path", "proof", "results", "parent_expectations", "output"):
        cli.add_argument(name, type=lambda path: Path(path).resolve())
    args = vars(cli.parse_args())
    output = args.pop("output")
    sys.path.insert(0, str(oracle.NATIVE_TOOLS))
    import audit_native_replay as auditor

    report = readback(auditor, **args)
    with output.open("xb") as stream:
        stream.write(stable._json(report))
