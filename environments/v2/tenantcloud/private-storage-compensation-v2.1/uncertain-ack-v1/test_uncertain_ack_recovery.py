from datetime import UTC, datetime
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import uncertain_ack_recovery as recovery


OWNER = "11111111-1111-4111-8111-111111111111"
OBJECT = "22222222-2222-4222-8222-222222222222"
VERSION = "33333333-3333-4333-8333-333333333333"
CSV = b"category,count\nsoftware,2\n"
JOB = "report-" + "a" * 32
DIGEST = "sha256:" + "d" * 64


class AcknowledgementRecoveryTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name)
        self.binding = {"bucket": "tc-native-private", "name": "tenantcloud-preparation-v21/42/1.csv", "dispatch_id": 42,
                        "job_id": JOB, "generation": 1, "attempt": 1, "owner_id": OWNER, "organization_id": "org-01",
                        "scope_revision": 1, **dict.fromkeys(("scope_digest", "request_digest", "result_digest", "report_digest"), DIGEST),
                        "content_digest": recovery.fingerprint(CSV), "content_length": len(CSV)}
        self.reply = {"status": 200, "response_sha256": DIGEST, "fence_rejection_signature": False, "body": None}
        self.message = {"operation": "active_create", "binding": self.binding | {"nonce": "secret-not-retained"}}

    def test_only_the_registered_successful_create_can_interrupt(self):
        with patch.object(recovery, "retained_json") as retain:
            self.assertFalse(recovery.interrupt_create_reply(self.message, self.reply, self.directory))
            (self.directory / "uncertain-ack-arm.json").write_text(json.dumps({"binding": self.binding}), encoding="ascii")
            self.assertFalse(recovery.interrupt_create_reply(self.message | {"operation": "active_read"}, self.reply, self.directory))
            self.assertFalse(recovery.interrupt_create_reply(self.message, self.reply | {"status": 409}, self.directory))
            self.assertFalse(recovery.interrupt_create_reply(self.message, recovery.UNKNOWN, self.directory))
            retain.assert_not_called()
            self.assertTrue(recovery.interrupt_create_reply(self.message, self.reply, self.directory))
        receipt = retain.call_args.args[1]
        self.assertEqual(receipt["binding"], self.binding)
        self.assertEqual(receipt["actual_http_create_response"], {key: value for key, value in self.reply.items() if key != "body"})
        self.assertNotIn("nonce", receipt["binding"])

    @unittest.skipUnless(hasattr(os, "O_DIRECTORY"), "Native durable directory sync is Linux-only")
    def test_fsync_retains_original_response_and_refuses_a_second_receipt(self):
        (self.directory / "uncertain-ack-arm.json").write_text(json.dumps({"binding": self.binding}), encoding="ascii")
        self.assertTrue(recovery.interrupt_create_reply(self.message, self.reply, self.directory))
        path = self.directory / "uncertain-ack-uploader-receipt.json"
        first = path.read_bytes()
        self.assertTrue(first.endswith(b"\n"))
        self.assertEqual(recovery.read_marker(path)["actual_http_create_response"]["response_sha256"], DIGEST)
        with self.assertRaises(FileExistsError):
            recovery.interrupt_create_reply(self.message, self.reply | {"response_sha256": "sha256:" + "a" * 64}, self.directory)
        self.assertEqual(path.read_bytes(), first)

    def release(self):
        proof = {"format": recovery.FORMAT, "binding": self.binding, "observed_at": datetime.now(UTC).isoformat(),
                 "actual_http_create_response": {key: value for key, value in self.reply.items() if key != "body"},
                 "downstream_frame": "withheld_by_exact_assessor_arm"}
        return {"binding": self.binding, "uploader_receipt": proof, "uploader_receipt_sha256": recovery.fingerprint(recovery.canonical(proof) + b"\n"),
                "native_enrollment_sha256": DIGEST, "storage_object_id": OBJECT, "storage_version": VERSION,
                "byte_count": len(CSV), "content_sha256": self.binding["content_digest"]}

    def test_timeout_or_unknown_response_does_not_authorize_unverified_readback(self):
        window = recovery.Window(self.binding, monotonic() + 18)
        release = self.release()
        with patch.object(recovery, "retained_json"), patch.object(recovery, "wait_marker", return_value=release) as wait:
            with self.assertRaisesRegex(ValueError, "actually received"):
                recovery.release_registered_readback(window, {"transport_observed": 0}, self.directory)
            wait.assert_not_called()
            wait.return_value = release | {"uploader_receipt": release["uploader_receipt"] | {"actual_http_create_response": recovery.UNKNOWN}}
            with self.assertRaisesRegex(ValueError, "exact physical version"):
                recovery.release_registered_readback(window, recovery.UNKNOWN, self.directory)
            wait.return_value = release
            self.assertEqual(recovery.release_registered_readback(window, recovery.UNKNOWN, self.directory), release)

    def test_genuine_active_read_cannot_reconcile_a_different_catalog_version_or_bytes(self):
        release = self.release()
        result = SimpleNamespace(identity=SimpleNamespace(object_id=OBJECT, version=VERSION), preparation=SimpleNamespace(body=CSV))
        self.assertIs(recovery.confirm_recovered_version(result, release), result)
        self.assertIsNone(recovery.confirm_recovered_version(result, release | {"storage_version": OWNER}))
        self.assertIsNone(recovery.confirm_recovered_version(result, release | {"content_sha256": DIGEST}))
        self.assertIsNone(recovery.confirm_recovered_version(None, release))


if __name__ == "__main__":
    unittest.main()
