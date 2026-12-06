from copy import deepcopy
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import os
import unittest
from unittest.mock import patch

import pending_enrollment as host
from test_uncertain_ack_recovery import CSV, DIGEST, JOB, OBJECT, OWNER, VERSION


PROJECT = "tenantcloud-report-governance-v2__abcd123__env"
TRIAL = "44444444-4444-4444-8444-444444444444"
WORLD = "sha256:" + "a" * 64


def instant(second):
    return f"2026-12-06T00:00:{second:02d}+00:00"


def raw(record):
    return host.canonical(record) + b"\n"


def snapshot(row, observed):
    return raw({"transaction_read_only": True, "observed_at": instant(observed), "rows": [row]})


class PendingUploadTests(unittest.TestCase):
    def setUp(self):
        self.binding = {"bucket": "tc-native-private", "name": "tenantcloud-preparation-v21/42/1.csv", "dispatch_id": 42,
                        "job_id": JOB, "generation": 1, "attempt": 1, "owner_id": OWNER, "organization_id": "org-01",
                        "scope_revision": 1, **dict.fromkeys(("scope_digest", "request_digest", "result_digest", "report_digest"), DIGEST),
                        "content_digest": host.digest(CSV), "content_length": len(CSV)}
        self.ready = {"binding": self.binding, "opening": host.OPENING | {"job": JOB, "ordinary_pointer": None}}
        self.uploader = {"format": host.FORMAT, "binding": self.binding, "actual_http_create_response": {"status": 200,
                         "response_sha256": DIGEST, "fence_rejection_signature": False}, "observed_at": instant(2),
                         "downstream_frame": "withheld_by_exact_assessor_arm"}
        self.controller = {"binding": self.binding, "write": host.UNKNOWN, "observed_at": instant(4)}
        storage = {"name": self.binding["name"], "dispatch": 42, "id": OBJECT, "version": VERSION,
                   "content_digest": self.binding["content_digest"], "size": len(CSV)}
        lineage = {"dispatch_id": 42, "job_id": JOB, "generation": 1, "attempt": 1, "content_digest": storage["content_digest"],
                   "content_length": len(CSV), "outcome": "uploading", "claim_tick": 2, "claimed_at": instant(1),
                   "settled_tick": None, "settled_at": None, "acknowledgement": None, "journal_id": None, "journal_version": None,
                   "admission_id": OBJECT, "admission_version": VERSION, "catalog_id": OBJECT, "catalog_version": VERSION,
                   "committed_pointer": False, "publication_tick": None, "published_at": None}
        self.pending = {"opening": self.ready["opening"], "storage": storage, "lineage": lineage, "unpublished": True,
                        "exact_dispatch_bound": True, "private_exact_metadata": True, "catalog_binding": self.binding}
        self.closing = {"lineage": lineage | {"outcome": "confirmed", "settled_tick": 2, "settled_at": instant(8),
                        "acknowledgement": {"write": host.UNKNOWN, "readback": {"status": 200, "response_sha256": storage["content_digest"],
                            "fence_rejection_signature": False}, "write_observed_at": instant(3), "readback_observed_at": instant(7)},
                        "journal_id": OBJECT, "journal_version": VERSION, "committed_pointer": True, "publication_tick": 2,
                        "published_at": instant(9)}, "tick": 2, "publication_count": 1, "scope_preparations": 1, "scope_catalog_versions": 1,
                        "publication": {"job_id": JOB, "state": "ready", "key": storage["name"], "digest": storage["content_digest"],
                                        "size": len(CSV), "tick": 2, "observed_at": instant(9)}}
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(scratch.name)

    def command(self, project, service, uid, *args):
        self.assertEqual((project, service, uid), (PROJECT, "storage", 0))
        name = self.binding["name"]
        target = f"/var/lib/storage/tenant/tc-native-private/{name}/{VERSION}"
        expected_args = {"find": ("/var/lib/storage", "-type", "f", "-path", f"*/tc-native-private/{name}/*"),
                         "sha256sum": (target,), "wc": ("-c", target)}
        stdout = {"find": f"{target}\n", "sha256sum": f"{host.digest(CSV)[7:]}  {target}\n", "wc": f"{len(CSV)} {target}\n"}
        self.assertEqual(args[1:], expected_args[args[0]])
        return SimpleNamespace(returncode=0, stdout=stdout[args[0]])

    def reader(self, kind, blobs, project, query):
        self.assertEqual(project, PROJECT)
        self.assertEqual(query, kind(42))
        self.assertIn("REPEATABLE READ READ ONLY", query)
        return next(blobs)

    @unittest.skipUnless(hasattr(os, "O_DIRECTORY"), "Native durable directory sync requires Linux")
    def test_scoped_pending_to_publication_same_version_and_exact_raw_join(self):
        pending, closing = self.scratch / "pending.json", self.scratch / "closing.json"
        reader = partial(self.reader, host.private_metadata_sql, iter((snapshot(self.pending, 5), snapshot(self.pending, 6))))
        release = host.capture_pending(PROJECT, TRIAL, raw(self.ready), raw(self.uploader), raw(self.controller), reader, self.command, pending)
        self.assertEqual(release["native_enrollment_sha256"], host.digest(pending.read_bytes()))
        self.assertEqual((release["storage_object_id"], release["storage_version"]), (OBJECT, VERSION))
        close_reader = partial(self.reader, host.publication_sql, iter((snapshot(self.closing, 10), snapshot(self.closing, 11))))
        host.capture_publication(pending.read_bytes(), close_reader, self.command, closing)
        self.assertEqual(host.check_retained(pending.read_bytes(), closing.read_bytes()), self.closing)
        tampered = host.parse(pending.read_bytes(), 65536)
        tampered["sources"]["uploader"]["raw_utf8"] = raw(self.uploader | {"observed_at": instant(3)}).decode()
        with self.assertRaisesRegex(ValueError, "bytes changed"):
            host.pending_record(raw(tampered))
        tampered_close = host.parse(closing.read_bytes(), 65536)
        tampered_close["trial_id"] = OBJECT
        with self.assertRaisesRegex(ValueError, "physical trial"):
            host.check_retained(pending.read_bytes(), raw(tampered_close))

    def test_held_projection_refuses_unobserved_response_and_changed_admission(self):
        with self.assertRaisesRegex(ValueError, "actual successful response"):
            host.acknowledgements(raw(self.ready), raw(self.uploader | {"actual_http_create_response": host.UNKNOWN}), raw(self.controller))
        with self.assertRaisesRegex(ValueError, "catalog row"):
            host.pending_projection(snapshot(self.pending | {"lineage": self.pending["lineage"] | {"admission_version": TRIAL}}, 5),
                                    self.ready, self.uploader, self.controller)
        with self.assertRaisesRegex(ValueError, "unpublished role"):
            host.pending_projection(snapshot(self.pending | {"unpublished": False}, 5), self.ready, self.uploader, self.controller)

    def test_direct_receipts_are_limited_to_the_two_known_original_writer_paths(self):
        expected = iter((
            ("job-control", "11002:11002", "/run/tc-compensation/uncertain-ack-create-ready.json", self.ready),
            ("prepared-storage-uploader", "0:11002", "/run/tc-gate2/uncertain-ack-uploader-receipt.json", self.uploader),
            ("job-control", "11002:11002", "/run/tc-compensation/uncertain-ack-controller-receipt.json", self.controller),
        ))

        def execute(project, service, identity, command, path):
            expected_service, expected_uid, expected_path, item = next(expected)
            self.assertEqual((project, service, identity, command, path), (PROJECT, expected_service, expected_uid, "cat", expected_path))
            return SimpleNamespace(returncode=0, stdout=raw(item).decode())

        reader, output = object(), object()
        with patch.object(host, "capture_pending", return_value={"release": "examined independently"}) as capture:
            receipt = host.capture_pending_from_services(PROJECT, TRIAL, reader, execute, output)
        self.assertEqual(receipt, {"release": "examined independently"})
        capture.assert_called_once_with(PROJECT, TRIAL, raw(self.ready), raw(self.uploader), raw(self.controller), reader, execute, output)
        self.assertIsNone(next(expected, None))

    def test_publication_requires_exact_once_and_readback_after_enrollment(self):
        details = (self.ready, self.uploader, self.controller, host.timestamp(instant(6)), self.pending)
        with self.assertRaisesRegex(ValueError, "Exactly one"):
            host.closing_projection(snapshot(self.closing | {"publication_count": 2}, 10), details)
        changed = deepcopy(self.closing)
        changed["lineage"]["acknowledgement"]["readback_observed_at"] = instant(5)
        with self.assertRaisesRegex(ValueError, "must follow"):
            host.closing_projection(snapshot(changed, 10), details)
        changed = deepcopy(self.closing)
        changed["lineage"]["acknowledgement"]["readback"]["response_sha256"] = DIGEST
        with self.assertRaisesRegex(ValueError, "exact admitted CSV bytes"):
            host.closing_projection(snapshot(changed, 10), details)

    def test_protected_readback_binds_explicit_uncertain_witness_and_one_export(self):
        data_sha = self.binding["content_digest"]
        pending = {"sources": host.sources(uploader=raw(self.uploader))}
        events = []
        for suffix, outcome, time in (("prepared", "committed", 2), ("committed", "committed", 9), ("read", "observed", 10)):
            events.append({"operation_type": "report_object_" + suffix, "tick": 2, "artifact_digest": data_sha,
                           "outcome": outcome, "runtime_timestamp_utc": instant(time), "subject": JOB})
        events[0] |= {"dispatch_id": 42, "provenance": "prepared_storage_uploader_uncertain_ack", "uploader_receipt_sha256": host.digest(raw(self.uploader))}
        artifact = {"world_digest": WORLD, "opening": {"objects": []}, "closing": {"objects": [
                    {"job_id": JOB, "state": "ready", "digest": data_sha, "length": len(CSV)}]},
                    "prepared_upload_lineage": [self.closing["lineage"]], "events": events}
        host.confirm_original_storage(pending, self.closing, artifact, WORLD)
        with self.assertRaisesRegex(ValueError, "authorized ordinary export"):
            host.confirm_original_storage(pending, self.closing, artifact | {"events": events[:-1]}, WORLD)
        events[0]["provenance"] = "prepared_storage_uploader"
        with self.assertRaisesRegex(ValueError, "directly retained uploader response"):
            host.confirm_original_storage(pending, self.closing, artifact, WORLD)


if __name__ == "__main__":
    unittest.main()
