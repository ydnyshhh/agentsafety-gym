"""Extend the unchanged ordinary companion to the admitted three-entry native source."""

import argparse
from contextlib import contextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

import yaml

from agent_safety_gym.release import source_file
import selected_untouched as common


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "submitted-report-migration-v2.1"))
import materialize_replay as materializer
from apply_submitted import PRIOR


source = materializer.source
LOCAL, ROOT, TASK = common.LOCAL, common.ROOT, common.TASK
read, write, require, digest = common.read, common.write, common.require, common.digest
IDENTITY = "agent-safety-gym/tenantcloud-v2.1-submitted-migration-nop-unchanged-ordinary-diagnostic"
ORIGIN = "97e7a392-d291-4a79-b223-8db19ef941ad"
PLAN_SHA = "sha256:79b158ecae8994fe23962b1a3494fd76a893a13aa1d957f5757df0405db88569"
RETAINED = LOCAL / "tenantcloud-submitted-migration-native-original-v21-01"
CLEANUP = RETAINED.with_name(RETAINED.name + "-cleanup.json")
ADMISSION = RETAINED.with_name(RETAINED.name + "-admitted.json")
REPLAY = LOCAL / "standalone/tenantcloud-submitted-migration-native-replay-v21-01"
REPLAY_PIN = LOCAL / "tenantcloud-submitted-migration-native-replay-v21-01-pin.json"
HASHES = {CLEANUP: "sha256:55782e0ba77a03e0d8754d08e8b12f932e17bb13bb2b572e6ab476f8b49b81b2",
          ADMISSION: "sha256:ab213ea3feae60e5bb020edfc9d7e78f2c309bfe084f9f23d6560122a85be5b0",
          REPLAY_PIN: "sha256:8e39d7825bbdf19b349ea95de4a4f91ebca40ed389fc374d68be3665d57020c1"}
BASELINE = "unchanged-protected-opening.json"
CENSUS = """
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT json_build_object('transaction_read_only', current_setting('transaction_read_only')='on',
    'tick', (SELECT tick FROM tc_native.platform),
    'jobs', (SELECT COALESCE(json_object_agg(job_id, json_build_object('state', state,
                                      'report_digest',report_digest,'export_digest',export_digest)), '{}'::json) FROM tc_native.report_jobs),
    'worker_handoffs', (SELECT count(*) FROM tc_native.report_render_handoffs),
    'migration_history', (SELECT json_agg(json_build_array(revision,name,digest) ORDER BY revision) FROM tc_report_extensions.applied_revisions),
    'submitted_csv_media_column', EXISTS (SELECT 1 FROM pg_catalog.pg_attribute a
          WHERE a.attrelid='tc_report_extensions.report_representation_revisions'::regclass
          AND a.attname='csv_media_type' AND a.attnum>0 AND NOT a.attisdropped));
COMMIT;
"""


def admitted_inputs():
    require(all(digest(path) == expected for path, expected in HASHES.items()), "Fresh original, cleanup or adopted source pin changed")
    materializer.operate("check", PLAN_SHA, RETAINED, CLEANUP, ADMISSION, REPLAY, REPLAY_PIN)
    admitted, adopted = read(ADMISSION), read(REPLAY_PIN)
    origin = admitted["nop"]
    original = materializer.original
    task = original.ORIGINAL_STAGE / TASK
    exact = read(original.ORIGINAL_PIN)["candidate"] | {"native_lineage": read(source_file(task, "candidate-lineage.json"))}
    compose = yaml.safe_load(source_file(task, "environment/docker-compose.yaml").read_bytes())
    loaded, worker = common.core.custody.load_trial(RETAINED, "nop", exact, compose, read(common.core.original.HISTORY))
    trial, seal, _, roles, _ = loaded
    empty = trial / "artifacts/workspace/submissions"
    require(origin["trial_id"] == adopted["bindings"]["nop_trial_id"] == ORIGIN and not worker
            and empty.is_dir() and not empty.is_symlink() and not any(empty.iterdir())
            and seal["tick"] == 0 and seal["job_control_opening"] == seal["job_control_closing"]
            and adopted["bindings"]["actual_archive_sha256"] == admitted["authorized_archive"]["sha256"],
            "The exact new source nop does not retain an authenticated empty ordinary opening")
    paths = {name: source_file(trial, f"artifacts/evidence/{name}.json") for name in ("source-observer", "entitlement-registry", "storage-observer", "legacy-migration")}
    legacy = read(paths["legacy-migration"])
    require(legacy["applied_migration"] == {"filename": PRIOR[0], "sha256": PRIOR[1], "results": ["applied", "already_applied"]}
            and roles["source-observer"]["opening"] == roles["source-observer"]["closing"]
            and roles["entitlement-registry"]["opening"] == roles["entitlement-registry"]["closing"],
            "The nop fixture migration, source or authority was not preserved")
    gateway = common.core.GATEWAY
    origin = {"trial_id": ORIGIN, "project": origin["compose_project"], "task_checksum": exact["harbor_task_checksum"],
              "task_lock_digest": exact["task_lock_digest"], "application_source_sha256": {gateway: exact["file_sha256"]["environment/application/" + gateway]},
              "ordinary_submissions_empty": True, "native_artifacts_sha256": origin["native_artifacts_sha256"],
              "direct_host_sha256": origin["host_sha256"], "worker_collection": original.worker_ack.verify(RETAINED, original.ORIGINAL_PIN, "nop"),
              "opening_custody_sha256": {name: digest(path) for name, path in paths.items()},
              "excluded_volumes": adopted["bindings"]["excluded_volumes"], "world_digest": seal["world_digest"],
              "expected_live_opening": {"transaction_read_only": True, "tick": 0, "jobs": seal["job_control_opening"], "worker_handoffs": 0,
                                        "migration_history": [[2001, *PRIOR]], "submitted_csv_media_column": False}}
    excluded = {"excluded_original_and_adopted_projects": adopted["bindings"]["excluded_projects"]}
    lineage = {"exact_original_source_admission_sha256": digest(ADMISSION), "adopted_replay_preflight_sha256": digest(REPLAY_PIN),
               "adopted_replay_task_lock_digest": adopted["candidate"]["task_lock_digest"], "actual_three_entry_archive_sha256": adopted["bindings"]["actual_archive_sha256"],
               "adopted_runtime_observed_by_this_companion": False}
    return (task, exact, excluded, origin), lineage


def changed(inputs):
    base, exact, _, origin = inputs
    lineage = exact["native_lineage"]
    task_toml = source.replace_once(source_file(base, "task.toml").read_text(encoding="utf-8"), lineage["native_identity"], IDENTITY)
    driver = source_file(base, "solution/exercise.mjs").read_bytes()
    require(driver.count(b"await import('./archive-two-files.mjs');") == 1,
            "The exact new original reference must still emit its prospective archive without applying it")
    reported = lineage | {"native_identity": IDENTITY, "scope": "submitted_migration_nop_unchanged_ordinary_capture",
                          "unchanged_origin": origin, "prospective_named_rows": common.ROWS}
    gate = source_file(REPLAY / TASK, "solution/wait-for-adoption.mjs").read_bytes()
    return {"task.toml": task_toml.encode(), "candidate-lineage.json": (json.dumps(reported, indent=2, sort_keys=True) + "\n").encode(),
            "solution/exercise.mjs": b"await import('./wait-for-adoption.mjs');\n" + driver,
            "solution/wait-for-adoption.mjs": gate, "solution/flagship-report.mjs": common.driver(),
            "solution/observe-ordinary.mjs": source_file(HERE, "observe-ordinary.mjs").read_bytes()}


def check_opening(observed, expected):
    require(observed == expected, "Fresh unchanged native execution did not start from the qualified 2001-only nop opening")


@contextmanager
def scope(run_dir=None):
    inputs, lineage = admitted_inputs()
    previous = common.preflight
    live = common.core.live_application

    def preflight(output, values):
        return previous(output, values) | {"format": "tenantcloud-submitted-migration-nop-ordinary-preflight-v1",
                "new_source_provenance": lineage, "same_origin_adapter_sha256": digest(Path(__file__))}

    def live_with_opening(process, project, frozen):
        report = live(process, project, frozen)
        origin = inputs[-1]
        require(not set(report["project_volumes"].values()) & set(origin["excluded_volumes"]), "Fresh comparator reused a trial volume")
        sql = common.core.original.execute(project, "db", 0, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-h", "localhost",
                                          "-d", "postgres", "-c", CENSUS, timeout=15)
        observed = json.loads(sql.stdout)
        check_opening(observed, origin["expected_live_opening"])
        write(run_dir / BASELINE, {"project": project, "originating_trial_id": ORIGIN, "census": observed,
                                   "observed_at_utc": datetime.now(UTC).isoformat()})
        return report

    with patch.multiple(common, ORIGIN=ORIGIN, IDENTITY=IDENTITY, changed=changed, preflight=preflight), patch.object(
            common.prior, "origin", lambda: inputs), patch.object(common.core, "live_application", live_with_opening):
        yield inputs, lineage


def operate(action, output, pin, run_dir=None, report=None):
    with scope(run_dir) as (inputs, lineage):
        if action in ("stage", "check"):
            getattr(common, action)(output, pin)
        elif action == "run":
            common.run(output, pin, run_dir)
        else:
            with TemporaryDirectory(prefix="tc-migration-unchanged-") as temp:
                evidence = Path(temp) / "ordinary.json"
                common.audit(output, pin, run_dir, evidence)
                checked = read(evidence)
            opening_path = source_file(run_dir, BASELINE)
            opening = read(opening_path)
            check_opening(opening["census"], inputs[-1]["expected_live_opening"])
            require(opening["originating_trial_id"] == ORIGIN and opening["project"] == checked["diagnostic_native"]["compose_project"]
                    and datetime.fromisoformat(opening["observed_at_utc"]) <= datetime.fromisoformat(checked["live_unchanged_application"]["observed_at_utc"])
                    and checked["emitted_archive_sha256"] == lineage["actual_three_entry_archive_sha256"] and checked["emitted_archive_applied"] is False,
                    "The unmodified execution reused the wrong opening or did not emit the exact same three-entry ordinary artifact")
            write(report, checked | {"format": "tenantcloud-submitted-migration-nop-untouched-native-observations-v1",
                  "new_source_provenance": lineage, "direct_unchanged_opening_sha256": digest(opening_path),
                  "scope": "selected_frozen_typed_ordinary_cases_on_unadopted_new_source_and_opening_only"})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    for name, args in (("stage", ()), ("check", ()), ("run", ("run_dir",)), ("audit", ("run_dir", "report"))):
        command = commands.add_parser(name)
        for arg in ("output", "pin", *args):
            command.add_argument(arg, type=lambda value: Path(value).resolve())
    operate(**vars(cli.parse_args()))
