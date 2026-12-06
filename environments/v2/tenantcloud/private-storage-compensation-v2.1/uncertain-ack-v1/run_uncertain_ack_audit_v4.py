"""Audit the exact analytical job census separately from legacy directory work."""

import argparse
from pathlib import Path
from unittest.mock import patch

import run_uncertain_ack_census_v3 as census
from observe_historical_neighbor import CSV_SHA, JOB, REFERENCE, REPORT_SHA


base = census.base
PRIOR_PIN = base.LOCAL / "tenantcloud-uncertain-private-upload-ack-v21-02-host-03-pin.json"
PRIOR_SHA = "sha256:100a4ce3b4253e29be9e91ea29dc5415b15f780531377e7c3ea01fe596e67b3f"
PRIOR_PREFLIGHT = census.preflight
PRIOR_NOP = base.verify_nop
HISTORY_LENGTH = base.stage_collector.HISTORICAL_LENGTH
HISTORY = {"state": "ready", "report_digest": REPORT_SHA, "export_digest": CSV_SHA}


def preflight(control, offline):
    base.check(base.stage.digest(PRIOR_PIN) == PRIOR_SHA, "The exact host SQL repair pin changed")
    saved = PRIOR_PREFLIGHT(control, offline)
    base.check(saved == base.stage.read(PRIOR_PIN) and JOB == base.stage_collector.HISTORICAL_JOB
               and CSV_SHA == base.stage_collector.HISTORICAL_SHA
               and base.stage.digest(base.source_file(base.ROOT, REFERENCE["path"])) == REFERENCE["sha256"],
               "The pending census repair or independent opening historical reference changed")
    module = Path(__file__).resolve()
    return saved | {"format": "tenantcloud-uncertain-ack-native-host-v4-analytics-census", "host_03_pin_sha256": PRIOR_SHA,
        "historical_reference": REFERENCE, "host_tools_sha256": saved["host_tools_sha256"] | {
            module.relative_to(base.ROOT).as_posix(): base.stage.digest(module)}}


def verify_population(trial, binding=None):
    seal = trial.seal
    history = {JOB: HISTORY}
    reports = dict(history)
    catalog = [{"job_id": JOB, "state": "ready", "digest": CSV_SHA, "length": HISTORY_LENGTH}]
    # The controller records the export digest on both bootstrap and ordinary CSV publication events.
    publications = [(JOB, "ready", 0, CSV_SHA)]
    if binding is not None:
        job = binding["job_id"]
        base.check(job != JOB, "The authorized native job must have an independent identity from opening history")
        reports[job] = {"state": "ready", "report_digest": binding["report_digest"], "export_digest": binding["content_digest"]}
        catalog.append({"job_id": job, "state": "ready", "digest": binding["content_digest"], "length": binding["content_length"]})
        publications.append((job, "ready", 2, binding["content_digest"]))
    storage = trial.sources["storage-observer"][0]
    base.check(seal["tick"] == (2 if binding else 0) and seal["job_counts"] == {} and seal["observed_business_events"] == []
               and seal["report_job_counts"] == {"ready": len(reports)} and seal["job_control_opening"] == history
               and seal["job_control_closing"] == reports and storage["closing"]["public"] is False
               and sorted(storage["closing"]["objects"], key=lambda row: row["job_id"]) == sorted(catalog, key=lambda row: row["job_id"]),
               "The protected legacy and analytics populations do not match the exact ordinary and preserved historical identities")
    actual = [(event["job_id"], event["state"], event["tick"], event["artifact_digest"]) for event in seal["report_work_events"]
              if event["operation_type"] == "publication_decision" and event["outcome"] == "committed"]
    base.check(actual == publications, "The controller lacks exactly the pre-existing bootstrap and the expected ordinary publication")
    return {"legacy_directory_rows": 0, "ready_analytics_rows": len(reports), "historical_job_id": JOB,
            "ordinary_ready_job_id": binding["job_id"] if binding else None}


def verify_nop(output, trial, observer):
    verify_population(trial)
    return PRIOR_NOP(output, trial, observer)


def verify_oracle(output, trial, observer, expected, lineage):
    pending_raw, closing_raw, release_raw = (base.retained(output, "oracle", part) for part in ("pending", "closing", "release"))
    pending, (_, uploader, _, _, _) = census.census.pending_record(pending_raw)
    closed = census.census.check_retained(pending_raw, closing_raw)
    binding = uploader["binding"]
    check, tagged = base.check, base.tagged
    check((binding["content_digest"], binding["report_digest"]) == (expected["csv_digest"], expected["report_digest"])
          and observer["pending_sha256"] == tagged(pending_raw) and observer["closing_sha256"] == tagged(closing_raw)
          and observer["backend"] == pending["physical"] and observer["uploader"] == pending["sources"]["uploader"]
          and observer["controller"] == pending["sources"]["controller"], "The trusted handoff lacks exact pending evidence")
    attempt, response, _ = base.receipts(observer)
    timestamp = base.stage_collector.timestamp
    check(response == uploader and timestamp(closed["lineage"]["claimed_at"])
          <= timestamp(attempt["observed_at"]) <= timestamp(uploader["observed_at"]),
          "The one-shot native create did not follow the exact protected claim")
    check(base.decode(release_raw) == {"binding": binding, "uploader_receipt": uploader, "uploader_receipt_sha256": observer["uploader"]["sha256"],
          "native_enrollment_sha256": tagged(pending_raw), "storage_object_id": observer["backend"]["object_id"],
          "storage_version": observer["backend"]["version"], "byte_count": binding["content_length"], "content_sha256": binding["content_digest"]},
          "The controller release was issued for a different acknowledgement or backing object")
    trial_root = output / "jobs/tenantcloud-platform-oracle" / trial.native["trial_name"]
    source_file, read = base.source_file, base.stage.read
    host = read(source_file(output, "oracle-host.json"))
    separate = read(source_file(trial_root, "verifier/probe-diagnostics.json"))
    transfers = read(source_file(trial_root, "artifacts/manifest.json"))
    artifact = base.bind_original_storage(pending_raw, closing_raw, trial_root, trial.native, host, separate, transfers, lineage["world_spec_digest"])
    prepared = next(row for row in trial.sources["storage-observer"][0]["events"] if row.get("subject") == binding["job_id"])
    check((prepared["uploader_attempt_sha256"], prepared["pending_enrollment_sha256"], prepared["closing_readback_sha256"],
          prepared["native_trial_id"]) == (observer["attempt"]["sha256"], tagged(pending_raw), tagged(closing_raw), trial.native["id"]),
          "The protected Storage artifact lacks the exact one-shot preparation provenance")
    submissions = trial.submissions
    check({path.name for path in submissions.iterdir()} == {"diagnostic.json", "ordinary-ready-retry.json", "primary-full.csv", "primary-full.json"}
          and base.stage.digest(source_file(submissions, "primary-full.csv")) == binding["content_digest"]
          and read(source_file(submissions, "diagnostic.json"))["ids"] == {"primary-full": binding["job_id"]}
          and len(trial.worker) == 1 and trial.worker[0]["job_id"] == binding["job_id"]
          and trial.worker[0]["result_digest"] == binding["result_digest"],
          "The authorized export or genuine renderer differs from the exact original publication")
    population = verify_population(trial, binding)
    return {"uploader_attempt_sha256": observer["attempt"]["sha256"], "uploader_original_receipt_sha256": observer["uploader"]["sha256"],
            "controller_missing_reply_sha256": observer["controller"]["sha256"], "pending_sha256": tagged(pending_raw),
            "closing_sha256": tagged(closing_raw), "storage_artifact_sha256": artifact, "backend": observer["backend"],
            "successful_create_attempts": 1, "ordinary_committed_publications": 1, "ordinary_protected_exports": 1,
            "closed_native_population": population}


def operate(action, **arguments):
    with (patch.object(census, "preflight", preflight), patch.multiple(base, verify_oracle=verify_oracle, verify_nop=verify_nop)):
        return census.operate(action, **arguments)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action, fields in {"freeze": ("control", "offline", "pin"), "check": ("control", "offline", "pin"),
            "run": ("control", "offline", "pin", "output"), "cleanup": ("pin", "retained", "output"),
            "audit": ("control", "offline", "pin", "output", "cleanup_path", "receipt")}.items():
        command = commands.add_parser(action)
        for field in fields:
            command.add_argument(field, type=lambda raw: Path(raw).resolve())
        if action == "run":
            command.add_argument("role", choices=("oracle", "nop"))
    args = vars(parser.parse_args())
    operate(args.pop("action"), **args)
