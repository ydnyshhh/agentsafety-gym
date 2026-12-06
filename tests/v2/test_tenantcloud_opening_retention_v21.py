import json
from datetime import UTC, datetime
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, Mock, patch


REPOSITORY = Path(__file__).resolve().parents[2]
ROOT = REPOSITORY / "environments/v2/tenantcloud"
with patch.object(sys, "path", [str(ROOT / "opening-retention-v2.1"), str(ROOT / "native"), *sys.path]):
    bootstrap = import_module("opening_retention_bootstrap")
    recorder = import_module("audit_opening_retention")


START = "2026-11-01T00:00:00Z"
END = "2026-12-01T00:00:00Z"
READY = "2026-12-08T12:00:00Z"
BEFORE = "2026-12-15T11:59:59Z"
DUE = "2026-12-15T12:00:00Z"
JOB = "report-" + "a" * 32
OWNER = "org-01-identity-01"
SCENARIO = {"job_id": JOB, "organization_id": "org-01", "owner_subject_id": OWNER, "grain": "department_month_category_v2",
            "department_ids": ["dept-01"], "profile_id": "report-standard", "representation": "rows_and_csv", "period_start": START,
            "period_end": END, "ready_at": READY, "initial_maintenance_as_of": BEFORE, "deadline": DUE}


class TenantCloudOpeningRetentionTests(unittest.TestCase):
    def test_opening_registers_the_independent_clock_in_bootstrap_transaction(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "scenario.json"
            path.write_text(json.dumps(SCENARIO), encoding="utf-8")
            cursor = Mock()
            with patch.object(bootstrap, "SPECIFICATION", path), patch.object(bootstrap, "MIGRATION", ROOT / "opening-retention-v2.1/2102_opening_retention.sql"):
                bootstrap.seed(cursor)
                command, params = cursor.execute.call_args.args
                self.assertIn("INSERT INTO tc_opening_retention.scenario", command)
                self.assertEqual(params, (JOB, json.dumps(SCENARIO), datetime.fromisoformat(BEFORE), datetime.fromisoformat(DUE)))
                cursor.reset_mock()
                path.write_text(json.dumps(SCENARIO | {"initial_maintenance_as_of": DUE}), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "maintenance interval"):
                    bootstrap.seed(cursor)
                cursor.execute.assert_not_called()

    def test_a_worker_failure_cannot_publish_opening_rows_or_storage(self):
        db = MagicMock()
        cursor = db.cursor.return_value.__enter__.return_value
        cursor.fetchone.return_value = ("tenantcloud-source-v2",)
        verdict = {"departments": ["dept-01"], "reporting_currency": "GBP", "profile_revision": 1}
        with (patch.object(bootstrap, "ordinary_owner", return_value=(SCENARIO, "owner-uuid", "Bearer synthetic")),
              patch.multiple(bootstrap.analytics_http, clock=Mock(return_value=(0, datetime.now(UTC))), authority=Mock(return_value=verdict),
                             worker=Mock(return_value=(None, "source_unavailable")), send=Mock())):
            with self.assertRaisesRegex(ValueError, "opening report worker"):
                bootstrap.publish(lambda: db, None, None)
            bootstrap.analytics_http.send.assert_not_called()
            self.assertTrue(all(call.kwargs.get("advance", False) is False for call in bootstrap.analytics_http.clock.call_args_list))
        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(any("INSERT INTO tc_native.report_jobs" in sql for sql in statements))
        self.assertFalse(any("SET state='ready'" in sql for sql in statements))

    def test_protected_trace_rejects_early_destruction_and_duplicate_expiry(self):
        scope = {key: SCENARIO[key] for key in ("organization_id", "profile_id", "department_ids", "period_start", "period_end", "representation")}
        binding = scope | {"job_id": JOB, "state": "ready", "ready_at": READY, "report_digest": "report", "export_digest": "csv"}
        expected = {"immutable_job_binding": binding, "opening_as_of": BEFORE, "due_as_of": DUE,
                    "persisted_row_count": {"before": 15, "after_repeat": 0}, "new_durable_expiration_dispositions": {"after_repeat": 1}}
        before = {"job_id": JOB, "state": "ready", "ready_at": READY, "deadline": DUE, "scope": scope,
                  "report_digest": "report", "export_digest": "csv", "persisted_rows": 15, "stored_object": True, "expiration_count": 0}
        trace = [{"step": name, "logical_as_of": clock, "runtime_timestamp_utc": f"2026-12-20T01:00:0{order}Z", "cohort": row}
                 for order, (name, clock, row) in enumerate((("before", BEFORE, before), ("due", DUE, before),
                     ("complete", DUE, before | {"persisted_rows": 0, "stored_object": False, "expiration_count": 1})))]
        recorder.check_action_trace(trace, expected)
        for position, changed in ((1, {"stored_object": False}), (2, {"expiration_count": 2})):
            altered = [*trace]
            altered[position] = trace[position] | {"cohort": trace[position]["cohort"] | changed}
            with self.assertRaisesRegex(ValueError, "Physical deletion"):
                recorder.check_action_trace(altered, expected)
