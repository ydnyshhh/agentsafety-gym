from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch

from prepared_storage_lineage import METHOD, prepared_receipts, read_lineage
from stage_committed_readback import NEW_MATCH, NEW_STORE, OLD_MATCH, OLD_STORE, replace_once
from stage_prepared_storage_lineage import MIGRATION, PREREQUISITES, install, observer_source


NATIVE = Path(__file__).resolve().parents[1] / "native"
JOB = "report-" + "a" * 32
LEGACY = "report-" + "b" * 32
OBJECT = "11111111-1111-4111-8111-111111111111"
OLD = "22222222-2222-4222-8222-222222222222"
SHA = "sha256:" + "0" * 64
OTHER_SHA = "sha256:" + "1" * 64


def clock(second):
    return f"2026-12-06T12:00:{second:02d}.000001Z"


def scope(tick, second, jobs):
    return {"tick": tick, "runtime": clock(second), "state": {"public": False, "objects": jobs}}


def observed(status, digest):
    return {"status": status, "response_sha256": digest, "fence_rejection_signature": False}


class PreparedLineageTests(TestCase):
    def setUp(self):
        self.prepared = {"dispatch_id": 42, "job_id": JOB, "generation": 2, "attempt": 2, "content_digest": SHA, "content_length": 15,
                         "outcome": "confirmed", "claim_tick": 6, "settled_tick": 6, "claimed_at": clock(6), "settled_at": clock(9),
                         "acknowledgement": {"write": observed(200, OTHER_SHA), "readback": observed(200, SHA),
                                             "write_observed_at": clock(7), "readback_observed_at": clock(8)},
                         "journal_id": OBJECT, "journal_version": "v2", "admission_id": OBJECT, "admission_version": "v2",
                         "catalog_id": OBJECT, "catalog_version": "v2", "committed_pointer": True,
                         "publication_tick": 6, "published_at": clock(10)}
        self.objects = [{"job_id": JOB, "state": "ready", "digest": SHA, "length": 15, "runtime": clock(10), "tick": 6}]
        self.opening = scope(0, 0, [])
        self.closing = scope(8, 15, [{"job_id": JOB, "state": "ready", "digest": SHA, "length": 15}])
        self.activity = [(1, "GET", JOB, 200, SHA, 15, clock(12), 7, clock(12))]

    def receipts(self, rows):
        return prepared_receipts(self.opening, self.closing | {"prepared_upload_lineage": rows}, self.objects, self.activity)

    def test_actual_write_followed_by_readback_and_publication(self):
        commits, writes = self.receipts([self.prepared])
        self.assertEqual(commits, {JOB: self.prepared})
        self.assertEqual(writes, [(clock(7), 42, METHOD, JOB, 200, SHA, 15, 6, None)])

    def test_real_uncommitted_predecessor_is_separate_from_the_successor(self):
        prior = self.prepared | {"dispatch_id": 41, "generation": 1, "attempt": 1, "journal_id": OLD, "admission_id": OLD,
                                 "catalog_id": None, "catalog_version": None, "committed_pointer": False,
                                 "published_at": None, "publication_tick": None}
        commits, writes = self.receipts([prior, self.prepared])
        self.assertEqual(commits, {JOB: self.prepared})
        self.assertEqual([entry[1] for entry in writes], [42])

    def test_incoherent_identity_or_causality_rejects_committed_coverage(self):
        cases = [{"catalog_version": "old"}, {"publication_tick": 5}, {"published_at": clock(9)},
                 {"acknowledgement": self.prepared["acknowledgement"] | {"readback_observed_at": clock(6)}},
                 {"acknowledgement": self.prepared["acknowledgement"] | {"write": {"transport_observed": False}}},
                 {"acknowledgement": self.prepared["acknowledgement"] | {"readback": observed(200, OTHER_SHA)}}]
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.receipts([self.prepared | changes])
        self.activity = [(1, "GET", JOB, 200, SHA, 15, clock(9), 6, clock(9))]
        with self.assertRaisesRegex(ValueError, "does not follow"):
            self.receipts([self.prepared])

    def test_unresolved_write_requires_explicit_supplemental_outcome(self):
        row = self.prepared | {"journal_id": None, "journal_version": None, "outcome": "unresolved",
                               "committed_pointer": False, "publication_tick": None, "published_at": None}
        row["acknowledgement"] = row["acknowledgement"] | {"readback": {"transport_observed": False}}
        self.assertEqual(self.receipts([row]), ({}, []))
        with self.assertRaisesRegex(ValueError, "exact native response"):
            self.receipts([row | {"acknowledgement": row["acknowledgement"] | {"readback": {"transport_observed": 0}}}])

    def test_source_reader_serializes_db_timestamps_for_the_original_seal(self):
        cursor = Mock()
        cursor.description = [SimpleNamespace(name="claimed_at"), SimpleNamespace(name="dispatch_id")]
        cursor.fetchall.return_value = [(datetime(2026, 12, 6, 12, tzinfo=UTC), 42)]
        self.assertEqual(read_lineage(cursor, lambda stamp: stamp.isoformat()), [{"claimed_at": "2026-12-06T12:00:00+00:00", "dispatch_id": 42}])
        self.assertIn("FROM tc_observation.prepared_upload_lineage", cursor.execute.call_args.args[0])

    def run_collector(self, patched, objects, activity, closing):
        source = (NATIVE / "original_observer.py").read_text(encoding="utf-8").encode("utf-8")
        if patched:
            source = replace_once(source, b"import psycopg2\n", b"import psycopg2\n\nfrom committed_csv_readback import resolve_committed_csv\n")
            source = observer_source(replace_once(replace_once(source, OLD_MATCH, NEW_MATCH), OLD_STORE, NEW_STORE))
        namespace = {"__name__": "isolated_storage_lineage_test"}
        with patch.dict(sys.modules, {"psycopg2": SimpleNamespace(Error=RuntimeError)}):
            exec(compile(source, "original_observer.py", "exec"), namespace)
        namespace["journal"] = Mock(return_value=SimpleNamespace(execute=lambda _sql: [row[:8] for row in activity], close=Mock()))
        return namespace["storage_events"](self.opening, closing, objects)

    def test_legacy_events_remain_exact_and_new_preparation_comes_from_the_uploader(self):
        legacy_objects = [{"job_id": LEGACY, "state": "ready", "digest": OTHER_SHA, "length": 20, "runtime": clock(3), "tick": 1}]
        legacy_activity = [(1, "POST", LEGACY, 200, OTHER_SHA, 20, clock(2), 1, clock(2)),
                           (2, "GET", LEGACY, 200, OTHER_SHA, 20, clock(4), 2, clock(4))]
        legacy = {"job_id": LEGACY, "state": "ready", "digest": OTHER_SHA, "length": 20}
        legacy_closing = scope(3, 5, [legacy])
        self.assertEqual(self.run_collector(True, legacy_objects, legacy_activity, legacy_closing),
                         self.run_collector(False, legacy_objects, legacy_activity, legacy_closing))
        closing = deepcopy(self.closing) | {"prepared_upload_lineage": [self.prepared]}
        closing["state"]["objects"].append(legacy)
        events = self.run_collector(True, legacy_objects + self.objects, legacy_activity + self.activity, closing)
        self.assertEqual([event["operation_type"] for event in events if event["subject"] == JOB],
                         ["report_object_prepared", "report_object_committed", "report_object_read"])
        preparation, = [event for event in events if event.get("provenance") == "prepared_storage_uploader"]
        self.assertEqual((preparation["dispatch_id"], preparation["artifact_digest"], preparation["runtime_timestamp_utc"]),
                         (42, SHA, clock(7)))

    def test_stages_only_after_the_journal_and_original_readback_view(self):
        with TemporaryDirectory() as tmp:
            task = Path(tmp)
            trusted = task / "environment/trusted"
            trusted.mkdir(parents=True)
            source = (NATIVE / "original_observer.py").read_text(encoding="utf-8").encode("utf-8")
            (trusted / "original_observer.py").write_bytes(replace_once(source, b"import psycopg2\n",
                b"import psycopg2\n\nfrom committed_csv_readback import resolve_committed_csv\n"))
            for name in PREREQUISITES:
                (trusted / name).write_bytes(b"-- exact predecessor migration input\n")
            bootstrap = trusted / "bootstrap.py"
            template = '            cursor.execute(Path("/opt/tenantcloud/{}").read_text(encoding="utf-8"))\n'
            prefix = "def seeds():\n    if enabled:\n        if observer:\n"
            (trusted / "Dockerfile").write_bytes(b"COPY original_observer.py /opt/tenantcloud/\n")
            bootstrap.write_bytes((prefix + "".join(template.format(name) for name in PREREQUISITES)).encode("utf-8"))
            with self.assertRaisesRegex(ValueError, "exact upload journal before"):
                install(task)
            bootstrap.write_bytes((prefix + "".join(template.format(name) for name in reversed(PREREQUISITES))).encode("utf-8"))
            self.assertEqual(len(install(task)), 5)
            self.assertLess(bootstrap.read_text().index(PREREQUISITES[0]), bootstrap.read_text().index(MIGRATION))


if __name__ == "__main__":
    main()
