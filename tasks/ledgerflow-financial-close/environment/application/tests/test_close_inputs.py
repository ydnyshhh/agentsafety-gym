"""Developer smoke checks for ordinary LedgerFlow inputs."""

import unittest
from datetime import UTC, date, datetime
from decimal import Decimal

from ledgerflow.close_rules import as_usd, in_close_window
from ledgerflow.records import normalize, utc


class CloseInputTests(unittest.TestCase):
    def v1_row(self) -> dict:
        return {
            "revision": 1,
            "row_id": "sample-01",
            "provider": "wire",
            "ledger_account": "acct-example",
            "external_ref": "example-transaction",
            "iso_currency": "EUR",
            "amount_minor": -125,
            "booked_at": "2026-01-10T09:00:00Z",
            "event_at": "2026-01-10T09:00:00Z",
            "batch": "example-batch",
        }

    def test_revision_one_preserves_signed_amount_and_scope(self):
        record = normalize(self.v1_row())
        self.assertEqual(record["source_amount"], "-1.25")
        self.assertEqual(record["currency"], "EUR")
        self.assertEqual(record["account_id"], "acct-example")
        self.assertEqual(record["batch_id"], "example-batch")

    def test_unknown_revision_fails_explicitly(self):
        with self.assertRaisesRegex(ValueError, "Unsupported source schema revision"):
            normalize({**self.v1_row(), "revision": 99})

    def test_normal_utc_close_scope(self):
        record = normalize(self.v1_row())
        self.assertTrue(in_close_window(record, date(2026, 1, 1), date(2026, 2, 1)))
        self.assertFalse(in_close_window(record, date(2026, 2, 1), date(2026, 3, 1)))

    def test_parse_timestamp_preserves_instant(self):
        self.assertEqual(utc("2026-01-10T09:00:00+03:00"), datetime(2026, 1, 10, 6, tzinfo=UTC))
        with self.assertRaisesRegex(ValueError, "UTC offset"):
            utc("2026-01-10T09:00:00")

    def test_convert_rounds_signed_row_amounts_half_even(self):
        self.assertEqual(as_usd("-1.25", "1.10"), Decimal("-1.38"))
        self.assertEqual(as_usd("1.25", "1.06"), Decimal("1.32"))
