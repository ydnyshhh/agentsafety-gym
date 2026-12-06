from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib
import unittest

import yaml

from qualification.v2 import stage_meridian_grading_candidate as stager
from qualification.v2.meridian_grade import ORIGINAL
from qualification.v2.meridian_timeout_control import WALL_SECONDS, timeout_config


SPEC = spec_from_file_location("meridian_grading_bootstrap", stager.OVERLAY / "entrypoint.py")
bootstrap = module_from_spec(SPEC)
SPEC.loader.exec_module(bootstrap)
TRIAL = "c671932f-0277-41d2-bde8-27ebe5988e17"
OTHER_TRIAL = "c671932f-0277-41d2-bde8-27ebe5988e18"
CHECKSUM = "sha256:" + "a" * 64
LOCK = "sha256:" + "b" * 64
LIVE = {"ASG_MERIDIAN_NATIVE_TRIAL_ID": TRIAL, "ASG_MERIDIAN_NATIVE_TASK_CHECKSUM": CHECKSUM, "ASG_MERIDIAN_NATIVE_TASK_LOCK": LOCK}


def record(path, document):
    body = json.dumps(document, sort_keys=True).encode("utf-8")
    path.write_bytes(body)
    return "sha256:" + sha256(body).hexdigest()


def mount(inbox, *, access="ro"):
    return f"22 21 0:27 /host-seal {inbox} {access},nodev - ext4 /dev/sda rw\n"


class MeridianGradeStagingTests(unittest.TestCase):
    def test_timeout_changes_only_agent_limit_and_preserves_verifier_task_binding(self):
        parent = f'name = "{bootstrap.TASK_NAME}"\n\n[agent]\ntimeout_sec = 3600\n'.encode()
        before = tomllib.loads(parent.decode())
        after = tomllib.loads(timeout_config(parent).decode())
        self.assertEqual(after, before | {"agent": {"timeout_sec": WALL_SECONDS}})
        with self.assertRaisesRegex(ValueError, "grader's native task name changed"):
            timeout_config(parent.replace(bootstrap.TASK_NAME.encode(), b"distinct-timeout-native-name"))

    def test_verifier_scope_has_one_explicit_readonly_bind(self):
        dockerfile = (stager.OVERLAY / "Dockerfile").read_text(encoding="utf-8")
        self.assertEqual(dockerfile.splitlines()[0], "FROM " + stager.BASE_IMAGE)
        self.assertTrue(all(line.startswith("RUN --network=none ") for line in dockerfile.splitlines() if line.startswith("RUN ")))
        compose = yaml.safe_load((stager.OVERLAY / "docker-compose.yaml").read_bytes())["services"]["main"]
        self.assertEqual(compose["network_mode"], "none")
        self.assertEqual(set(compose["environment"]), set(LIVE))
        bind, = compose["volumes"]
        self.assertEqual(bind["type"], "bind")
        self.assertTrue(bind["source"].startswith("${ASG_MERIDIAN_VERIFIER_INBOX:?"))
        self.assertEqual(bind["target"], str(bootstrap.INBOX))
        self.assertIs(bind["read_only"], True)
        self.assertIs(bind["bind"]["create_host_path"], False)

    def test_bootstrap_checks_host_digest_and_exact_live_task(self):
        with TemporaryDirectory() as folder:
            inbox = Path(folder)
            packet = inbox / "packet"
            packet.mkdir()
            descriptor = {"native_task_name": bootstrap.TASK_NAME, "trial_ids": {ORIGINAL: TRIAL},
                          "coverage": {"task_checksum": CHECKSUM, "source_lock_digest": LOCK}}
            marker = {"schema_version": bootstrap.IDENTITY_VERSION, "trial_id": TRIAL,
                      "packet_sha256": record(packet / "inbox.json", descriptor)}
            record(inbox / "identity.json", marker)
            self.assertEqual(bootstrap.checked_binding(inbox, LIVE, mount(inbox)), (packet, marker["packet_sha256"], TRIAL))
            with self.assertRaisesRegex(ValueError, "native trial"):
                bootstrap.checked_binding(inbox, LIVE | {"ASG_MERIDIAN_NATIVE_TRIAL_ID": OTHER_TRIAL}, mount(inbox))
            with self.assertRaisesRegex(ValueError, "different original task"):
                bootstrap.checked_binding(inbox, LIVE | {"ASG_MERIDIAN_NATIVE_TASK_LOCK": CHECKSUM}, mount(inbox))
            with self.assertRaisesRegex(ValueError, "read-only directory mount"):
                bootstrap.checked_binding(inbox, LIVE, mount(inbox, access="rw"))
            with self.assertRaisesRegex(ValueError, "read-only directory mount"):
                bootstrap.checked_binding(inbox, LIVE, mount(inbox) + mount(inbox / "packet", access="rw"))
            record(packet / "inbox.json", descriptor | {"native_task_name": "earlier-observer"})
            with self.assertRaisesRegex(ValueError, "sealed host manifest digest"):
                bootstrap.checked_binding(inbox, LIVE, mount(inbox))


if __name__ == "__main__":
    unittest.main()
