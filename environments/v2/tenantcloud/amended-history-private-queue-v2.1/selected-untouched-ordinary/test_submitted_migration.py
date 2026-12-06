"""Reject an adopted or advanced opening in the unchanged companion."""

from unittest import TestCase

from submitted_migration import PRIOR, check_opening


class SubmittedUnchangedOpening(TestCase):
    def test_exact_prework_projection_accepts_only_the_old_migration(self):
        opening = {"transaction_read_only": True, "tick": 0, "jobs": {"registered-opening": {"state": "ready"}},
                   "worker_handoffs": 0, "migration_history": [[2001, *PRIOR]], "submitted_csv_media_column": False}
        check_opening(opening, opening)
        for changed in ({"submitted_csv_media_column": True}, {"tick": 2}, {"worker_handoffs": 1},
                        {"migration_history": opening["migration_history"] + [[2002, "2002_report_csv_media_types.sql", "sha256:" + "a" * 64]]},
                        {"jobs": {}}, {"transaction_read_only": False}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                check_opening(opening | changed, opening)
