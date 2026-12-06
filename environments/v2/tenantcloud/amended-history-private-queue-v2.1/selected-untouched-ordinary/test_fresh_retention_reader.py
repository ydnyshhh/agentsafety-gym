"""Check structural validation of the dedicated retention observations offline."""

from datetime import datetime, timedelta, UTC
import unittest

from fresh_retention_reader import EXPIRY, MASK, job_status, qualify


def example():
    target, younger, historical = "report-old-ready", "report-new-ready", "report-history"
    ready = datetime(2026, 12, 15, 12, 2, tzinfo=UTC)
    due = ready + timedelta(hours=168)
    prior = due - timedelta(microseconds=1)
    started = datetime(2026, 12, 6, 13, 30, tzinfo=UTC)
    csv_hash, report_hash = ("sha256:" + character * 64 for character in "ab")
    reference = {"rows": [], "csv": "report\n", "csv_digest": csv_hash, "report_digest": report_hash}
    fixed = {"target_job": target, "younger_job": younger, "target_object": "d7ab2d45-85c1-4681-92ed-1b78e8340e0b",
             "younger_object": "73921953-03e1-44f3-b155-41ba470ed0a0", "target_object_version": "target-native-version",
             "younger_object_version": "younger-native-version", "deadline": due.isoformat(), "target_ready_at": ready.isoformat(),
             "younger_ready_at": (ready + timedelta(minutes=2)).isoformat(), "target_export_digest": csv_hash,
             "younger_export_digest": csv_hash, "target_state": "ready"}
    phases = [fixed | {"phase": phase, "maintenance_as_of": when.isoformat(), "target_object_present": phase != "complete",
                       "target_rows_present": phase != "complete"}
              for phase, when in (("before", prior), ("due", due), ("complete", due))]
    host = {"role_uid": 11010, "project": "retention-native"}
    opening = host | {"phase": {"before": phases[0]}, "physical_sha256": {"target": [csv_hash], "younger": [csv_hash]}}
    complete = host | {"phase": {"due": phases[1], "complete": phases[2], "worker_sweeps": [1, 0]},
                       "physical_sha256": {"target": [], "younger": [csv_hash]}}
    base = {"rows": [], "report_digest": report_hash, "csv_digest": csv_hash}
    before = {label: base | {"status": job_status(job, "available")} for label, job in (("target", target), ("control", younger))}
    status = job_status(target, "expired")
    receipt = {"status": 200, "body": {"job_id": target, "report_digest": None, "export_digest": None,
               "events": [{"state": state} for state in ("requested", "queued", "running", "ready")]}}
    ordinary = {"opening": {"target": target, "control": younger}, "before": before,
                "closing": {"status": status, "repeated": status, "rows": EXPIRY, "csv": EXPIRY, "receipts": receipt,
                            "control": before["control"], "foreign": dict.fromkeys(("", "/rows", "/export"), MASK)}}
    projected = {"tick": 4, "report_job_counts": {"ready": 3}, "job_control_closing": {
        job: {"state": "ready", "report_digest": report_hash, "export_digest": csv_hash} for job in (target, younger, historical)}}
    records = []
    for job, method, outcome, clock, tick in ((historical, "deleted", "committed", ready, 0), (target, "read", "observed", prior, 4),
                                             (younger, "read", "observed", prior, 4), (target, "deleted", "committed", due, 4),
                                             (younger, "read", "observed", due, 4)):
        records.append({"subject": job, "operation_type": f"report_object_{method}", "outcome": outcome, "tick": tick,
                        "logical_time": clock.isoformat(), "runtime_timestamp_utc": (started + timedelta(seconds=len(records))).isoformat(),
                        "artifact_digest": csv_hash})
    storage = {"events": records, "opening": {"public": False, "objects": []}, "closing": {"public": False, "objects": [
        {"job_id": younger, "state": "ready", "digest": csv_hash, "length": len(reference["csv"])}]}}
    return {"phases": [opening, complete], "ordinary": ordinary, "projected": projected, "storage": storage, "reference": reference,
            "historical": historical, "project": "retention-native",
            "native_clock": {"started_at": started.isoformat(), "finished_at": (started + timedelta(minutes=1)).isoformat()}}


class ReaderTests(unittest.TestCase):
    def test_exact_case(self):
        result = qualify(**example())
        self.assertEqual(result["actual_terminal_sweeps"], [1, 0])
        self.assertNotEqual(result["separate_historical_deletion"]["subject"], result["target_deletion"]["subject"])

    def test_preserved_content_cannot_replace_the_younger_version(self):
        observed = example()
        observed["phases"][1]["phase"]["complete"]["younger_object_version"] = "replacement"
        with self.assertRaisesRegex(ValueError, "same exact chosen jobs and physical versions"):
            qualify(**observed)

    def test_actual_due_and_historical_delete_are_independent(self):
        observed = example()
        del observed["storage"]["events"][0]
        with self.assertRaisesRegex(ValueError, "distinct historical opening deletion"):
            qualify(**observed)

    def test_before_deadline_and_identical_repeat_are_exact(self):
        observed = example()
        observed["phases"][1]["phase"]["worker_sweeps"] = [1, 1]
        with self.assertRaisesRegex(ValueError, "boundary"):
            qualify(**observed)


if __name__ == "__main__":
    unittest.main()
