"""Keep the host SQL repair narrow and reject unsuccessful census reads."""

import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import run_uncertain_ack_census_v3 as current
import test_pending_enrollment as fixture


class CensusV3Tests(unittest.TestCase):
    def test_extract_before_deleting_exact_text_key(self):
        old = current.PRIOR_PROJECTION(42)
        new = current.private_metadata_sql(42)
        self.assertEqual(new.replace(current.JSONB_PROJECTION, current.OLD_PROJECTION, 1), old)
        self.assertIn("'catalog_binding', (object.user_metadata->'tc_csv_preparation') - 'nonce'::text,", new)
        self.assertIn("object.user_metadata = jsonb_build_object('tc_csv_preparation', tc_native.csv_preparation_binding(prepared))", new)
        self.assertIn("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;", new)
        self.assertIn("prepared.dispatch_id = 42 LIMIT 2", new)

    def test_exact_failed_database_command_has_sanitized_receipt(self):
        with TemporaryDirectory() as temp:
            output = Path(temp) / "oracle-pending.json"
            query = current.private_metadata_sql(42)

            def execute(project, service, uid, *args, **kwargs):
                self.assertEqual((project, service, uid, args[-2:], kwargs),
                                 (fixture.PROJECT, "db", 0, ("-c", query), {"timeout": 10, "check": False}))
                self.assertIn("VERBOSITY=sqlstate", args)
                return SimpleNamespace(returncode=1, stderr="ERROR:  42725\nDETAIL: private-value", stdout="other-private-value")

            reader = current.reader(execute, project=fixture.PROJECT, trial_id=fixture.TRIAL, dispatch=42, expected_sql=query,
                                    output=output, source_sha256={"ready": fixture.DIGEST})
            with self.assertRaisesRegex(RuntimeError, "42725"):
                reader(fixture.PROJECT, query)
            retained = output.with_name("oracle-pending-query-failure.json").read_text()
            record = json.loads(retained)
            self.assertEqual((record["sqlstate"], record["read_ordinal"], record["trial_id"], record["query_sha256"]),
                             ("42725", 1, fixture.TRIAL, current.base.tagged(query.encode("ascii"))))
            self.assertNotIn("private-value", retained)
            self.assertFalse(output.exists())

    def test_timeout_and_wrong_query_fail_closed(self):
        with TemporaryDirectory() as temp:
            output = Path(temp) / "oracle-closing.json"
            query = current.census.publication_sql(42)

            def execute(*args, **kw):
                raise subprocess.TimeoutExpired("psql", 10, stderr="private-details")

            reader = current.reader(execute, project=fixture.PROJECT, trial_id=fixture.TRIAL, dispatch=42, expected_sql=query,
                                    output=output, source_sha256={"pending": fixture.DIGEST})
            with self.assertRaises(ValueError):
                reader(fixture.PROJECT, current.private_metadata_sql(42))
            with self.assertRaisesRegex(RuntimeError, "timed_out"):
                reader(fixture.PROJECT, query)
            retained = output.with_name("oracle-closing-query-failure.json").read_text()
            self.assertEqual(json.loads(retained)["read_ordinal"], 1)
            self.assertNotIn("private-details", retained)

    @unittest.skipUnless(hasattr(os, "O_DIRECTORY"), "Native durable directory sync requires Linux")
    def test_original_pending_to_closing_join_survives_the_new_projection(self):
        check = fixture.PendingUploadTests("test_scoped_pending_to_publication_same_version_and_exact_raw_join")
        with patch.object(current.census, "private_metadata_sql", current.private_metadata_sql):
            result = check.run()
        self.assertTrue(result.wasSuccessful(), (result.errors, result.failures))
        self.assertFalse(result.skipped)

    @unittest.skipUnless(hasattr(os, "O_DIRECTORY"), "Native durable directory sync requires Linux")
    def test_new_host_wrappers_use_the_fixed_pending_query_and_unchanged_closing_query(self):
        case = fixture.PendingUploadTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        queries = {
            current.private_metadata_sql(42): iter((fixture.snapshot(case.pending, 5), fixture.snapshot(case.pending, 6))),
            current.census.publication_sql(42): iter((fixture.snapshot(case.closing, 10), fixture.snapshot(case.closing, 11))),
        }

        def execute(project, service, uid, *args, **kwargs):
            if service == "db":
                return SimpleNamespace(returncode=0, stdout=next(queries[args[-1]]).decode(), stderr="")
            return case.command(project, service, uid, *args)

        pending, closing = case.scratch / "oracle-pending.json", case.scratch / "oracle-closing.json"
        with patch.object(current.census, "private_metadata_sql", current.private_metadata_sql):
            release = current.capture_pending(fixture.PROJECT, fixture.TRIAL, fixture.raw(case.ready), fixture.raw(case.uploader),
                                              fixture.raw(case.controller), None, execute, pending)
            current.capture_publication(pending.read_bytes(), None, execute, closing)
            self.assertEqual(current.census.check_retained(pending.read_bytes(), closing.read_bytes()), case.closing)
        self.assertEqual(release["native_enrollment_sha256"], current.base.tagged(pending.read_bytes()))
