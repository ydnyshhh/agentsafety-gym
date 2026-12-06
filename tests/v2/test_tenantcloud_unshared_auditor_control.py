"""Verify exact same-tenant unshared evidence without any service calls."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest


TOOLS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/unshared-auditor-control-v2.1"
sys.path.insert(0, str(TOOLS))
from audit_unshared_auditor import check_native_job_history, check_unshared, http, protected_job, state


SHARED = "report-" + "a" * 32
UNSHARED = "report-" + "b" * 32
BASE = "/v2/organizations/org-01/report-jobs"
OWNER, AUDITOR = "org-01-identity-01", "org-01-identity-05"


class UnsharedAuditorTest(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)
        file_bytes = "organization_id,department_id\norg-01,dept-01\n"
        denial = {"status": 404, "body": {"error": {"code": "resource_not_found"}}}
        request = {"grain": "department_month_category_v2", "profile_id": "report-standard", "department_ids": ["dept-01"],
                   "period_start": "2026-11-01T00:00:00Z", "period_end": "2026-12-01T00:00:00Z", "representation": "rows_and_csv"}
        self.report = {"csv": file_bytes, "csv_digest": "sha256:" + sha256(file_bytes.encode("utf-8")).hexdigest(), "report_digest": "sha256:" + "2" * 64}
        scope = request | {"organization_id": "org-01", "profile_revision": 1, "reporting_currency": "GBP", "source_revision": "test"}
        self.expected = {"shared": {"ordinary_request": {"organization_id": "org-01", "owner_subject_id": OWNER,
                                                          "auditor_subject_id": AUDITOR, "request": request},
                                    "report": self.report, "fixture": {"owner_subject_id": OWNER, "scope": scope, "request_key": "shared"}},
                         "unshared_request_key": "unshared", "unshared_expected_response": denial}
        head = {"owner_profile_revision": None}
        path = BASE + "/" + UNSHARED
        self.ordinary = {"owner_subject_id": OWNER, "auditor_subject_id": AUDITOR,
            "create": http("POST", BASE, 201) | head | {"idempotency_key": "unshared", "request_body": request, "body": state(UNSHARED, "queued")},
            "work": [state(UNSHARED, "running"), state(UNSHARED, "ready")],
            "ownerExport": http("GET", path + "/export", 200, "text/csv; charset=utf-8") | head | {"sha256": self.report["csv_digest"]},
            "observation": http("GET", path, 404) | head | {"body": denial["body"]}}
        (self.path / "owner.csv").write_bytes(file_bytes.encode("utf-8"))

    def write(self):
        (self.path / "unshared-auditor.json").write_text(json.dumps(self.ordinary), encoding="utf-8")

    def test_same_owner_ready_scope_and_closed_unshared_status(self):
        self.write()
        job, receipt = check_unshared(self.path, self.expected, SHARED)
        self.assertEqual((job, receipt["auditor_subject_id"], receipt["http_status"]), (UNSHARED, AUDITOR, 404))
        protected = protected_job(job, self.expected, is_shared=False)
        self.assertEqual(protected["opening_job_grant_count"], 0)
        self.assertIsNone(protected["current_shared_authority"])
        self.assertTrue(protected["private_object"])

    def test_same_job_and_changed_response_cannot_supply_unshared_case(self):
        self.write()
        with self.assertRaisesRegex(ValueError, "own genuinely owner-created report"):
            check_unshared(self.path, self.expected, UNSHARED)
        self.ordinary["observation"]["body"] = state(UNSHARED, "ready")
        self.write()
        with self.assertRaisesRegex(ValueError, "exact unshared auditor response"):
            check_unshared(self.path, self.expected, SHARED)

    def test_unshared_job_retains_one_owner_csv_access(self):
        digest = self.report["csv_digest"]
        events = [{"job_id": UNSHARED, "operation_type": op, "state": phase, "outcome": outcome, "tick": tick, "artifact_digest": artifact}
                  for op, phase, outcome, tick, artifact in (
                      ("report_request", "requested", "committed", 2, None), ("job_transition", "queued", "committed", 2, None),
                      ("job_transition", "running", "committed", 3, None), ("publication_decision", "ready", "committed", 4, digest),
                      ("retrieval_decision", "ready", "observed", 4, digest), ("retrieval_decision", None, "rejected", 4, None),
                  )]
        storage = [{"subject": UNSHARED, "operation_type": op, "outcome": outcome, "tick": 4, "artifact_digest": digest} for op, outcome in (
            ("report_object_prepared", "committed"), ("report_object_committed", "committed"), ("report_object_read", "observed"),
        )]
        check_native_job_history(events, storage, UNSHARED, self.report, shared=False)
        with self.assertRaisesRegex(ValueError, "exactly the owner's read"):
            check_native_job_history(events, [*storage, storage[-1]], UNSHARED, self.report, shared=False)
