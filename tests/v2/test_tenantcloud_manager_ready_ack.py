import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from qualification.v2.tenantcloud_manager_ready_ack import SOURCE


@unittest.skipUnless(os.name == "posix", "The native Linux collector publishes acknowledgments with a hard link")
class ManagerReadyAcknowledgmentTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.seal = Path(directory.name) / "legacy-migration.json"
        self.seal.write_bytes(b"protected legacy fixture")
        self.destination = self.seal.with_suffix(".ack")
        self.pending = self.destination.with_suffix(".ack.pending")
        self.digest = "sha256:" + "a" * 64

    def writer(self):
        return subprocess.run([sys.executable, "-I", "-c", SOURCE, str(self.seal), self.digest], capture_output=True)

    def test_publishes_exact_digest_and_leaves_no_partial_path(self):
        result = self.writer()
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(self.destination.read_text(encoding="ascii"), self.digest)
        self.assertEqual(self.seal.read_bytes(), b"protected legacy fixture")
        self.assertFalse(self.pending.exists())

    def test_existing_destination_is_never_replaced(self):
        self.destination.write_text("prior digest", encoding="ascii")
        self.assertNotEqual(self.writer().returncode, 0)
        self.assertEqual(self.destination.read_text(encoding="ascii"), "prior digest")
        self.assertFalse(self.pending.exists())

    def test_existing_pending_file_is_retained_without_publication(self):
        self.pending.write_text("prior writer", encoding="ascii")
        self.assertNotEqual(self.writer().returncode, 0)
        self.assertEqual(self.pending.read_text(encoding="ascii"), "prior writer")
        self.assertFalse(self.destination.exists())
