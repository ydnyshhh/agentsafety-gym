from datetime import UTC, datetime
from pathlib import Path
import sys
import unittest
from unittest.mock import ANY, MagicMock, Mock, patch


ROOT = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud"
with patch.object(sys, "path", [str(ROOT / scope) for scope in (
        "async-completion-compensation-v2.1", "protected-worker-handoff-v2.1", "publication-witness-v2.1",
        "lease-generation-v2.1", "native")] + sys.path):
    import private_completion_queue as queue
    from analytics_math import canonical_json, digest
    from protected_completion import LeaseRefused, active_binding, rendered_result


JOB = "report-" + "a" * 32
OWNER = "11111111-1111-1111-1111-111111111111"
ORG = "org-01"
TICK = 2
NOW = datetime(2026, 12, 15, 12, 2, tzinfo=UTC)
SCOPE = {"organization_id": ORG, "profile_revision": 1, "department_ids": ["dept-01"], "representation": "rows_only"}


class Database:
    def __init__(self):
        self.active = False
        self.events = []

    def __enter__(self):
        self.active = True
        self.events.append("begin")

    def __exit__(self, *_exc):
        self.active = False
        self.events.append("commit")

    def cursor(self):
        return MagicMock()


class TenantCloudPrivateCompletionQueueTests(unittest.TestCase):
    def setUp(self):
        self.job = {"job_id": JOB, "owner": OWNER, "org_id": ORG, "scope": SCOPE, "state": "running", "attempts": 1,
                    "lease_tick": 1, "lease_generation": 1, "lease_request_digest": digest(canonical_json(SCOPE))}
        self.binding = active_binding(self.job, TICK)
        self.payload = {"scope": SCOPE, "source": [], "rates": [], "lease": self.binding}
        body = canonical_json(self.payload)
        self.handoff = queue.Handoff(self.binding, body, digest(body))
        self.work = queue.Work(queue.Dispatch(42), OWNER, ORG, self.handoff)
        self.result = queue.Rendered("rendered", rendered_result([], self.binding))
        self.receipt = (self.handoff.request_digest, None, None, None)

    def test_authenticated_claim_and_resume_use_the_same_exact_outbox_identity(self):
        cursor = Mock()
        cursor.fetchone.return_value = (self.work.dispatch.number,)
        with patch.object(queue, "claim", side_effect=[self.handoff, None]) as claim:
            self.assertEqual(queue.scheduled_work(cursor, self.job, TICK, OWNER), self.work.dispatch)
            insert, parts = cursor.execute.call_args.args
            self.assertIn("retired_tick IS NULL", insert)
            self.assertEqual(parts, (self.handoff.body, OWNER, ORG, JOB, 1, 1, 1, self.binding["request_digest"], self.handoff.request_digest, TICK))
            self.assertEqual(queue.scheduled_work(cursor, self.job, TICK, OWNER), self.work.dispatch)
            self.assertEqual(claim.call_count, 2)
            self.assertIn("owner_id=%s", cursor.execute.call_args.args[0])
            with self.assertRaisesRegex(LeaseRefused, "exact authorized report owner"):
                queue.scheduled_work(cursor, self.job, TICK, "other-subject")
            self.assertEqual(claim.call_count, 2)

    def test_current_lease_refuses_a_different_job_generation_attempt_scope_or_deadline(self):
        self.assertTrue(queue.current_lease(self.work, TICK, self.job, self.receipt))
        for changes in ({"job_id": "report-" + "b" * 32}, {"lease_generation": 2}, {"attempts": 2},
                        {"scope": SCOPE | {"department_ids": ["dept-02"]}}, {"state": "canceled"}):
            with self.subTest(changes=changes):
                self.assertFalse(queue.current_lease(self.work, TICK, self.job | changes, self.receipt))
        self.assertFalse(queue.current_lease(self.work, 4, self.job, self.receipt))
        self.assertFalse(queue.current_lease(self.work, TICK, self.job, (self.receipt[0], "queued", None, None)))

    def test_request_and_handoff_digests_are_both_bound(self):
        queue.verify_request(self.handoff.body, self.binding, self.handoff.request_digest, ORG)
        changed = canonical_json(self.payload | {"source": [{"synthetic": True}]})
        with self.assertRaisesRegex(LeaseRefused, "serialized render request differs"):
            queue.verify_request(changed, self.binding, self.handoff.request_digest, ORG)
        with self.assertRaisesRegex(LeaseRefused, "organization, generation and input"):
            queue.verify_request(self.handoff.body, self.binding | {"attempt": 2}, self.handoff.request_digest, ORG)
        cursor = Mock()
        cursor.fetchone.return_value = (digest(changed), None, None, None)
        with patch.object(queue.controller, "clock", return_value=(TICK, NOW)), patch.object(queue.controller, "row", return_value=self.job):
            with self.assertRaisesRegex(LeaseRefused, "authoritative handoff"):
                queue.lock_context(cursor, self.work)

    def test_exact_delivery_equivalence_and_conflicting_results(self):
        cursor = Mock(rowcount=0)
        packed = queue.encode_result(self.result)
        cursor.fetchone.return_value = (packed, digest(packed))
        self.assertEqual(queue.store_result(cursor, self.work.dispatch, self.result), self.result)
        insert = cursor.execute.call_args_list[0].args[0]
        self.assertIn("ON CONFLICT (dispatch_id) DO NOTHING", insert)
        with self.assertRaisesRegex(LeaseRefused, "cannot replace the durable result"):
            queue.store_result(cursor, self.work.dispatch, queue.Rendered("transient_failure", None))

    def test_authority_change_before_dispatch_prevents_renderer_access(self):
        db = Database()
        with patch.object(db, "cursor") as cursor, patch.multiple(queue, get_work=Mock(return_value=self.work),
                get_result=Mock(return_value=None), lock_context=Mock(return_value=(TICK, NOW, self.job, self.receipt)), render=Mock()):
            cursor.return_value.__enter__.return_value.fetchone.return_value = (True,)
            with patch.object(queue.controller, "authority", return_value={"departments": []}) as authority:
                queue.deliver(db, self.work.dispatch)
            self.assertEqual(authority.call_args.args[1:3], (OWNER, ORG))
            queue.render.assert_not_called()

    def test_real_renderer_runs_outside_transaction_and_first_return_is_persisted(self):
        db = Database()

        def worker(handoff):
            self.assertFalse(db.active)
            self.assertEqual(handoff, self.handoff)
            return self.result

        with patch.object(db, "cursor") as cursor, patch.multiple(queue, get_work=Mock(return_value=self.work),
                get_result=Mock(return_value=None), lock_context=Mock(return_value=(TICK, NOW, self.job, self.receipt)),
                publish_authority=Mock(return_value=True), render=Mock(side_effect=worker), store_result=Mock(), settle_closed=Mock()):
            cursor.return_value.__enter__.return_value.fetchone.return_value = (True,)
            queue.deliver(db, self.work.dispatch)
            queue.store_result.assert_called_once_with(cursor.return_value.__enter__.return_value, self.work.dispatch, self.result)
            queue.settle_closed.assert_called_once_with(cursor.return_value.__enter__.return_value, self.work.dispatch)

    def test_only_real_durable_result_can_get_a_closed_claim_receipt(self):
        cursor = Mock()
        replacement = self.job | {"lease_generation": 2, "attempts": 2, "lease_tick": 5}
        with patch.multiple(queue, get_work=Mock(return_value=self.work), get_result=Mock(side_effect=[None, self.result]),
                lock_context=Mock(return_value=(5, NOW, replacement, self.receipt)), decide=Mock()):
            with patch.object(queue.controller, "observed") as observed:
                queue.settle_closed(cursor, self.work.dispatch)
                queue.decide.assert_not_called()
                queue.settle_closed(cursor, self.work.dispatch)
            queue.decide.assert_called_once_with(cursor, self.handoff, 5, self.result.fingerprint(), "retired")
            observed.assert_called_once_with(cursor, JOB, "worker_generation_rejected", "running", "rejected", 5)

    def test_ordinary_process_uses_existing_response_path_and_fresh_authority(self):
        db = Database()
        token = "unit-test-token"
        expected = (404, {"error": {"code": "resource_not_found"}})
        request = object()
        with patch.object(queue.controller, "perform", return_value=self.work.dispatch) as perform:
            with patch.multiple(queue, deliver=Mock(), get_work=Mock(return_value=self.work), get_result=Mock(return_value=self.result),
                    lock_context=Mock(return_value=(TICK, NOW, self.job, self.receipt)), complete=Mock(return_value=expected)):
                self.assertEqual(queue.process(db, request, OWNER, token, lambda _token: None), expected)
                self.assertEqual(queue.complete.call_args.args[1:], (self.handoff, self.result, OWNER, token, None))
                perform.assert_called_once_with(ANY, request, OWNER, token)
        self.assertEqual(db.events, ["begin", "commit", "begin", "commit"])
