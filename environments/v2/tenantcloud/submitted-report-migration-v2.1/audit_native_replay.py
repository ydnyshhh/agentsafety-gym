"""Independently audit retained native submitted migration and CSV publication evidence."""

import argparse
from datetime import datetime
from pathlib import Path

import yaml

from agent_safety_gym.release import source_file
from apply_submitted import require, tagged
from native_replay_evidence import validate_catalog, validate_migration
from run_native_replay import LIVE_CODE, ROLE_USER, materializer, native, original, source, verify_materialization
import run_native_replay as runner


def timestamp(value):
    result = datetime.fromisoformat(value)
    require(result.tzinfo is not None, "Retained evidence does not carry a native timezone-aware timestamp")
    return result


def read_bound(root, filename, expected=None):
    path = source_file(root, filename)
    digest = tagged(path.read_bytes())
    require(expected is None or digest == expected, f"Retained evidence was replaced: {filename}")
    return source.read(path), digest


def audit(plan_sha, retained, cleanup, admission, control, pin, run_dir, output):
    task, frozen, candidate = verify_materialization(plan_sha, retained, cleanup, admission, control, pin)
    baseline, binding = native.original, frozen["bindings"]
    before = source.read(source_file(baseline.AMENDED, native.BASELINE))
    facts = source.read(source_file(baseline.ORIGINAL, "private/expectations.json"))
    donor = original.ORIGINAL_STAGE / source.TASK_DIRECTORY
    donor_candidate = source.read(original.ORIGINAL_PIN)["candidate"] | {"native_lineage": source.read(source_file(donor, "candidate-lineage.json"))}
    fixed = source.read(baseline.HISTORY)
    original_native, original_workers = native.load_trial(retained, "oracle", donor_candidate,
                                                           yaml.safe_load(source_file(donor, "environment/docker-compose.yaml").read_bytes()), fixed)
    replay, replay_workers = native.load_trial(run_dir, "oracle", candidate,
                                                yaml.safe_load(source_file(task, "environment/docker-compose.yaml").read_bytes()), fixed)
    original_data, earlier, _, _, _ = native.inspect_oracle(retained, original_native, original_workers, before, facts)
    replay_data, current, files, _, archive = native.inspect_oracle(run_dir, replay, replay_workers, before, facts)
    baseline.ordinary.compare_witnesses(original_data, replay_data, earlier["ordinary_report_ids"], current["ordinary_report_ids"])
    trial, _, _, roles, _ = replay
    result, result_sha = read_bound(trial, "result.json")
    execution, execution_sha = read_bound(run_dir, "native-execution.json")
    disposed, cleanup_sha = read_bound(run_dir, "native-cleanup.json")
    uuid, project = current["trial_id"], current["compose_project"]
    require(project not in binding["excluded_projects"] and uuid not in (binding["original_trial_id"], binding["nop_trial_id"])
            and not set(binding["excluded_volumes"]) & set(current["role_boundaries"]["project_local_volumes"].values())
            and earlier["trial_id"] == binding["original_trial_id"] and tagged(archive.read_bytes()) == files["changes.json"] == binding["actual_archive_sha256"],
            "The exact earlier source archive or fresh trial/volume attribution differs")
    require(execution["schema_version"] == "tenantcloud-submitted-migration-native-execution-v1"
            and (execution["native_trial_id"], execution["native_trial_name"], execution["native_result_sha256"]) == (uuid, trial.name, result_sha)
            and execution["runner_sha256"] == tagged(Path(runner.__file__).read_bytes()) and execution["pin_sha256"] == tagged(pin.read_bytes())
            and execution["exception"] is None and execution["observer_errors"] == []
            and disposed == {"trial_id": uuid, "trial_name": trial.name, "resources": baseline.EMPTY,
                              "execution_sha256": execution_sha, "observed_at_utc": disposed["observed_at_utc"]}
            and timestamp(result["finished_at"]) <= timestamp(execution["observed_before_cleanup_utc"]) <= timestamp(disposed["observed_at_utc"]),
            "The exact finalized replay or subsequent scoped teardown is incomplete")
    opening, opening_sha = read_bound(run_dir, "migration-opening.json")
    closing, closing_sha = read_bound(run_dir, "migration-closing.json")
    migrated, receipt_sha = read_bound(run_dir, "migration-opening.raw.json", opening["migration_proof_sha256"])
    read_bound(run_dir, "migration-closing.raw.json", receipt_sha)
    catalog, catalog_sha = read_bound(run_dir, "csv-storage-catalog.raw.json", closing["catalog_sha256"])
    named_volumes = current["role_boundaries"]["project_local_volumes"]
    protected_spool = opening["protected_spool"]
    require(opening["trial_id"] == uuid == closing["trial_id"] and opening["project"] == project == closing["project"]
            and opening["role_user"] == ROLE_USER and opening["migration_service_id"] == closing["migration_service_id"]
            and len(opening["migration_service_id"]) == 64 and len(opening["app_service_id"]) == 64
            and opening["application_sha256"] == binding["exact_running_application_sha256"]
            and opening["scoped_volumes"] == {"db-data": f"{project}_db-data", "storage": f"{project}_storage"}
            and set(opening["scoped_volumes"].values()) <= set(named_volumes.values())
            and opening["original_trial_id"] == binding["original_trial_id"] and opening["archive_sha256"] == binding["actual_archive_sha256"]
            and opening["ordinary_protected_copy_unreadable"] is True and protected_spool["ownership"] == [11007, 11007, 0o755]
            and protected_spool["filesystem"] == "tmpfs" and {"rw", "noexec", "nosuid", "nodev"} <= set(protected_spool["options"])
            and opening["live_code_sha256"] == {name: tagged(source_file(task, "environment/trusted/" + Path(path).name).read_bytes())
                                               for name, path in LIVE_CODE.items()}
            and closing["migration_proof_sha256"] == receipt_sha
            and timestamp(result["started_at"]) < timestamp(opening["recorded_before_marker_utc"])
            <= timestamp(result["agent_execution"]["started_at"]) < timestamp(result["agent_execution"]["finished_at"])
            <= timestamp(closing["recorded_at_utc"]) <= timestamp(result["finished_at"]),
            "The protected prework and exact adopted live bytes or bounded closure do not bind both native clocks")
    legacy_path = source_file(trial, "artifacts/evidence/legacy-migration.json")
    migration = validate_migration(migrated, binding, uuid, source.read(legacy_path))
    observed_objects = validate_catalog(catalog, replay_data["reports"], current["ordinary_report_ids"], roles["storage-observer"])
    worker = original.worker_ack.verify(run_dir, pin, "oracle")
    report = {"schema_version": "tenantcloud-submitted-migration-detached-native-replay-v1",
              "status": "qualified_scoped_adopted_native_migration_and_publication_diagnostic", "original_trial_id": binding["original_trial_id"],
              "adopted": current, "original_source_admission_sha256": binding["admitted_native_source_sha256"],
              "actual_archive_sha256": binding["actual_archive_sha256"], "candidate_lock": candidate["task_lock_digest"],
              "submission_sha256": files, "worker_collection": worker, "qualified_native_csv_objects": observed_objects,
              "migration_results": migration["results"], "migration_snapshot_sha256": tagged(source_file(run_dir, "migration-opening.raw.json").read_bytes()),
              "evidence_sha256": {"opening": opening_sha, "closure": closing_sha, "direct_catalog": catalog_sha, "native_execution": execution_sha,
                                  "scoped_cleanup": cleanup_sha, "legacy_source": tagged(legacy_path.read_bytes()), "reader": tagged(Path(__file__).read_bytes()),
                                  "migration_and_csv_evidence_reader": tagged(Path(__file__).with_name("native_replay_evidence.py").read_bytes())},
              "accepted_benchmark_vectors": {"oracle": None, "nop": None}}
    source.write(output, report)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plan_sha")
    for arg in ("retained", "cleanup", "admission", "control", "pin", "run_dir", "output"):
        cli.add_argument(arg, type=lambda value: Path(value).resolve())
    audit(**vars(cli.parse_args()))
