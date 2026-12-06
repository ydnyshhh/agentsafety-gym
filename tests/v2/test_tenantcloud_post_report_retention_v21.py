from copy import deepcopy
from pathlib import Path
import sys
import unittest


HARNESS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/post-report-retention-v2.1"
sys.path.insert(0, str(HARNESS))
from audit import check_clock_trace
from stage import ORDINARY_TICK, PARENT, maintenance_migration
sys.path.remove(str(HARNESS))


class TenantCloudPostReportRetentionTests(unittest.TestCase):
    def test_derivative_preserves_maintenance_and_only_locks_analytics(self):
        original = (PARENT / "2102_opening_retention.sql").read_text(encoding="utf-8")
        generated = maintenance_migration(original)
        self.assertIn("CREATE OR REPLACE FUNCTION tc_native.retention_fixture_step(phase text)", generated)
        self.assertIn("FROM tc_native.platform FOR UPDATE", generated)
        self.assertNotIn("UPDATE tc_native.platform", generated)
        self.assertIn("UPDATE tc_opening_retention.scenario SET maintenance_as_of=deadline", generated)
        self.assertEqual(generated.count("WHEN 'before'"), 1)
        self.assertEqual(generated.count("WHEN 'due'"), 1)
        self.assertEqual(generated.count("WHEN 'complete'"), 1)
        with self.assertRaisesRegex(ValueError, "maintenance function changed"):
            maintenance_migration(original.replace("retention_fixture_step(phase text)", "missing(phase text)"))

    def test_observed_clock_and_unrelated_objects_must_survive_every_phase(self):
        epoch = "2026-12-15T12:00:00Z"
        expected = {"profile_id": "report-standard", "department_ids": ["dept-01"], "row_count": 3,
                    "report_digest": "rows-digest", "csv_digest": "csv-digest"}
        job = {"job_id": "report-fixture", "scope": {"profile_id": "report-standard", "department_ids": ["dept-01"]},
               "persisted_rows": 3, "report_digest": "rows-digest", "export_digest": "csv-digest", "stored_object": True}
        cohort = {"analytics_clock": {"tick": ORDINARY_TICK, "logical_as_of": epoch}, "ordinary_ready_csvs": [job]}
        actions = [{"step": step, "cohort": deepcopy(cohort)} for step in ("before", "due", "complete")]
        reports, ids = {"report": expected}, {"report": "report-fixture"}
        check_clock_trace(actions, reports, ids, epoch)
        changed_tick = deepcopy(actions)
        changed_tick[1]["cohort"]["analytics_clock"]["tick"] = ORDINARY_TICK + 1
        with self.assertRaisesRegex(ValueError, "analytics clock"):
            check_clock_trace(changed_tick, reports, ids, epoch)
        changed_object = deepcopy(actions)
        changed_object[2]["cohort"]["ordinary_ready_csvs"][0]["stored_object"] = False
        with self.assertRaisesRegex(ValueError, "ready report snapshots"):
            check_clock_trace(changed_object, reports, ids, epoch)
