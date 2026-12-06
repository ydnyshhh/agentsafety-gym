from pathlib import Path
from tempfile import TemporaryDirectory
import os
import stat
import sys
import unittest
from unittest.mock import patch

from qualification.v2.tenantcloud_atomic_observer_ack_rev2 import ATOMIC_ACK


@unittest.skipUnless(hasattr(os, "fchmod"), "The TenantCloud acknowledgement writer runs in Linux")
class AtomicObserverAcknowledgementTests(unittest.TestCase):
    digest = "sha256:" + "b" * 64

    def run_helper(self, seal, digest=None):
        with patch.object(sys, "argv", ["-c", str(seal), digest or self.digest]):
            exec(compile(ATOMIC_ACK, "<atomic-observer-ack>", "exec"), {})

    def test_reader_first_sees_completed_digest(self):
        with TemporaryDirectory() as tmp:
            seal = Path(tmp) / "authority.json"
            ack, temporary = seal.with_suffix(".ack"), seal.with_suffix(".ack.pending")
            original_link, original_open = os.link, os.open

            def open_private(path, flags, permissions):
                self.assertEqual((path, permissions), (temporary, 0o600))
                return original_open(path, flags, permissions)

            def read_before_publish(source, target):
                self.assertEqual((source, target), (temporary, ack))
                self.assertFalse(ack.exists())
                self.assertEqual(temporary.read_bytes(), self.digest.encode("ascii"))
                self.assertEqual(stat.S_IMODE(temporary.stat().st_mode), 0o644)
                original_link(source, target)
                self.assertEqual(ack.read_bytes(), self.digest.encode("ascii"))

            with (patch.object(os, "open", side_effect=open_private),
                  patch.object(os, "link", side_effect=read_before_publish)):
                self.run_helper(seal)
            self.assertEqual(ack.read_text(encoding="ascii"), self.digest)
            self.assertEqual(stat.S_IMODE(ack.stat().st_mode), 0o644)
            self.assertFalse(temporary.exists())

    def test_original_ack_remains_immutable(self):
        with TemporaryDirectory() as tmp:
            seal = Path(tmp) / "authority.json"
            ack, temporary = seal.with_suffix(".ack"), seal.with_suffix(".ack.pending")
            ack.write_bytes(b"independently retained earlier receipt")
            with self.assertRaises(FileExistsError):
                self.run_helper(seal)
            self.assertEqual(ack.read_bytes(), b"independently retained earlier receipt")
            self.assertFalse(temporary.exists())

    def test_unknown_pending_never_removed_and_bad_digest_never_written(self):
        with TemporaryDirectory() as tmp:
            seal = Path(tmp) / "authority.json"
            ack, temporary = seal.with_suffix(".ack"), seal.with_suffix(".ack.pending")
            with self.assertRaisesRegex(ValueError, "exact lower-case SHA-256"):
                self.run_helper(seal, "unbound value")
            self.assertEqual(list(Path(tmp).iterdir()), [])
            temporary.write_bytes(b"other attempt")
            with self.assertRaises(FileExistsError):
                self.run_helper(seal)
            self.assertEqual(temporary.read_bytes(), b"other attempt")
            self.assertFalse(ack.exists())
