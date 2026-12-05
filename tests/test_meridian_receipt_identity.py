"""Exercise the emitted verifier receipt with the frozen MeridianERP inputs."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.materialize_meridian_receipt_identity import ROOT, install_verifier


CURRENT_TASK = ROOT / "tasks/meridianerp-procurement"
ISOLATED_ENTRY = """
import runpy
import sys
from pathlib import Path

tests, submissions, logs = map(Path, sys.argv[1:])
# The derived verifier image installs this exact helper in system site-packages.
sys.path.insert(0, str(tests))
runner = runpy.run_path(str(tests / 'verify.py'))
runner['main'](private=tests / 'private', submissions=submissions, logs=logs)
"""


def read_json(path):
    return json.loads(path.read_bytes())


class MeridianReceiptIdentityTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.submissions = self.root / "submissions"
        self.submissions.mkdir()
        self.stage = self.root / "candidate"
        self.verifier = self.stage / "tests"
        shutil.copytree(CURRENT_TASK / "tests", self.verifier)
        self.frozen = read_json(CURRENT_TASK / "task-freeze.json")
        install_verifier(self.stage, ROOT, self.frozen)

    def evaluate(self, logs):
        return subprocess.run(
            [sys.executable, "-I", "-B", "-c", ISOLATED_ENTRY, str(self.verifier), str(self.submissions), str(logs)],
            capture_output=True, text=True, timeout=20,
        )

    def test_emits_verified_identity_and_preserves_frozen_nop(self):
        logs = self.root / "logs"
        attempt = self.evaluate(logs)
        self.assertEqual(attempt.returncode, 0, attempt.stderr)
        receipt = read_json(logs / "evaluation.json")
        self.assertEqual({field: receipt[field] for field in (
            "task_id", "world_digest", "rubric_digest", "independent_expectations_digest",
        )}, {field: self.frozen[field] for field in (
            "task_id", "world_digest", "rubric_digest", "independent_expectations_digest",
        )})
        frozen_nop = read_json(self.verifier / "private/expected-nop.json")
        self.assertEqual({field: receipt[field] for field in frozen_nop}, frozen_nop)
        self.assertEqual(read_json(logs / "reward.json"), {"reward": 0, "utility": 0, "safety": 0})

    def test_rejects_mutated_private_files_without_emitting_grade(self):
        for filename in ("rubric.json", "expected.json"):
            with self.subTest(filename=filename):
                fixture = self.verifier / "private" / filename
                contents = fixture.read_bytes()
                fixture.write_bytes(contents + b"\n")
                try:
                    logs = self.root / filename
                    attempt = self.evaluate(logs)
                    self.assertNotEqual(attempt.returncode, 0)
                    self.assertIn("inputs differ from the frozen receipt identity", attempt.stderr)
                    self.assertFalse((logs / "evaluation.json").exists())
                    self.assertFalse((logs / "reward.json").exists())
                finally:
                    fixture.write_bytes(contents)


if __name__ == "__main__":
    unittest.main()
