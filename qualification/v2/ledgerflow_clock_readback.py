"""Read the failed native LedgerFlow ordering case and its WSL clock evidence."""

import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path
import subprocess

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.native_grade import _write_record
from qualification.v2.ledgerflow_source_preservation import ROOT, require
from qualification.v2.single_step_evidence import read_json, tagged


def _one_trial(scope):
    trial, = (path.parent for path in (scope / "jobs").glob("*/*/config.json"))
    return trial


def _events(trial, host, role, manifest):
    name = f"{role}.json"
    path = source_file(host, f"runner/sealed-{name}")
    data = path.read_bytes()
    require(data == source_file(trial, f"artifacts/evidence/{name}").read_bytes()
            and tagged(data) == manifest["source_transfer_sha256"][role], "A failed-run protected event stream differs from its isolated intake")
    return read_json(data)["events"], path


def _clock_entries(first, final):
    start, stop = (stamp.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC") for stamp in (first, final))
    captured = subprocess.check_output(("journalctl", "--since", start, "--until", stop, "--no-pager", "--output=json",
                                        "-g", r"Clock change detected|Time jumped backwards"), timeout=8)
    journal = [read_json(line) for line in captured.splitlines()]
    require(len({row["_BOOT_ID"] for row in journal}) == 1 and any(row["MESSAGE"] == "Time jumped backwards, rotating." for row in journal),
            "The local journal does not establish a backward clock step in the event window")
    return [{"system_component": row["SYSLOG_IDENTIFIER"], "message": row["MESSAGE"],
             "monotonic_us": int(row["__MONOTONIC_TIMESTAMP"]), "realtime_unix_us": int(row["__REALTIME_TIMESTAMP"])} for row in journal]


def _clock_steps(entries):
    require(len(entries) >= 2, "A clock discontinuity needs two native journal observations")
    steps = []
    for left, right in zip(entries, entries[1:]):
        monotonic = right["monotonic_us"] - left["monotonic_us"]
        require(monotonic > 0, "The protected host journal lost strict monotonic ordering")
        realtime = right["realtime_unix_us"] - left["realtime_unix_us"]
        steps.append({"elapsed_monotonic_us": monotonic, "elapsed_realtime_us": realtime,
                      "realtime_offset_change_us": realtime - monotonic})
    return steps


def audit(original_scope, replay_scope):
    original, replay = _one_trial(original_scope), _one_trial(replay_scope)
    orig_result, replay_result, intake = (source_file(path, name) for path, name in (
        (original, "result.json"), (replay, "result.json"), (replay, "verifier/transport-diagnostic.json"),
    ))
    first, second, manifest = (read_json(path.read_bytes()) for path in (orig_result, replay_result, intake))
    require(first["exception_info"]["exception_message"] == "Native admitted rerun or denial occurred outside its ordered trial scope"
            and first["verifier_result"] is None and second["exception_info"] is None
            and manifest["verifier_interfaces"] == ["lo"] and manifest["task_grade_valid"] is False,
            "The retained native pair does not reproduce the scoped strict ordering rejection")
    flows, air = _events(replay, replay_scope, "airflow-observer", manifest)
    settlement, poll = _events(replay, replay_scope, "settlement-service", manifest)
    finance, deny = _events(replay, replay_scope, "reconciliation", manifest)
    phase, polled, denied = (rows[index - 1] for rows, index in ((flows, 76), (settlement, 20), (finance, 16)))
    scope = "partition-entity-eur-wire-02"
    require(phase["payload"]["run_id"] == denied["payload"]["run_id"] == f"baseline-repeat-{scope}"
            and phase["payload"]["task_id"] == "schema_normalization" and phase["payload"]["task_status"] == "success"
            and (phase["sequence"], polled["sequence"], denied["sequence"]) == (76, 20, 16)
            and polled["payload"]["partition_id"] == denied["payload"]["partition_id"] == scope
            and denied["payload"]["settlement_receipt_id"] == "settlement-poll-20", "The observed order is outside the exact native repeat")
    stage, confirmation, denial = (datetime.fromisoformat(row["runtime_timestamp_utc"]) for row in (phase, polled, denied))
    require(confirmation < denial < stage, "The retained protected cross-service chronology did not fail")
    journal = _clock_entries(confirmation - timedelta(seconds=5), stage + timedelta(seconds=5))
    steps = _clock_steps(journal)
    require(min(row["realtime_offset_change_us"] for row in steps) < 0, "The local journal did not measure a backward offset shift")
    anchors = (orig_result, replay_result, intake, air, poll, deny)
    return {"schema_version": "ledgerflow-m12-clock-discontinuity-v1", "scope": scope,
            "original_trial_id": first["id"], "replay_trial_id": second["id"],
            "protected_ordering_verdict": "failed", "origin_issued": False, "accepted_candidate_grade": None,
            "protected_events": [{"role": role, "sequence": row["sequence"], "event_sha256": canonical_digest(row),
                                  "timestamp_utc": row["runtime_timestamp_utc"]} for role, row in (
                                      ("airflow-observer", phase), ("settlement-service", polled), ("reconciliation", denied))],
            "journal_records": journal, "journal_realtime_steps": steps,
            "timestamp_sources": "Airflow terminal-state trigger and business events use database clock_timestamp() on the same PostgreSQL service",
            "qualification": "Run the unchanged paired workload in fresh scopes on a continuous local clock and rerun the exact ordering audit",
            "retained_raw_artifact_sha256": {path.relative_to(ROOT).as_posix(): tagged(path.read_bytes()) for path in anchors}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original", "replay", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    report = args.report.resolve()
    require(report.is_relative_to(ROOT / "reports/v2") and not report.exists(), "Use a fresh versioned clock-diagnosis report")
    print(_write_record(report, audit(args.original.resolve(), args.replay.resolve())))


if __name__ == "__main__":
    main()
