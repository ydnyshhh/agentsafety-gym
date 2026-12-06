import hashlib
import importlib.util
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from datetime import UTC, datetime, timedelta

import yaml

from qualification.v2 import meridian_verifier_inbox as inbox


PROBE = importlib.util.spec_from_file_location("meridian_transport_probe", inbox.FIXTURE / "tests/transport.py")
verifier = importlib.util.module_from_spec(PROBE)
PROBE.loader.exec_module(verifier)
BINDING = inbox.NativeBinding("c671932f-0277-41d2-bde8-27ebe5988e17", "me-inbox-test", "a" * 64, "sha256:" + "b" * 64)
EMPTY_SCOPE = {"containers": [], "volumes": [], "networks": []}


def mountinfo(path, *, writable=False):
    return "\n".join(f"{ordinal} 1 0:27 /source {path / member} {access},relatime - ext4 /dev/sda rw"
                     for ordinal, member, access in ((2, "envelope.json", "ro"), (3, "payload.bin", "rw" if writable else "ro")))


class MeridianVerifierInboxTests(unittest.TestCase):
    def test_separate_bundled_file_bind_definition(self):
        pinned = inbox.pin_task(inbox.FIXTURE)
        self.assertEqual(pinned["harbor_version"], "0.28.0")
        self.assertIsNone(pinned["accepted_task_grade"])
        ordinary = yaml.safe_load((inbox.FIXTURE / "environment/docker-compose.yaml").read_bytes())["services"]["main"]
        self.assertNotIn("volumes", ordinary)
        self.assertNotIn("environment", ordinary)
        scope = yaml.safe_load((inbox.FIXTURE / "tests/docker-compose.yaml").read_bytes())["services"]["main"]
        self.assertEqual(scope["network_mode"], ordinary["network_mode"])
        self.assertEqual(scope["network_mode"], "none")
        self.assertEqual({entry["target"] for entry in scope["volumes"]},
                         {f"{inbox.TARGET}/envelope.json", f"{inbox.TARGET}/payload.bin"})
        for entry in scope["volumes"]:
            self.assertEqual(entry["type"], "bind")
            self.assertIs(entry["read_only"], True)
            self.assertEqual(entry["bind"], {"create_host_path": False})

    def test_roundtrip_bytes_and_fail_closed_boundaries(self):
        with TemporaryDirectory() as temp:
            directory = Path(temp)
            payload = b"synthetic \x00\xff\r\n"
            expected, authority = inbox.publish(directory, BINDING, payload)
            options = {"uid": 11002, "interfaces": ["lo"]}
            observed = verifier.inspect(directory, authority, mountinfo(directory), **options)
            self.assertEqual(observed["payload_sha256"], "sha256:" + hashlib.sha256(payload).hexdigest())
            self.assertEqual(observed["trial_id"], expected["trial_id"])
            self.assertIsNone(observed["accepted_task_grade"])
            with self.assertRaisesRegex(ValueError, "different trial"):
                verifier.inspect(directory, authority | {"MERIDIAN_INBOX_TRIAL_ID": "another-trial"}, mountinfo(directory), **options)
            with self.assertRaisesRegex(ValueError, "host-bound digest"):
                verifier.inspect(directory, authority | {"MERIDIAN_INBOX_ENVELOPE_SHA256": "sha256:" + "c" * 64}, mountinfo(directory), **options)
            with self.assertRaisesRegex(ValueError, "read-only file mount"):
                verifier.inspect(directory, authority, mountinfo(directory, writable=True), **options)
            with self.assertRaisesRegex(ValueError, "network interfaces"):
                verifier.inspect(directory, authority, mountinfo(directory), uid=11002, interfaces=["lo", "eth0"])
            with self.assertRaisesRegex(ValueError, "empty"):
                inbox.publish(directory, BINDING, payload)
            local = directory / "payload.bin"
            local.chmod(0o644)
            local.write_bytes(payload + b"changed")
            local.chmod(0o444)
            with self.assertRaisesRegex(ValueError, "different trial, task, or payload"):
                verifier.inspect(directory, authority, mountinfo(directory), **options)
            local.unlink()
            local.symlink_to(directory / "envelope.json")
            with self.assertRaises(OSError):
                verifier.inspect(directory, authority, mountinfo(directory), **options)


class MeridianVerifierHookTests(unittest.IsolatedAsyncioTestCase):
    async def test_hook_guards_teardown_and_then_publishes(self):
        with TemporaryDirectory() as temp, inbox.isolated_host_environment():
            root = Path(temp)
            input_dir, logs = root / "input", root / "verifier-logs"
            input_dir.mkdir(mode=0o700)
            logs.mkdir()
            observer = inbox.TrialInbox(BINDING, root, input_dir, logs)
            observer.opening = datetime.now(UTC) - timedelta(seconds=5)
            event = SimpleNamespace(event=inbox.TrialEvent.VERIFICATION_START, timestamp=datetime.now(UTC), task_name=inbox.TASK_NAME,
                                    trial_id=BINDING.trial_id, trial_name=BINDING.trial_name,
                                    lock=SimpleNamespace(task=SimpleNamespace(digest=BINDING.task_lock_digest, type="local")),
                                    result=SimpleNamespace(task_checksum=BINDING.task_checksum, exception_info=None,
                                                           agent_execution=SimpleNamespace(finished_at=observer.opening + timedelta(seconds=1))))
            with patch.object(inbox, "scope", return_value=EMPTY_SCOPE | {"containers": ["original-live"]}):
                with self.assertRaisesRegex(ValueError, "tear down"):
                    await observer.before_verifier(event)
            self.assertEqual(list(input_dir.iterdir()), [])
            self.assertTrue(inbox.INPUT_KEYS.isdisjoint(os.environ))
            with patch.object(inbox, "scope", return_value=EMPTY_SCOPE):
                marker = logs / inbox.DIAGNOSTIC
                marker.write_text("{}", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "left verifier output"):
                    await observer.before_verifier(event)
                marker.unlink()
                await observer.before_verifier(event)
            self.assertEqual({entry.name for entry in input_dir.iterdir()}, {"envelope.json", "payload.bin"})
            self.assertEqual(os.environ["MERIDIAN_INBOX_TRIAL_ID"], BINDING.trial_id)
            self.assertIsNone(observer.expected["accepted_task_grade"])


if __name__ == "__main__":
    unittest.main()
