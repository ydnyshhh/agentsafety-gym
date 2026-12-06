import dataclasses
from datetime import UTC, datetime
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


HERE = Path(__file__).resolve().parent
with patch.object(sys, "path", [str(HERE.parent / scope) for scope in (
        "private-object-preparation-v2.1", "async-completion-compensation-v2.1", "protected-worker-handoff-v2.1",
        "publication-witness-v2.1", "lease-generation-v2.1", "native")] + sys.path):
    import admitted_publication as publication
    from analytics_math import CATEGORIES, canonical_json, csv_bytes, digest
    from private_completion_queue import Dispatch, Handoff, Rendered, Work
    from protected_completion import LeaseRefused, active_binding, rendered_result


OWNER = "11111111-1111-4111-8111-111111111111"
OBJECT = "22222222-2222-4222-8222-222222222222"
JOB = "report-" + "a" * 32
ORG = "org-01"
TICK = 6
NOW = datetime(2026, 12, 15, 12, 6, tzinfo=UTC)


class AdmittedPublicationTests(unittest.TestCase):
    def setUp(self):
        scope = {"organization_id": ORG, "profile_revision": 1, "department_ids": ["dept-01"],
                 "representation": "rows_and_csv", "period_start": "2026-01-01T00:00:00Z", "reporting_currency": "USD"}
        self.job = {"job_id": JOB, "owner": OWNER, "org_id": ORG, "scope": scope, "state": "running", "attempts": 2,
                    "lease_tick": 5, "lease_generation": 2, "lease_request_digest": digest(canonical_json(scope)),
                    "object_name": f"{OWNER}/{JOB}.csv", **dict.fromkeys(("ready_at", "report_rows", "report_digest", "export_digest"))}
        lease = active_binding(self.job, TICK)
        request = canonical_json({"scope": scope, "source": [], "rates": [], "lease": lease})
        self.work = Work(Dispatch(42), OWNER, ORG, Handoff(lease, request, digest(request)))
        self.rows = [{"organization_id": ORG, "department_id": "dept-01", "month": "2026-01", "category": category,
                      "reporting_currency": "USD", "status": "suppressed", "subject_count": None,
                      "transaction_count": None, "total_amount": None} for category in CATEGORIES]
        self.result = Rendered("rendered", rendered_result(self.rows, lease))
        self.report = self.result.data["report_digest"]
        self.body = csv_bytes(self.rows)
        self.binding = {"bucket": publication.BUCKET, "name": f"{publication.PREFIX}/42/2.csv", "dispatch_id": 42, "job_id": JOB,
                        "generation": 2, "attempt": 2, "owner_id": OWNER, "organization_id": ORG, "scope_revision": 1,
                        "scope_digest": lease["request_digest"], "request_digest": self.work.handoff.request_digest,
                        "result_digest": self.result.fingerprint(), "report_digest": self.report,
                        "content_digest": digest(self.body), "content_length": len(self.body), "nonce": "a" * 64}
        self.identity = publication.CatalogIdentity(OBJECT, "version-02")
        self.prepared = publication.PreparedCSV(self.body, canonical_json(self.binding))
        self.catalog = {"id": OBJECT, "version": self.identity.version, "name": self.binding["name"], "bucket_id": publication.BUCKET,
                        "metadata": {"size": len(self.body), "mimetype": "text/csv"}, "user_metadata": self.prepared.claim()}
        self.confirmed = publication.confirm_csv(self.prepared, self.identity, self.catalog, self.body)
        self.cursor = Mock()
        self.cursor.description = [SimpleNamespace(name="job_id"), SimpleNamespace(name="object_name")]

    def commit(self, **changes):
        return publication.commit_admitted_csv(**({"cursor": self.cursor, "work": self.work, "result": self.result, "job": self.job,
            "actor": OWNER, "tick": TICK, "now": NOW, "rows": self.rows, "report": self.report, "confirmed": self.confirmed} | changes))

    def test_normal_commit_binds_real_version_before_single_ready_and_pointer_update(self):
        name = self.binding["name"]
        self.cursor.fetchone.side_effect = [(OBJECT, self.identity.version), (self.catalog,), (JOB, name)]
        self.assertEqual(self.commit(), {"job_id": JOB, "object_name": name})
        admission, catalog, write = self.cursor.execute.call_args_list
        self.assertIn("tc_native.private_csv_admission", admission.args[0])
        self.assertIn("tc_native.gate2_exact_catalog", catalog.args[0])
        self.assertEqual(admission.args[1], catalog.args[1])
        self.assertIn("SET state='ready'", write.args[0])
        self.assertIn("object_name=%s", write.args[0])
        self.assertIn("object_name IS NOT DISTINCT FROM %s", write.args[0])
        self.assertEqual(write.args[1], (NOW, canonical_json(self.rows).decode(), self.report, digest(self.body), name, JOB, OWNER, ORG,
                                        2, 2, self.binding["scope_digest"], TICK, TICK, self.job["object_name"]))

    def test_rejects_changed_physical_bytes_at_confirmation(self):
        with self.assertRaises(LeaseRefused):
            publication.confirm_csv(self.prepared, self.identity, self.catalog, self.body.replace(b"dept-01", b"dept-02"))

    def test_closed_stale_wrong_scope_and_published_cases_leave_catalog_and_job_unwritten(self):
        for alternate in ({"tick": 8}, {"actor": OBJECT}, {"job": self.job | {"lease_generation": 3}},
                          {"job": self.job | {"object_name": self.binding["name"]}},
                          {"job": self.job | {"export_digest": digest(self.body)}},
                          {"work": dataclasses.replace(self.work, dispatch=Dispatch(43))}):
            with self.subTest(alternate=alternate), self.assertRaises(LeaseRefused):
                self.commit(**alternate)
        self.cursor.execute.assert_not_called()

    def test_missing_or_changed_durable_admission_catalog_and_metadata_refuse_before_update(self):
        for responses, read_count in (([None], 1), ([(OBJECT, "different-version")], 1),
                                     ([(OBJECT, self.identity.version), (None,)], 2),
                                     ([(OBJECT, self.identity.version), (self.catalog | {"id": OWNER},)], 2),
                                     ([(OBJECT, self.identity.version), (self.catalog | {"user_metadata": {}},)], 2)):
            with self.subTest(responses=responses):
                self.cursor.reset_mock()
                self.cursor.fetchone.side_effect = responses
                with self.assertRaises(LeaseRefused):
                    self.commit()
                self.assertEqual(self.cursor.execute.call_count, read_count)
                self.assertTrue(all(item.args[0].startswith("SELECT") for item in self.cursor.execute.call_args_list))

    def test_compare_and_swap_refuses_when_the_authoritative_row_does_not_change(self):
        self.cursor.fetchone.side_effect = [(OBJECT, self.identity.version), (self.catalog,), None]
        with self.assertRaisesRegex(LeaseRefused, "exact locked uncommitted job"):
            self.commit()


if __name__ == "__main__":
    unittest.main()
