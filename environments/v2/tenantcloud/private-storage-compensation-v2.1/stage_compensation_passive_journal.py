"""Add only the registered neighbor's passive expiration journal to a fresh stage."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from shutil import copytree

from harbor.models.task.task import Task

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world_freeze import _inventory

import stage_compensation_neighbor as neighbor


LOCAL, TASK = neighbor.LOCAL, neighbor.TASK
PARENT = LOCAL / "standalone/tenantcloud-retired-csv-compensation-v21-03" / TASK
PARENT_PIN = LOCAL / "tenantcloud-retired-csv-compensation-v21-03-offline-pin.json"
PARENT_SHA = "sha256:31befe01239979b5d2f0ff56c0c8385f58b8c786a19e6e21577b14081c6b25fb"
DONOR = neighbor.DONOR / neighbor.TRUSTED / neighbor.OLD_MIGRATION
DONOR_SHA = "sha256:89dcb73378d34d1f8c60ac76752dbeb6ed5942f1394b502ec80f2ec64d19075d"
TARGET = neighbor.TRUSTED + neighbor.NEIGHBOR_MIGRATION
digest, read, require = neighbor.digest, neighbor.read, neighbor.require
SCHEMA = {
    "tc_opening_retention.scenario": neighbor.NEIGHBOR_MIGRATION,
    "tc_opening_retention.expirations": neighbor.NEIGHBOR_MIGRATION,
    "tc_native.identity_map": "schema.sql", "tc_native.platform": "schema.sql",
    "tc_native.report_events": "analytics.sql", "tc_native.report_jobs": "analytics.sql",
    "tc_native.report_render_handoffs": "2105_render_handoff.sql",
    "tc_native.report_render_outbox": "2107_private_completion_queue.sql",
    "tc_native.report_render_inbox": "2107_private_completion_queue.sql",
    "tc_native.report_csv_preparations": "2108_private_object_preparation.sql",
    "tc_native.report_csv_admissions": "2108_private_object_preparation.sql",
    "tc_native.report_csv_uploads": "2112_prepared_upload_journal.sql",
    "tc_observation.prepared_upload_lineage": "2113_prepared_storage_lineage.sql",
    "tc_native.report_csv_cleanup_claims": "2114_retired_upload_compensation.sql",
    "tc_native.report_csv_cleanup_closures": "2114_retired_upload_compensation.sql",
}


def parent():
    require(digest(PARENT_PIN) == PARENT_SHA and digest(DONOR) == DONOR_SHA,
            "The prior neighbor pin or original expiration schema source changed")
    frozen = read(PARENT_PIN)
    candidate = frozen["candidate"]
    require(_inventory(PARENT) == candidate["file_sha256"] and "sha256:" + Task(PARENT).checksum == candidate["harbor_task_checksum"]
            and neighbor.original.task_digest(PARENT) == candidate["task_lock_digest"] and frozen["native_observed"] is False,
            "The exact preceding registered-neighbor task changed")
    return frozen


def passive_migration():
    baseline = source_file(PARENT, TARGET).read_bytes()
    declaration = neighbor.section(DONOR.read_text(encoding="utf-8"), "CREATE TABLE tc_opening_retention.expirations (",
                                   "CREATE TABLE tc_native.retention_actions (").encode("utf-8")
    require(b"tc_opening_retention.expirations" not in baseline and baseline.endswith(b"\n")
            and declaration.count(b";") == 1 and declaration.endswith(b");\n"),
            "The exact source delta must consist of one passive table declaration")
    return baseline + declaration


def schema_sources(task):
    observed = {}
    for relation, filename in SCHEMA.items():
        path = source_file(task, neighbor.TRUSTED + filename)
        pattern = rf"(?m)^CREATE (?:TABLE|VIEW) {re.escape(relation)}\s"
        require(re.search(pattern, path.read_text(encoding="utf-8")) is not None,
                f"The host observation relation lacks its startup definition: {relation}")
        observed[relation] = path.relative_to(task).as_posix()
    return observed


def describe(task, frozen):
    inherited = frozen["candidate"]
    before, after = inherited["file_sha256"], _inventory(task)
    migration = passive_migration()
    exact = "sha256:" + sha256(migration).hexdigest()
    require(after == before | {TARGET: exact}, "The successor must change only the passive opening migration")
    return frozen | {"schema_version": "tenantcloud-retired-csv-compensation-passive-journal-v1",
                     "status": "offline_staged_registered_neighbor_passive_journal_host_schedule_pending",
                     "candidate": inherited | {"file_sha256": after, "harbor_task_checksum": "sha256:" + Task(task).checksum,
                                               "task_lock_digest": neighbor.original.task_digest(task)},
                     "passive_expiration_journal": {"parent_preflight_sha256": PARENT_SHA, "donor_sql_sha256": DONOR_SHA,
                                                   "candidate_sql_sha256": exact, "startup_relation_sources": schema_sources(task),
                                                   "required_native_opening_observation": "zero_registered_neighbor_expirations"},
                     "source_tools_sha256": frozen["source_tools_sha256"] | {Path(__file__).name: digest(Path(__file__))}}


def stage(control, pin):
    require(control.parent == LOCAL / "standalone" and pin.parent == LOCAL and not control.exists() and not pin.exists(),
            "Use a fresh separate stage and detached pin")
    frozen = parent()
    task = control / TASK
    copytree(PARENT, task)
    source_file(task, TARGET).write_bytes(passive_migration())
    result = describe(task, frozen)
    with pin.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(result["candidate"]["task_lock_digest"])


def check(control, pin):
    frozen = read(source_file(pin.parent, pin.name))
    require(frozen == describe(control / TASK, parent()), "The passive journal stage or exact preserved source differs from its pin")
    print(frozen["candidate"]["task_lock_digest"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("stage", "check"))
    for field in ("control", "pin"):
        cli.add_argument(field, type=lambda value: Path(value).resolve())
    args = vars(cli.parse_args())
    {"stage": stage, "check": check}[args.pop("action")](**args)
