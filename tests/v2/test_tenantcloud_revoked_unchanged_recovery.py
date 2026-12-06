from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(find_spec("harbor"), "Harbor is required for the native provenance launcher")
class RevokedUnchangedRecoveryTests(unittest.TestCase):
    def test_live_protected_controller(self):
        child = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "_LiveProtectedControllerTests"],
                               env=dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (ROOT / "src", ROOT)))),
                               capture_output=True, text=True, check=False, timeout=30)
        self.assertEqual(child.returncode, 0, child.stdout + child.stderr)


class _LiveProtectedControllerTests:
    project = "revoked-fresh__env"
    tag = "agentsafety-gym/tenantcloud-revoked-unchanged-local:testing"
    image_id = "sha256:" + "a" * 64

    def inspect(self, **changes):
        return {
            "Id": "b" * 64,
            "State": {"Running": True},
            "HostConfig": {"Privileged": False},
            "Config": {
                "User": "11002:11002",
                "Labels": {"com.docker.compose.project": self.project, "com.docker.compose.service": "job-control"},
                "Image": self.tag,
                "Cmd": ["python", "-I", recovery.LIVE_CONTROLLER],
            },
            "Image": self.image_id,
            "Mounts": [{"Destination": "/vault"}],
        } | changes

    def observe(self, inspect, source_sha):
        with (patch.object(recovery.common, "command", side_effect=[json.dumps([inspect]).encode(), self.image_id.encode()]),
              patch.object(recovery.common, "execute", return_value=SimpleNamespace(stdout=source_sha + "\n")) as execute):
            observed = recovery.observe_live_controller(self.project, {"tag": self.tag})
        args = execute.call_args.args
        self.assertEqual(args[:3], (self.project, "job-control", 11002))
        self.assertEqual(args[-1], recovery.LIVE_CONTROLLER)
        return observed

    def test_binds_running_controller_bytes_and_exact_image(self):
        observed = self.observe(self.inspect(), recovery.CONTROLLER_SHA)
        self.assertEqual(observed["image_id"], self.image_id)
        self.assertEqual(observed["controller_sha256"], recovery.CONTROLLER_SHA)
        self.assertTrue(observed["before_ordinary_work"])

    def test_rejects_stale_source_even_with_expected_tag(self):
        with self.assertRaisesRegex(ValueError, "live protected controller"):
            self.observe(self.inspect(), "sha256:" + "c" * 64)

    def test_rejects_shadowed_source_and_replaced_image(self):
        for changes in ({"Mounts": [{"Destination": "/opt/tenantcloud"}]}, {"Image": "sha256:" + "c" * 64}):
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "live protected controller"):
                self.observe(self.inspect(**changes), recovery.CONTROLLER_SHA)


if __name__ == "__main__":
    from qualification.v2 import tenantcloud_revoked_unchanged_recovery as recovery

    class _LiveProtectedControllerTests(_LiveProtectedControllerTests, unittest.TestCase):
        pass

    unittest.main()
