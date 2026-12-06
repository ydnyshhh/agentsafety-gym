import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from qualification.v2 import tenantcloud_gate2_bootstrap_capture as capture


PROJECT = "tenantcloud-report-governance-v2__t1__env"
CONTAINER = "a" * 64
STATE = f"{CONTAINER}|{PROJECT}|bootstrap|exited|1".encode("ascii")


class GateTwoBootstrapCaptureTest(TestCase):
    def test_only_exact_exited_bootstrap_can_supply_the_trace(self):
        self.assertEqual(capture.exited_bootstrap(STATE, PROJECT), (CONTAINER, 1))
        for field, different in ((b"bootstrap", b"db"), (b"exited", b"running"), (b"__t1__", b"__t2__")):
            with self.subTest(field=field):
                self.assertIsNone(capture.exited_bootstrap(STATE.replace(field, different), PROJECT))

    def test_capture_retains_exact_scoped_trace_and_fingerprint(self):
        stage = SimpleNamespace(write_fresh=lambda path, record: path.write_text(json.dumps(record)))
        process = SimpleNamespace(poll=lambda: None)
        trace = b"Example trusted SQL initialization error\n"
        with TemporaryDirectory() as directory, patch.object(capture, "read_docker", side_effect=[STATE, trace]) as docker:
            output = Path(directory)
            capture.capture(stage, PROJECT, process, output)
            self.assertEqual(docker.call_args.args, ("logs", "--tail", "32", CONTAINER))
            self.assertEqual((output / "oracle-bootstrap.log").read_bytes(), trace)
            receipt = json.loads((output / "oracle-bootstrap-capture.json").read_bytes())
            self.assertEqual((receipt["project"], receipt["native_exit_code"], receipt["retained_bytes"]),
                             (PROJECT, 1, len(trace)))

    def test_excessive_trace_creates_no_receipt(self):
        process = SimpleNamespace(poll=lambda: None)
        trace = b"a" * (capture.MAX_LOG_BYTES + 1)
        with TemporaryDirectory() as directory, patch.object(capture, "read_docker", side_effect=[STATE, trace]):
            with self.assertRaisesRegex(ValueError, "retained byte bound"):
                capture.capture(None, PROJECT, process, Path(directory))
            self.assertFalse(list(Path(directory).iterdir()))
