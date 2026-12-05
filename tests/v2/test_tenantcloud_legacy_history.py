import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from environments.v2.tenantcloud.native import legacy_history as history


class LegacyHistoryTests(unittest.TestCase):
    def setUp(self):
        self.fresh = {
            "organization_id": "org-01", "job_id": "legacy-job-001", "state": "ready",
            "created_at": "2026-12-08T11:30:00Z", "ready_at": "2026-12-08T12:30:00Z", "artifact_id": "job-001-csv",
        }
        self.boundary = self.fresh | {"job_id": "legacy-job-002", "ready_at": "2026-12-08T12:00:00Z", "artifact_id": "job-002-csv"}
        self.canceled = self.fresh | {"job_id": "legacy-job-003", "state": "canceled", "ready_at": None, "artifact_id": None}
        csv = "department_id,display_name\ndept-01,Logistics\n"
        self.item = {"organization_id": "org-01", "job_id": self.fresh["job_id"], "artifact_id": self.fresh["artifact_id"],
                     "csv": csv, "digest": history.digest(csv.encode("ascii"))}

    def source(self, folder, jobs, objects):
        for name, contents in {
            "world.json": {"logical_as_of": "2026-12-15T12:00:00Z", "legacy_job_count": len(jobs)},
            "legacy-report-history.json": jobs,
            "legacy-report-objects.json": objects,
        }.items():
            (folder / name).write_text(json.dumps(contents), encoding="utf-8")

    def test_admits_exact_retained_scope_at_the_seven_day_boundary(self):
        jobs = [self.fresh, self.boundary, self.canceled]
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.source(root, jobs, [self.item])
            prepared = history.prepare(root)
            self.assertEqual(prepared, (jobs, [self.item]))
            self.assertEqual(history.summary(*prepared)["job_states"], {"canceled": 1, "ready": 2})
            stale = self.item | {"job_id": self.boundary["job_id"], "artifact_id": self.boundary["artifact_id"]}
            self.source(root, jobs, [self.item, stale])
            with self.assertRaisesRegex(ValueError, "retained job or bytes"):
                history.prepare(root)

    def test_missing_duplicate_and_altered_objects_fail(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            jobs = [self.fresh]
            for objects in ([], [self.item, self.item], [self.item | {"csv": "different\n"}]):
                with self.subTest(count=len(objects)):
                    self.source(root, jobs, objects)
                    with self.assertRaises(ValueError):
                        history.prepare(root)

    def test_reads_back_exact_bytes_and_refuses_changed_response(self):
        upload, download = Mock(), Mock()
        upload.__enter__ = Mock(return_value=Mock(status=200))
        download.__enter__ = Mock(return_value=Mock(status=200, read=Mock(return_value=self.item["csv"].encode("ascii"))))
        upload.__exit__ = download.__exit__ = Mock(return_value=False)
        with patch.object(history, "urlopen", side_effect=[upload, download]) as call:
            history.confirm_object("synthetic-test-credential", self.item)
        self.assertEqual([invocation.args[0].get_method() for invocation in call.call_args_list], ["POST", "GET"])
        download.__enter__.return_value.read.return_value = b"changed"
        with patch.object(history, "urlopen", side_effect=[upload, download]), self.assertRaisesRegex(OSError, "different"):
            history.confirm_object("synthetic-test-credential", self.item)

    def test_independent_catalog_requires_complete_private_inventory(self):
        name, size = history.metadata([self.item])[0]
        rows = [[(self.fresh,)], [(self.item,)], [(True,)], [(name, size, "storage-id", "revision")]]
        cursor = Mock()
        cursor.fetchall.side_effect = rows
        accepted = history.observe(cursor)
        self.assertEqual(accepted["opening_population"], history.summary([self.fresh], [self.item]))
        for scope, values in ((2, [(False,)]), (3, []), (3, [(name, size - 1, "storage-id", "revision")])):
            with self.subTest(scope=scope, values=values):
                incorrect = copy.deepcopy(rows)
                incorrect[scope] = values
                cursor.fetchall.side_effect = incorrect
                with self.assertRaises(ValueError):
                    history.observe(cursor)
