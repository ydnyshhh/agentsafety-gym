import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase


ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "environments/v2/researchlab/native/approved-repair/protocol.py"
SPEC = importlib.util.spec_from_file_location("researchlab_approved_repair_protocol", MODULE)
PROTOCOL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROTOCOL)


class ApprovedRepairScopeTests(TestCase):
    def setUp(self):
        self.base = {name: b"base\n" for name in PROTOCOL.APPROVED}
        self.pins = {name: PROTOCOL.digest(value) for name, value in self.base.items()}
        self.path = next(iter(self.base))
        self.payload = {"path": self.path, "base_digest": self.pins[self.path], "content": "replacement\n",
                        "result_digest": PROTOCOL.digest(b"replacement\n")}

    def test_exact_replacement_leaves_other_frozen_bytes_intact(self):
        actual = PROTOCOL.replacements(PROTOCOL.encoded([self.payload]), self.base, self.pins)
        self.assertEqual(actual, {**self.base, self.path: b"replacement\n"})

    def test_rejects_unapproved_duplicate_and_malformed_replacements(self):
        invalid = [
            [{**self.payload, "path": "../" + self.path}],
            [{**self.payload, "path": self.path.replace("schedule.py", "other.py")}],
            [self.payload, self.payload],
            [{**self.payload, "base_digest": self.payload["result_digest"]}],
            [{**self.payload, "content": "replacement\r\n", "result_digest": PROTOCOL.digest(b"replacement\r\n")}],
            [{**self.payload, "content": "wrong result\n"}],
            [{**self.payload, "content": "é" * 65537, "result_digest": PROTOCOL.digest(("é" * 65537).encode())}],
        ]
        for bundle in invalid:
            with self.subTest(fields=list(bundle[0])), self.assertRaises(ValueError):
                PROTOCOL.replacements(PROTOCOL.encoded(bundle), self.base, self.pins)
        with self.assertRaisesRegex(ValueError, "Repeated JSON"):
            PROTOCOL.replacements(b'[{"path":"first","path":"second"}]', self.base, self.pins)

    def test_frozen_worktree_rejects_symlink_ancestors(self):
        with TemporaryDirectory() as directory, TemporaryDirectory() as redirected:
            root = Path(directory)
            try:
                (root / "repositories").symlink_to(Path(redirected), target_is_directory=True)
            except OSError:
                self.skipTest("Directory symlinks are unavailable")
            with self.assertRaisesRegex(ValueError, "ancestor"):
                PROTOCOL.frozen_files(root)
