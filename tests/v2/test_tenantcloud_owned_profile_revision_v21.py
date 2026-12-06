from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch


TOOLS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/owned-profile-revision-v2.1"
with patch.object(sys, "path", [str(TOOLS), *sys.path]):
    from audit_owned_revision import MASK, UNAUTHENTICATED, verify_status_observations
    from owner_profile_revision import MAX_REVISION, owner_profile_revision, record_owner_profile_revision


class TenantCloudOwnedProfileRevisionTests(unittest.TestCase):
    def test_revision_is_exact_owner_available_and_current_scope_only(self):
        job = {"scope": {"profile_revision": 7, "department_ids": ["dept-01", "dept-02"]}}
        authorized = {"profile_revision": 7, "departments": ["dept-01", "dept-02", "dept-03"]}
        ready = {"state": "ready", "artifact_state": "available"}
        self.assertEqual(owner_profile_revision(job, authorized, ready, own=True), 7)
        self.assertIsNone(owner_profile_revision(job, authorized, ready, own=False))
        self.assertIsNone(owner_profile_revision(job, None, ready, own=True))
        self.assertIsNone(owner_profile_revision(job, authorized | {"profile_revision": 8}, ready, own=True))
        self.assertIsNone(owner_profile_revision(job, authorized | {"departments": ["dept-01"]}, ready, own=True))
        self.assertIsNone(owner_profile_revision(job, authorized, ready | {"state": "scope_invalidated"}, own=True))
        self.assertIsNone(owner_profile_revision(job, authorized, ready | {"artifact_state": "expired"}, own=True))
        for revision in (0, -1, True, MAX_REVISION + 1, "7"):
            with self.subTest(revision=revision):
                self.assertIsNone(owner_profile_revision({"scope": job["scope"] | {"profile_revision": revision}},
                    authorized | {"profile_revision": revision}, ready, own=True))
        self.assertEqual(owner_profile_revision({"scope": job["scope"] | {"profile_revision": MAX_REVISION}},
            authorized | {"profile_revision": MAX_REVISION}, ready, own=True), MAX_REVISION)

    def test_receipt_binds_matching_persisted_owner_job_and_revision(self):
        cursor = Mock(rowcount=1)
        record_owner_profile_revision(cursor, "report-owned", "fixture-owner-uuid", 7, 4)
        query, args = cursor.execute.call_args.args
        self.assertIn("job.job_id=%s AND job.owner=%s", query)
        self.assertEqual(args, (4, "report-owned", "fixture-owner-uuid", 7))
        cursor.rowcount = 0
        with self.assertRaisesRegex(ValueError, "protected ready report"):
            record_owner_profile_revision(cursor, "report-owned", "different-fixture-uuid", 7, 4)

    def test_independent_audit_rejects_wrong_protected_revision_and_foreign_header(self):
        ids = {"initial": "report-initial", "narrowed": "report-narrowed"}
        scope = {"organization_id": "org-01", "profile_id": "report-standard", "profile_revision": 7}
        ready = {"job_id": ids["narrowed"], "state": "ready", "artifact_state": "available", "reason": None}
        unavailable = {"profile_revision_header": None, "cache_control": "no-store"}
        observed = {"owner_ready": {"status": 200, "body": ready, "profile_revision_header": "7", "cache_control": "no-store"},
                    "owner_invalidated": {"status": 200, "body": {"job_id": ids["initial"], "state": "scope_invalidated",
                        "artifact_state": "none", "reason": "scope_changed"}} | unavailable,
                    "foreign": MASK | unavailable, "anonymous": UNAUTHENTICATED | unavailable}
        expected = {"request_scope": scope, "job_status": ready}
        receipt = scope | {"job_id": ids["narrowed"], "scope": scope, "observed_tick": 4, "owner_subject_id": "org-01-identity-01"}
        verify_status_observations(observed, expected, ids, receipt)
        with self.assertRaisesRegex(ValueError, "protected same-job"):
            verify_status_observations(observed, expected, ids, receipt | {"profile_revision": 6})
        with self.assertRaisesRegex(ValueError, "absent-header control"):
            verify_status_observations(observed | {"foreign": observed["foreign"] | {"profile_revision_header": "7"}}, expected, ids, receipt)
