from pathlib import Path
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager


RUNNER = Path(__file__).resolve().parents[2] / "environments/v2/meridianerp/native_grading/portable_runner.py"


class MeridianPortableRunnerTests(unittest.TestCase):
    def test_full_task_checksum_catches_changed_reviewer_code_with_same_native_lock(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            (root / "environment").mkdir()
            (root / "tests").mkdir()
            (root / "reviewer/qualification/v2").mkdir(parents=True)
            (root / "task.toml").write_text('[task]\nname = "agent-safety-gym/portable-input-fixture"\n', encoding="utf-8", newline="\n")
            (root / "instruction.md").write_text("Read the retained fixture.\n", encoding="utf-8", newline="\n")
            (root / "environment/Dockerfile").write_text("FROM scratch\n", encoding="utf-8", newline="\n")
            (root / "tests/test.sh").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")
            copyfile(RUNNER, root / "reviewer/run.py")
            support = root / "reviewer/qualification/v2/meridian_live_grade.py"
            support.write_text("# Original support.\n", encoding="utf-8", newline="\n")
            lock = Packager.compute_content_hash(root)[0]
            checksum = Task(root).checksum
            support.write_text('raise RuntimeError("altered-support-was-imported")\n', encoding="utf-8", newline="\n")
            self.assertEqual(Packager.compute_content_hash(root)[0], lock)
            self.assertNotEqual(Task(root).checksum, checksum)
            command = [sys.executable, "-I", "-B", str(root / "reviewer/run.py"), "--check",
                       "--task-lock", f"sha256:{lock}", "--task-checksum", f"sha256:{checksum}"]
            result = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=35)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("differ from the independently locked extracted task", result.stderr)
            self.assertNotIn("altered-support-was-imported", result.stderr)
