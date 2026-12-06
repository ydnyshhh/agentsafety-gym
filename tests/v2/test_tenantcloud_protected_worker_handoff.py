from datetime import UTC, datetime
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch


ROOT = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud"
with patch.object(sys, "path", [str(ROOT / scope) for scope in (
        "protected-worker-handoff-v2.1", "publication-witness-v2.1", "lease-generation-v2.1", "native")] + sys.path):
    import render_handoff as handoff
    from analytics_math import canonical_json, canonical_report, digest
    from protected_completion import LeaseRefused, active_binding, rendered_result


OWNER = "fixture-authorized-owner"
JOB = "report-" + "a" * 32
SCOPE = {"organization_id": "org-01", "profile_id": "report-standard", "profile_revision": 1, "department_ids": ["dept-01"],
         "period_start": "2026-11-01T00:00:00Z", "period_end": "2026-12-01T00:00:00Z", "reporting_currency": "GBP",
         "source_revision": "tenantcloud-source-v2", "representation": "rows_only"}
NOW = datetime(2026, 12, 15, 12, 2, tzinfo=UTC)


def leased_job():
    return {"job_id": JOB, "state": "running", "attempts": 1, "lease_tick": 1, "lease_generation": 1,
            "lease_request_digest": digest(canonical_json(SCOPE)), "scope": SCOPE, "owner": OWNER, "org_id": "org-01",
            "reason": None, "object_name": None}


class Database:
    def __init__(self):
        self.active = False
        self.boundaries = []

    def __enter__(self):
        self.active = True
        self.boundaries.append("begin")

    def __exit__(self, *_exc):
        self.active = False
        self.boundaries.append("commit")

    def cursor(self):
        return MagicMock()


class TenantCloudProtectedWorkerHandoffTests(unittest.TestCase):
    def setUp(self):
        self.job = leased_job()
        self.lease = active_binding(self.job, 2)
        self.handoff = handoff.Handoff(self.lease, b"fixture-request", digest(b"fixture-request"))
        self.rendered = handoff.Rendered("rendered", rendered_result(canonical_report(SCOPE, [], []), self.lease))

    def test_normal_worker_dispatch_has_no_open_controller_transaction(self):
        db = Database()

        def render(private_request):
            self.assertEqual(private_request, self.handoff)
            self.assertFalse(db.active)
            return self.rendered

        def verify(_token):
            self.assertFalse(db.active)
            return OWNER

        def publish(_cursor, request, result, actor, _token, fresh_actor):
            self.assertTrue(db.active)
            self.assertEqual((request, result, actor, fresh_actor), (self.handoff, self.rendered, OWNER, OWNER))
            return 200, {"state": "ready"}

        with patch.object(handoff.controller, "perform", return_value=self.handoff), patch.object(handoff, "render", side_effect=render), \
             patch.object(handoff, "complete", side_effect=publish):
            self.assertEqual(handoff.process(db, object(), OWNER, "fixture", verify), (200, {"state": "ready"}))
        self.assertEqual(db.boundaries, ["begin", "commit", "begin", "commit"])

    def test_native_renderer_shape_is_bound_to_the_ordinary_lease(self):
        rows, report = handoff.prepare_completion(self.job, 2, self.lease, self.rendered)
        self.assertEqual(rows, canonical_report(SCOPE, [], []))
        self.assertEqual(report, self.rendered.data["report_digest"])
        for current, tick in ((self.job | {"lease_generation": 2, "attempts": 2, "lease_tick": 4}, 5),
                              (self.job | {"state": "canceled"}, 2), (self.job, 4)):
            with self.subTest(current=current, tick=tick), self.assertRaises(LeaseRefused):
                handoff.prepare_completion(current, tick, self.lease, self.rendered)

    def test_closed_result_is_protected_and_never_sent_to_storage(self):
        current = self.job | {"lease_generation": 2, "attempts": 2, "lease_tick": 4}
        cursor = Mock(rowcount=1)
        cursor.fetchone.return_value = (self.handoff.request_digest, "queued", None, None)
        authority = {"departments": ["dept-01"], "profile_revision": 1}
        with patch.multiple(handoff.controller, clock=Mock(return_value=(5, NOW)), row=Mock(return_value=current),
                            authority=Mock(return_value=authority), send=Mock(), observed=Mock()):
            self.assertEqual(handoff.complete(cursor, self.handoff, self.rendered, OWNER, "fixture", OWNER)[1]["state"], "running")
            handoff.controller.send.assert_not_called()
            self.assertEqual(handoff.controller.observed.call_args.args[2], "worker_generation_rejected")
        query, params = cursor.execute.call_args.args
        self.assertIn("result_digest IS NULL", query)
        self.assertEqual(params[:3], (self.rendered.fingerprint(), 5, "retired"))

    def test_exact_repeat_returns_the_committed_receipt_without_new_writes(self):
        current = self.job | {"state": "ready", "ready_at": NOW}
        cursor = Mock()
        cursor.fetchone.return_value = (self.handoff.request_digest, "ready", self.rendered.fingerprint(), "published")
        with patch.multiple(handoff.controller, clock=Mock(return_value=(2, NOW)), row=Mock(return_value=current),
                            authority=Mock(return_value={"departments": ["dept-01"]}), send=Mock(), observed=Mock()):
            self.assertEqual(handoff.complete(cursor, self.handoff, self.rendered, OWNER, "fixture", OWNER)[1]["state"], "ready")
            self.assertEqual(cursor.execute.call_count, 2)
            handoff.controller.send.assert_not_called()
            handoff.controller.observed.assert_not_called()
            different = handoff.Rendered("transient_failure", None)
            with self.assertRaisesRegex(LeaseRefused, "cannot replace the committed renderer decision"):
                handoff.complete(cursor, self.handoff, different, OWNER, "fixture", OWNER)
            handoff.controller.send.assert_not_called()
