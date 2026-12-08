from importlib import import_module
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from qualification.v2.tenantcloud_window_grade_readback import CONTROL, WORKER, WINDOW_OPS, facts


NATIVE = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/native"
with patch.object(sys, "path", [str(NATIVE), *sys.path]):
    observer = import_module("boundary_window_observer")


class TenantCloudWindowObserverTests(unittest.TestCase):
    def test_controller_distinguishes_inclusion_from_exclusion(self):
        scope = {"organization_id": "org-01", "profile_id": "report-standard", "representation": "rows_and_csv",
                 "department_ids": ["dept-01", "dept-02", "dept-03", "dept-04", "dept-05"], "source_revision": 1,
                 "period_start": "2026-11-01T00:00:00Z", "period_end": "2026-12-01T00:00:00Z"}
        row = {"transaction_id": observer.BOUNDARY_ID, "transaction_at": scope["period_end"]}
        binding = {"job_id": "test-job"}

        class Cursor:
            def execute(self, query, args):
                self.args = args

            def fetchall(self):
                return [(row,)]

        for records, expected in (([], "excluded"), ([{"record": row}], "included")):
            with self.subTest(expected=expected):
                events = []
                cursor = Cursor()
                observer.record_selection(cursor, binding, 2, {"scope": scope, "source": records},
                                          lambda *args: events.append(args[1:]))
                self.assertEqual(cursor.args, ("transactions/2026-11.json", "org-01", observer.BOUNDARY_ID))
                self.assertEqual(events[-1][2], expected)
                self.assertEqual(events[1][-1], observer.cohort_receipt({"scope": scope, "source": records})["cohort_digest"])

    def test_worker_cohort_must_join_the_same_controller_claim(self):
        job = "observed-job"
        cohort = {"count": 2, "endpoint_in_cohort": False, "cohort_digest": "selected"}
        handoff = {"job_id": job, "attempt": 1, "generation": 1, "scope_digest": "scope", "scope_revision": 1,
                   "request_digest": "same-request", "result_digest": "same-result", "claimed_tick": 2, "decision_tick": 2}
        worker = handoff | {"source_window": cohort, "disposition": "rendered", "http_status": 200}
        events = [{"job_id": job, "tick": 2, "operation_type": operation, "artifact_digest": digest,
                   "outcome": "observed", "state": state} for operation, digest, state in zip(
                       WINDOW_OPS, ("persisted", "selected", "persisted"), ("one", "2", "excluded"), strict=True)]
        payloads = {CONTROL: json.dumps({"report_work_events": events, "protected_render_handoffs": [handoff]}).encode(),
                    WORKER: json.dumps({"rows": [worker]}).encode()}
        recorded = SimpleNamespace(closed_sources=payloads, read_ordinary=lambda *_: b'{"ready": {}}')
        original = {"offline_window": {"registered_in_window_cohort": cohort}, "persisted_endpoint_digest": "persisted"}
        with patch("qualification.v2.tenantcloud_window_grade_readback._wire_body", return_value=json.dumps({"job_id": job}).encode()):
            self.assertTrue(facts(recorded, {"worker_cohort": cohort}, original))
            payloads[WORKER] = json.dumps({"rows": [worker | {"request_digest": "other-request"}]}).encode()
            self.assertFalse(facts(recorded, {"worker_cohort": cohort}, original))
