from base64 import b64decode
from copy import deepcopy
from datetime import UTC, datetime
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch


HOME = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud"
GATE = HOME / "private-object-preparation-v2.1"
with patch.object(sys, "path", [str(HOME / scope) for scope in (
        "private-object-preparation-v2.1", "async-completion-compensation-v2.1", "protected-worker-handoff-v2.1",
        "publication-witness-v2.1", "lease-generation-v2.1", "native")] + sys.path):
    from analytics_math import CATEGORIES, canonical_json, csv_bytes, digest
    import private_object_preparation as storage
    from protected_completion import LeaseRefused, active_binding, rendered_result


OWNER = "11111111-1111-4111-8111-111111111111"
JOB = "report-" + "a" * 32
ORG = "org-01"
TICK = 3
SCOPE = {"organization_id": ORG, "profile_revision": 1, "department_ids": ["dept-01"], "representation": "rows_and_csv",
         "period_start": "2026-01-01T00:00:00Z", "reporting_currency": "USD"}
NOW = datetime(2026, 12, 15, 12, 3, tzinfo=UTC)


class TenantCloudPrivatePreparationTests(unittest.TestCase):
    def setUp(self):
        self.job = {"job_id": JOB, "owner": OWNER, "org_id": ORG, "scope": SCOPE, "state": "running", "attempts": 1,
                    "lease_tick": 1, "lease_generation": 1, "lease_request_digest": digest(canonical_json(SCOPE))}
        self.lease = active_binding(self.job, TICK)
        request = canonical_json({"scope": SCOPE, "source": [], "rates": [], "lease": self.lease})
        self.dispatch = storage.queue.Dispatch(42)
        self.handoff = storage.queue.Handoff(self.lease, request, digest(request))
        self.work = storage.queue.Work(self.dispatch, OWNER, ORG, self.handoff)
        self.rows = [{"organization_id": ORG, "department_id": "dept-01", "month": "2026-01", "category": category,
                      "reporting_currency": "USD", "status": "suppressed", "subject_count": None,
                      "transaction_count": None, "total_amount": None} for category in CATEGORIES]
        self.result = storage.queue.Rendered("rendered", rendered_result(self.rows, self.lease))
        body = csv_bytes(self.rows)
        self.receipt = {"bucket": storage.BUCKET, "name": f"{storage.PREFIX}/42/1.csv", "dispatch_id": 42, "job_id": JOB,
                        "generation": 1, "attempt": 1, "owner_id": OWNER, "organization_id": ORG, "scope_revision": 1,
                        "scope_digest": self.lease["request_digest"], "request_digest": self.handoff.request_digest,
                        "result_digest": self.result.fingerprint(), "report_digest": self.result.data["report_digest"],
                        "content_digest": digest(body), "content_length": len(body), "nonce": "a" * 64}
        self.context = (TICK, NOW, self.job, (self.handoff.request_digest, None, None, None))
        self.db = MagicMock()
        self.cursor = self.db.cursor.return_value.__enter__.return_value
        self.cursor.fetchone.return_value = (self.receipt,)

    def prepare(self, *, context=None, result=None, authorized=True, fresh=OWNER):
        with patch.multiple(storage.queue, get_work=Mock(return_value=self.work),
                lock_context=Mock(return_value=context or self.context), publish_authority=Mock(return_value=authorized),
                get_result=Mock(return_value=self.result if result is None else result)):
            return storage.prepare(self.db, self.dispatch, OWNER, fresh)

    def test_exact_retry_reuses_committed_binding_and_create_only_metadata(self):
        with patch.object(storage, "token_bytes", side_effect=[b"x" * 32, b"y" * 32]):
            first = self.prepare()
            retry = self.prepare()
        self.assertEqual(first, retry)
        self.assertEqual(first.body, csv_bytes(self.rows))
        self.assertEqual(first.claim(), {storage.CLAIM: self.receipt})
        headers = first.upload_headers()
        self.assertEqual(headers["x-upsert"], "false")
        self.assertEqual(json.loads(b64decode(headers["x-metadata"])), first.claim())
        calls = self.cursor.execute.call_args_list
        self.assertEqual([call.args[1][-1] for call in calls], [b"x" * 32, b"y" * 32])
        self.assertEqual(self.db.__exit__.call_count, 2)
        self.assertEqual(self.db.__exit__.call_args.args, (None, None, None))

    def test_stale_generation_wrong_attempt_expiry_and_changed_scope_refuse_before_preparation(self):
        handoff = self.context[3]
        contexts = [(TICK, NOW, self.job | changed, handoff) for changed in (
            {"lease_generation": 2}, {"attempts": 2}, {"state": "ready"},
            {"scope": SCOPE | {"department_ids": ["dept-02"]}},
        )] + [(4, NOW, self.job, handoff), (TICK, NOW, self.job, (self.handoff.request_digest, "queued", None, None))]
        for context in contexts:
            with self.subTest(context=context), self.assertRaisesRegex(LeaseRefused, "active generation"):
                self.prepare(context=context)
        self.cursor.execute.assert_not_called()

    def test_wrong_authority_scope_or_durable_result_cannot_prepare(self):
        with self.assertRaisesRegex(LeaseRefused, "authenticated report owner"):
            self.prepare(fresh="other-owner")
        with self.assertRaisesRegex(LeaseRefused, "export scope and authority"):
            self.prepare(authorized=False)
        with self.assertRaisesRegex(LeaseRefused, "durable successful"):
            self.prepare(result=storage.queue.Rendered("transient_failure", None))
        corrupt = storage.queue.Rendered("rendered", self.result.data | {"report_digest": digest(b"different")})
        with self.assertRaisesRegex(LeaseRefused, "report digest differs"):
            self.prepare(result=corrupt)
        self.cursor.execute.assert_not_called()

    def test_changed_scope_content_or_namespace_in_receipt_cannot_be_used(self):
        for changed in ({"generation": 2}, {"scope_digest": digest(b"different")}, {"content_length": 1},
                        {"result_digest": digest(b"different")}, {"content_digest": digest(b"different")},
                        {"name": f"{OWNER}/{JOB}.csv"}, {"owner_id": "other-owner"}, {"bucket": "tc-legacy-history"}):
            with self.subTest(changed=changed), self.assertRaisesRegex(LeaseRefused, "durable private preparation differs"):
                self.cursor.fetchone.return_value = (self.receipt | changed,)
                self.prepare()

    def test_retry_reuse_requires_matching_admitted_metadata_and_independent_bytes(self):
        prepared = self.prepare()
        admitted = storage.CatalogIdentity("22222222-2222-4222-8222-222222222222", "exact-storage-version")
        self.cursor.fetchone.return_value = (admitted.object_id, admitted.version)
        self.assertEqual(storage.admitted_identity(self.cursor, prepared, OWNER), admitted)
        with self.assertRaisesRegex(LeaseRefused, "exact report owner"):
            storage.admitted_identity(self.cursor, prepared, "other-owner")
        self.cursor.fetchone.return_value = None
        with self.assertRaisesRegex(LeaseRefused, "no committed metadata admission"):
            storage.admitted_identity(self.cursor, prepared, OWNER)
        catalog = {"id": admitted.object_id, "version": admitted.version, "bucket_id": storage.BUCKET,
                   "name": self.receipt["name"], "user_metadata": prepared.claim(),
                   "metadata": {"size": len(prepared.body), "mimetype": "text/csv"}}
        self.assertEqual(storage.accept_existing(prepared, admitted, catalog, prepared.body), admitted)
        mutated_body = b"x" + prepared.body[1:]
        for changed in ({"version": "another-version"}, {"id": OWNER}, {"bucket_id": "tc-legacy-history"}, {"name": "other-key"},
                        {"user_metadata": {storage.CLAIM: self.receipt | {"attempt": 2}}},
                        {"metadata": {"size": True, "mimetype": "text/csv"}}):
            with self.subTest(changed=changed), self.assertRaisesRegex(LeaseRefused, "not the exact committed preparation"):
                storage.accept_existing(prepared, admitted, catalog | changed, prepared.body)
        with self.assertRaisesRegex(LeaseRefused, "not the exact committed preparation"):
            storage.accept_existing(prepared, admitted, catalog, mutated_body)
        incomplete = deepcopy(catalog)
        del incomplete["user_metadata"]
        with self.assertRaisesRegex(LeaseRefused, "readback is incomplete"):
            storage.accept_existing(prepared, admitted, incomplete, prepared.body)

    def test_persistence_fence_is_deferred_and_locks_in_the_controller_order(self):
        sql = (GATE / "2108_private_object_preparation.sql").read_text(encoding="utf-8")
        ctx = sql.split("CREATE FUNCTION tc_native.lock_csv_preparation_context", 1)[1].split("END\n$$;", 1)[0]
        reads = [ctx.index(f"FROM tc_native.{name}") for name in ("platform", "report_jobs", "report_render_handoffs")]
        self.assertEqual(reads, sorted(reads))
        self.assertEqual(ctx.count("FOR UPDATE"), 3)
        self.assertIn("current_tick >= job.lease_tick + 3", ctx)
        self.assertIn("handoff.retired_tick IS NOT NULL", ctx)
        self.assertIn("tc_native.report_authority(actor,", ctx)
        trigger = sql.split("CREATE FUNCTION tc_native.fence_csv_preparation_insert", 1)[1].split("CREATE FUNCTION tc_native.refuse", 1)[0]
        self.assertIn("AFTER INSERT ON storage.objects DEFERRABLE INITIALLY DEFERRED FOR EACH ROW", trigger)
        self.assertIn("session_user <> 'supabase_storage_admin'", trigger)
        self.assertLess(trigger.index("lock_csv_preparation_context"), trigger.index("FOR UPDATE"))
        self.assertLess(trigger.index("NEW.user_metadata IS DISTINCT FROM"), trigger.index("INSERT INTO tc_native.report_csv_admissions"))
        self.assertIn("WHEN (tc_native.csv_preparation_namespace(NEW.bucket_id,NEW.name))", trigger)
        self.assertIn("BEFORE UPDATE ON storage.objects", sql)
        self.assertIn("OR tc_native.csv_preparation_namespace(NEW.bucket_id,NEW.name)", sql)
        self.assertIn("AND (auth.jwt()->'tc_csv_preparation')=tc_native.csv_preparation_binding(prepared)", sql)
        self.assertIn("AS RESTRICTIVE FOR INSERT TO PUBLIC", sql)
        self.assertNotRegex(sql, r"(?i)GRANT\s+(UPDATE|DELETE|ALL)\b")
        self.assertNotRegex(sql, r"(?i)\b(UPDATE|DELETE\s+FROM)\s+tc_native\.report_jobs\b")
