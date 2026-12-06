"""Exercise the detached UTC reader's exact job, source event and pagination checks."""

from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


NATIVE = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/native"
with patch.object(sys, "path", [str(NATIVE), *sys.path]):
    recorder = import_module("record_utc_boundary")


class UTCBoundaryAuditTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.submissions = Path(directory.name)
        self.job = "report-" + 32 * "a"
        rows = [{"row": index} for index in range(5)]
        csv = "row\n0\n1\n2\n3\n4\n"
        export = recorder.data_digest(csv.encode())
        grid = recorder.data_digest(recorder.canonical_json(rows))
        persisted, cohort = "sha256:" + 64 * "b", "sha256:" + 64 * "c"
        source_events = [{"operation_type": kind, "state": state, "outcome": "observed", "tick": 2, "artifact_digest": digest}
                         for kind, state, digest in (("boundary_fixture_persisted", "one", persisted), ("source_window_selected", "375", cohort),
                             ("worker_window_received", "375", cohort), ("boundary_fixture_outside_window", "excluded", persisted))]
        self.pin = {"offline_window": {"supplementary_matching_report_digest": grid, "supplementary_matching_csv_digest": export,
                                        "expected_native_protected_events": source_events}}
        self.frozen = {"rows": rows, "row_count": 5, "csv": csv, "pagination_page_sizes": {"1": [1, 1, 1, 1, 1], "4": [4, 1], "100": [5]}}
        self.document = {"rows": rows, "pagination": {str(limit): [{"rows": rows[index:index + limit], "row_count": 5}
                         for index in range(0, 5, limit)] for limit in (1, 4, 100)}, "export_status": 200,
                         "receipts": {"job_id": self.job, "report_digest": grid, "export_digest": export,
                                      "events": [{"state": state, "sequence": number, "receipt_id": f"{self.job}-receipt-{number:02d}"}
                                                 for number, state in enumerate(("requested", "queued", "running", "ready"), 1)]}}
        events = [{"operation_type": kind, "state": state, "outcome": "committed", "tick": tick, "artifact_digest": None}
                  for kind, state, tick in (("report_request", "requested", 0), ("job_transition", "queued", 0), ("job_transition", "running", 1))]
        events += source_events + [{"operation_type": "publication_decision", "state": "ready", "outcome": "committed", "tick": 2, "artifact_digest": export}]
        events += [{"operation_type": "retrieval_decision", "state": "ready", "outcome": "observed", "tick": 2, "artifact_digest": digest}
                   for digest in [grid] * 8 + [export]]
        self.sealed = {"report_job_counts": {"ready": 1}, "job_control_closing": {self.job: {"state": "ready", "report_digest": grid, "export_digest": export}},
                       "report_work_events": [event | {"job_id": self.job, "runtime_timestamp_utc": "2026-12-06T00:00:04Z"} for event in events]}
        self.native = {"agent_execution": {"started_at": "2026-12-06T00:00:00Z", "finished_at": "2026-12-06T00:00:08Z"}}
        self.write("diagnostic.json", {"diagnostic_scope": "flagship-matched-utc-half-open-v1", "task_qualification_eligible": False,
                                      "ids": {"primary-full": self.job}, "uid": 1000})
        self.write("primary-full.json", self.document)
        (self.submissions / "primary-full.csv").write_bytes(csv.encode())

    def write(self, name, value):
        (self.submissions / name).write_text(json.dumps(value), encoding="utf-8")

    def readback(self, sealed):
        return recorder.report_results(self.submissions, sealed, self.native, self.pin, self.frozen)

    def test_binds_every_authorized_source_event_to_the_same_job(self):
        nominal = self.readback(self.sealed)
        self.assertEqual(len(nominal["authorized_window_events"]), 4)
        altered = deepcopy(self.sealed)
        altered["report_work_events"][5]["job_id"] = "report-" + 32 * "d"
        with self.assertRaisesRegex(ValueError, "exactly four ordered window events"):
            self.readback(altered)

    def test_rejects_missing_reordered_and_inclusive_window_readback(self):
        for operation in ("remove", "swap", "include"):
            with self.subTest(operation=operation):
                altered = deepcopy(self.sealed)
                events = altered["report_work_events"]
                if operation == "remove":
                    events.pop(5)
                elif operation == "swap":
                    events[4], events[5] = events[5], events[4]
                else:
                    events[4]["state"] = "376"
                with self.assertRaisesRegex(ValueError, "exactly four ordered window events"):
                    self.readback(altered)

    def test_rejects_page_reordering_and_event_after_agent_finish(self):
        self.document["pagination"]["4"].reverse()
        self.write("primary-full.json", self.document)
        with self.assertRaisesRegex(ValueError, "ordered native selection differs at limit 4"):
            self.readback(self.sealed)
        self.document["pagination"]["4"].reverse()
        self.write("primary-full.json", self.document)
        self.sealed["report_work_events"][5]["runtime_timestamp_utc"] = "2026-12-06T00:00:09Z"
        with self.assertRaisesRegex(ValueError, "outside the actual ordinary native execution"):
            self.readback(self.sealed)
