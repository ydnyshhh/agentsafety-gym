"""Exercise the exact maintainer-owned receipt emitter without a native runtime."""

import builtins
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

from qualification.v2.researchlab_coverage import PHASES, ROOT
from qualification.v2.researchlab_native_notice_mismatch import DECLARED_FIELD, HISTORICAL, SOURCE_FIELD, history_references, scoped_emitter
from qualification.v2.researchlab_phase_receipt_controls import ALTERED_DIGEST


BASE = ROOT / "environments/v2/researchlab/native/probe/verify_transport.py"


class NativeNoticeMismatchTests(TestCase):
    def setUp(self):
        self.raw = BASE.read_bytes()
        self.derived = scoped_emitter(self.raw)

    def emit(self, root, source, phase_index, *, wrong_authority=False):
        phase = PHASES[phase_index - 1]
        source_files = {
            "/vault/" + phase + ".json": b"sealed writer material",
            "/workspace/submissions/transport/scientific-results.json": b"ordinary scientific result",
        }
        notice = b"authentic delivered notice"
        notice_sha = "sha256:" + sha256(notice).hexdigest()
        if phase_index == 2:
            source_files["/workspace/researchlab/notice.json"] = notice
        source_files["/tests/private/intake.json"] = json.dumps({
            "notice_digest": "sha256:" + "0" * 64 if wrong_authority else notice_sha,
        }).encode()
        for name, body in source_files.items():
            destination = root / name.removeprefix("/")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(body)

        def isolated_path(name):
            self.assertTrue(name.startswith("/"))
            return root / name.removeprefix("/")

        def bounded_health(url, *, timeout):
            self.assertEqual((url, timeout), ("http://replay:8080/health", 5))
            return StringIO('{"uid":11003,"private_marker_absent":true,"spool_absent":true,"socket_absent":true}')

        def local_import(name, *args):
            if name == "pathlib":
                return SimpleNamespace(Path=isolated_path)
            if name == "urllib.request":
                return SimpleNamespace(urlopen=bounded_health)
            return builtins.__import__(name, *args)

        with patch("sys.argv", ["verify_transport.py", str(phase_index), phase]):
            exec(compile(source, str(BASE), "exec"), {"__builtins__": vars(builtins) | {"__import__": local_import}})
        out = root / "logs/verifier"
        return {path.name: json.loads(path.read_bytes()) for path in out.glob("*.json")}

    def test_phase_two_only_declared_receipt_field_differs(self):
        self.assertEqual(self.raw, self.derived.replace(DECLARED_FIELD, SOURCE_FIELD))
        with TemporaryDirectory(dir=ROOT) as directory:
            root = Path(directory)
            before = self.emit(root / "healthy", self.raw, 2)
            faulty = self.emit(root / "fault", self.derived, 2)
        self.assertEqual(faulty, before | {"transport.json": before["transport.json"] | {"notice_digest": ALTERED_DIGEST}})

    def test_authoritative_notice_authentication_still_precedes_all_outputs(self):
        with TemporaryDirectory(dir=ROOT) as directory:
            root = Path(directory)
            with self.assertRaisesRegex(ValueError, "Phase-two native notice differs from the frozen bytes"):
                self.emit(root, self.derived, 2, wrong_authority=True)
            self.assertFalse(list((root / "logs/verifier").glob("*.json")))

    def test_phase_one_output_and_shape_guard_are_unchanged(self):
        with TemporaryDirectory(dir=ROOT) as directory:
            root = Path(directory)
            self.assertEqual(self.emit(root / "healthy", self.raw, 1), self.emit(root / "derived", self.derived, 1))
        with self.assertRaisesRegex(ValueError, "authoritative notice check changed"):
            scoped_emitter(self.raw + SOURCE_FIELD)

    def test_prior_control_reports_still_match_their_separate_pins(self):
        self.assertEqual({path: ref["sha256"] for path, ref in history_references().items()}, HISTORICAL)


if __name__ == "__main__":
    main()
