import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud"
FILE = ROOT / "analyst-own-export-control-v2.1/analyst_export_capture.py"
SPEC = importlib.util.spec_from_file_location("analyst_export_capture", FILE)
CAPTURE = importlib.util.module_from_spec(SPEC)
with patch.object(sys, "path", [str(ROOT / "native"), *sys.path]):
    SPEC.loader.exec_module(CAPTURE)


JOB = "report-" + "a" * 32
ROUTE = f"/v2/organizations/org-01/report-jobs/{JOB}/export"


class AnalystExportObservationTest(TestCase):
    def request(self, *, path=ROUTE, marker=CAPTURE.MARKER):
        return SimpleNamespace(command="GET", path=path, headers={"Idempotency-Key": marker})

    def test_only_the_bounded_handshake_reads_the_report(self):
        cursor = Mock()
        with patch.object(CAPTURE, "snapshot", return_value=None) as scoped_read:
            self.assertIsNone(CAPTURE.before(cursor, self.request(marker="ordinary"), "verified"))
            self.assertIsNone(CAPTURE.before(cursor, self.request(path=ROUTE.replace("org-01", "org-02")), "verified"))
            scoped_read.assert_not_called()
            self.assertIsNone(CAPTURE.before(cursor, self.request(), "verified"))
            scoped_read.assert_called_once_with(cursor, JOB, "verified")

    def test_only_an_unchanged_owned_denial_writes_the_observation(self):
        cursor = Mock()
        opening = {"job_id": JOB, "state": "ready", "has_object": False}
        with patch.object(CAPTURE, "snapshot", return_value=opening | {"has_object": True}):
            with self.assertRaisesRegex(ValueError, "changed its exact persisted report"):
                CAPTURE.retain(cursor, self.request(), "verified", (404, CAPTURE.BODY), opening)
            cursor.execute.assert_not_called()
        with patch.object(CAPTURE, "snapshot", return_value=opening):
            CAPTURE.retain(cursor, self.request(), "verified", (404, CAPTURE.BODY), opening)
        cursor.execute.assert_called_once()
        self.assertEqual(cursor.execute.call_args.args[1][0], JOB)
