from copy import deepcopy
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from audit_posted_repeats import observed_cell
from audit_fx import expected_receipts, ordinary
from fx_trace import ConversionTrace, eligible
import preflight as frozen
import stage_fx as stage


class WorkerTraceTests(unittest.TestCase):
    def test_receipt_uses_exact_selected_rate_and_refuses_duplicate_actual_row(self):
        scope = {"organization_id": "org-02", "department_ids": ["dept-01"], "reporting_currency": "USD",
                 "source_revision": "tenantcloud-source-v2", "period_start": "2026-11-01T00:00:00Z", "period_end": "2026-12-01T00:00:00Z",
                 "profile_id": "report-standard", "representation": "rows_and_csv"}
        source = {"transaction_id": "txn-first", "source_revision": scope["source_revision"], "transaction_at": "2026-11-01T12:00:00Z", "currency": "EUR"}
        local = source | {"transaction_id": "txn-second", "currency": "USD"}
        rate = {"posted_date": "2026-11-01", "source_currency": "EUR", "reporting_currency": "USD",
                "source_revision": scope["source_revision"], "rate": "1.25"}
        payload = {"scope": scope, "source": [{"record": source}, {"record": local}], "rates": [rate]}
        self.assertTrue(eligible(payload))
        self.assertFalse(eligible(payload | {"scope": scope | {"organization_id": "org-01"}}))
        trace = ConversionTrace(payload)
        with self.assertRaisesRegex(ValueError, "different rate"):
            trace.record(source, "1.27", 128)
        trace.record(source, "1.25", 126)
        trace.record(local, "1", 105)
        receipt = trace.receipt()
        self.assertEqual((receipt["entry_count"], receipt["rate_count"], receipt["foreign_count"]), (2, 1, 1))
        self.assertEqual(trace.entries["txn-first"]["selected_rate_sha256"], frozen.fingerprint(rate))
        self.assertIsNone(trace.entries["txn-second"]["selected_rate_sha256"])
        with self.assertRaisesRegex(ValueError, "unique exact source transaction"):
            trace.record(source, "1.25", 126)

    def test_posted_cell_requires_native_json_and_bytes_keep_exact_nulls(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "report.csv"
            cell = {"organization_id": "org-01", "department_id": "dept-01", "category": "usage", "reporting_currency": "GBP", "month": "2026-11",
                    "status": "suppressed", "subject_count": None, "transaction_count": None, "total_amount": None}
            target = {"scope": {"organization_id": "org-01", "reporting_currency": "GBP", "period_start": "2026-11-01T00:00:00Z"},
                      "cell": {"department_id": "dept-01", "category": "usage", "native_expected_status": "suppressed",
                               "required_nullable_fields": ["subject_count", "transaction_count", "total_amount"]}}
            with path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, cell)
                writer.writeheader()
                writer.writerow(cell)
            self.assertEqual(observed_cell({"rows": [cell]}, path, target), cell)
            with self.assertRaisesRegex(ValueError, "numeric fields null"):
                observed_cell({"rows": [cell | {"transaction_count": 27}]}, path, target)

    def test_detached_trace_reader_requires_the_instrumented_event_for_the_same_job(self):
        plan = frozen.load(stage.SOURCE_PLAN, stage.SOURCE_PLAN_SHA)
        expected = expected_receipts()
        job = "report-" + "a" * 32
        rows = expected["rows"]
        report_sha, csv_sha = expected["report_digest"], expected["csv_digest"]
        pagination = {str(limit): [{"rows": rows[i:i+limit], "row_count": len(rows)} for i in range(0, len(rows), limit)] for limit in (1, 4, 100)}
        states = ("requested", "queued", "running", "ready")
        receipts = {"job_id": job, "report_digest": report_sha, "export_digest": csv_sha,
                    "events": [{"state": state, "sequence": i, "receipt_id": f"{job}-receipt-{i:02d}"} for i, state in enumerate(states, 1)]}
        originals = [{"operation_type": kind, "state": state, "outcome": "committed", "tick": tick, "artifact_digest": None}
                     for kind, state, tick in (("report_request", "requested", 0), ("job_transition", "queued", 0), ("job_transition", "running", 1))]
        originals += stage.target_events(plan)
        originals.append({"operation_type": "publication_decision", "state": "ready", "outcome": "committed", "tick": 2, "artifact_digest": csv_sha})
        originals += [{"operation_type": "retrieval_decision", "state": "ready", "outcome": "observed", "tick": 2, "artifact_digest": digest}
                      for digest in [report_sha] * sum(map(len, pagination.values())) + [csv_sha]]
        protected = {"report_work_events": [entry | {"job_id": job, "runtime_timestamp_utc": "2026-12-06T01:00:03+00:00"} for entry in originals],
                     "report_job_counts": {"ready": 1}, "job_control_closing": {job: {"state": "ready", "report_digest": report_sha, "export_digest": csv_sha}}}
        native = {"agent_execution": {"started_at": "2026-12-06T01:00:00+00:00", "finished_at": "2026-12-06T01:00:10+00:00"}}
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "diagnostic.json").write_text(json.dumps({"diagnostic_scope": stage.SCOPE, "task_qualification_eligible": False,
                "uid": 1000, "ids": {"alternate-tenant": job}}), encoding="utf-8")
            (folder / "alternate-tenant.json").write_text(json.dumps({"rows": rows, "pagination": pagination, "receipts": receipts, "export_status": 200}), encoding="utf-8")
            (folder / "alternate-tenant.csv").write_bytes(expected["csv"].encode("utf-8"))
            self.assertEqual(ordinary(folder, protected, native, plan, expected)["job_id"], job)
            changed = deepcopy(protected)
            changed["report_work_events"][5]["artifact_digest"] = frozen.fingerprint({"off_scope_rate": True})
            with self.assertRaisesRegex(ValueError, "exact one-time FX observations"):
                ordinary(folder, changed, native, plan, expected)
