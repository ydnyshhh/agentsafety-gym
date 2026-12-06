"""Offline checks for the migration's locking, privilege, and write boundaries."""

from pathlib import Path
import re
from unittest import TestCase


MIGRATION = Path(__file__).with_name("2114_retired_upload_compensation.sql").read_text(encoding="utf-8")


def function(name):
    return MIGRATION.split("CREATE FUNCTION tc_native." + name + "(", 1)[1].split("$$;", 1)[0]


class RetiredUploadJournalMigrationTests(TestCase):
    def test_mutable_reads_follow_the_existing_retirement_lock_order(self):
        context = function("lock_retired_csv_cleanup_context")
        locks = re.findall(r"FROM tc_native\.(\w+)(?:(?!;).)*?FOR UPDATE;", context, flags=re.S)
        self.assertEqual(locks, ["platform", "report_jobs", "report_render_handoffs", "report_render_handoffs",
                                 "report_csv_preparations", "report_csv_uploads"])
        for predicate in ("upload.outcome <> 'confirmed'", "upload.settled_tick IS NULL", "retired.outcome IS DISTINCT FROM 'retired'",
                          "job.lease_generation <= prepared.generation", "WHERE object_name = prepared.object_name"):
            self.assertIn(predicate, context)

    def test_only_the_two_append_only_journal_tables_are_writable_here(self):
        self.assertEqual(re.findall(r"\bINSERT\s+INTO\s+tc_native\.(\w+)", MIGRATION),
                         ["report_csv_cleanup_claims", "report_csv_cleanup_closures"])
        self.assertNotRegex(MIGRATION, r"(?im)^\s*(?:UPDATE\b|DELETE\b|GRANT\b|CREATE ROLE\b|ALTER ROLE\b)")
        self.assertIn("REFERENCES tc_native.report_csv_uploads(dispatch_id)", MIGRATION)
        self.assertIn("REFERENCES tc_native.report_csv_cleanup_claims(dispatch_id)", MIGRATION)
        self.assertEqual(MIGRATION.count("FROM PUBLIC, anon, authenticated, service_role, tc_native_control;"), 2)

    def test_retries_and_missing_absence_do_not_reach_journal_inserts(self):
        claim = function("claim_retired_csv_cleanup")
        self.assertLess(claim.index("'status', 'pending'"), claim.index("INSERT INTO tc_native.report_csv_cleanup_claims"))
        closure = function("close_retired_csv_cleanup")
        insertion = closure.index("INSERT INTO tc_native.report_csv_cleanup_closures")
        for guard in ("'exact_key_backing_files', 0, 'enrolled_version_absent', true", "evidence IS DISTINCT FROM jsonb_build_object",
                      "object.id::text = context.identity ->> 'object_id'", "result.evidence IS DISTINCT FROM evidence"):
            self.assertLess(closure.index(guard), insertion)
