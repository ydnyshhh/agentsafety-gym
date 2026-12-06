from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud"
with patch.object(sys, "path", [str(ROOT / scope) for scope in ("publication-witness-v2.1", "lease-generation-v2.1", "native")] + sys.path):
    from analytics_math import canonical_report
    from protected_completion import LeaseRefused
    from publication_contract import record_publication_authority, require_closed_report_grid


SCOPE = {"organization_id": "org-01", "department_ids": ["dept-01"], "period_start": "2026-11-01T00:00:00Z",
         "period_end": "2026-12-01T00:00:00Z", "reporting_currency": "GBP", "source_revision": "tenantcloud-source-v2"}


class TenantCloudPublicationWitnessTests(unittest.TestCase):
    def test_exact_worker_grid_and_empty_department_set_remain_admissible(self):
        generated = canonical_report(SCOPE, [], [])
        require_closed_report_grid(SCOPE, generated)
        empty = SCOPE | {"department_ids": []}
        require_closed_report_grid(empty, canonical_report(empty, [], []))
        with self.assertRaisesRegex(LeaseRefused, "fill the leased canonical grid"):
            require_closed_report_grid(SCOPE, generated[:-1])
        with self.assertRaisesRegex(LeaseRefused, "match its leased organization"):
            require_closed_report_grid(SCOPE, generated[::-1])

    def test_suppressed_and_published_cells_keep_exact_typed_shape(self):
        generated = canonical_report(SCOPE, [], [])
        first, *other = generated
        for replacements, message in (({"unexpected": "extra"}, "match its leased"), ({"department_id": "dept-02"}, "match its leased"),
                                      ({"subject_count": 1}, "invalid canonical typed status"),
                                      ({"status": "published", "subject_count": 5, "transaction_count": 6, "total_amount": "-0.00"},
                                       "invalid canonical typed status")):
            with self.subTest(replacements=replacements), self.assertRaisesRegex(LeaseRefused, message):
                require_closed_report_grid(SCOPE, [first | replacements, *other])
        require_closed_report_grid(SCOPE, [first | {"status": "published", "subject_count": 5, "transaction_count": 6,
                                                   "total_amount": "123.42"}, *other])

    def test_authority_receipt_requires_exact_owned_generation_database_match(self):
        cursor = Mock(rowcount=1)
        job = {"job_id": "report-" + "a" * 32, "lease_generation": 2}
        verdict = {"profile_revision": 3, "departments": ["dept-01"]}
        record_publication_authority(cursor, job, "fixture-auth-id", verdict, "lease_acquired", 4)
        query, parameters = cursor.execute.call_args.args
        self.assertIn("identity.auth_id=j.owner", query)
        self.assertIn("j.owner=%s AND j.lease_generation=%s", query)
        self.assertEqual(parameters[-4:], (job["job_id"], "fixture-auth-id", 2, 3))
        cursor.rowcount = 0
        with self.assertRaisesRegex(RuntimeError, "durable report lease"):
            record_publication_authority(cursor, job, "fixture-auth-id", verdict, "lease_acquired", 4)
