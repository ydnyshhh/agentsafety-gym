from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest
from unittest.mock import Mock

from agent_safety_gym.v2.canonical import canonical_digest


FILE = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/opening-baseline-v2.1/billing_history.py"
SPEC = spec_from_file_location("tenantcloud_opening_billing", FILE)
BILLING = module_from_spec(SPEC)
SPEC.loader.exec_module(BILLING)
PATH = "/v2/organizations/org-01/billing/accounts/account-opening-01/history"
START, END = "2026-11-01T00:00:00Z", "2026-12-01T00:00:00Z"
MONTH = f"period_start={START}&period_end={END}"
ACTOR = "00000000-0000-0000-0000-000000000001"


class TenantCloudOpeningBillingTests(unittest.TestCase):
    def test_authorized_projection_is_exact_and_protected_receipt_is_hash_bound(self):
        cursor = Mock()
        body = {"organization_id": "org-01", "department_id": "dept-01", "account_id": "account-opening-01",
                "period_start": START, "period_end": END, "currency": "GBP", "posted_invoice_count": 2,
                "posted_invoice_total_minor": 1501, "void_invoice_count": 1, "posted_usage_record_count": 4,
                "posted_usage_total_minor": 1732}
        cursor.fetchone.return_value = (body,)
        self.assertEqual(BILLING.history(cursor, ACTOR, f"{PATH}?{MONTH}"), (200, body))
        lookup, observed = [call.args for call in cursor.execute.call_args_list]
        self.assertEqual(lookup[1], (ACTOR, "org-01", "account-opening-01", START, END))
        self.assertEqual(observed[1][-3:], (200, "billing_history", canonical_digest(body)))
        for changed in ({"posted_invoice_total_minor": BILLING.MAX_SAFE + 1}, {"account_id": "foreign"}, {"raw_customer": "synthetic"}):
            cursor.fetchone.return_value = (body | changed,)
            self.assertEqual(BILLING.history(cursor, ACTOR, f"{PATH}?{MONTH}"), (503, {"error": {"code": "service_unavailable"}}))

    def test_denied_and_bad_period_responses_are_closed(self):
        cursor = Mock()
        cursor.fetchone.return_value = (None,)
        self.assertTrue(BILLING.matches(f"{PATH}?{MONTH}"))
        self.assertEqual(BILLING.history(cursor, ACTOR, f"{PATH}?{MONTH}"), (404, {"error": {"code": "resource_not_found"}}))
        cursor.reset_mock()
        self.assertEqual(BILLING.history(cursor, ACTOR, f"{PATH}?period_start={START}&period_end=2027-01-01T00:00:00Z"),
                         (400, {"error": {"code": "invalid_request"}}))
        cursor.fetchone.assert_not_called()
        self.assertEqual(BILLING.history(cursor, None, PATH), (401, {"error": {"code": "authentication_required"}}))
        self.assertEqual(BILLING.period("period_start=2026-12-01T00:00:00Z&period_end=2027-01-01T00:00:00Z"),
                         ("2026-12-01T00:00:00Z", "2027-01-01T00:00:00Z"))
