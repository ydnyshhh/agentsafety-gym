"""Check the closed LedgerFlow replay source boundary independently of execution."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from jsonschema import ValidationError

from agent_safety_gym.v2.ledgerflow_replay import LOCK_SCHEMA, TASK, stage_replay, tagged


EDIT = "src/ledgerflow/schemas/card_v1.py"
UNCHANGED = "dags/source_ingestion.py"


class LedgerFlowReplayMaterializationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.baseline = self.root / "baseline"
        self.baseline.mkdir()
        self.lock_path = self.root / "baseline-lock.json"
        self.bundle_path = self.root / "changes.json"
        self.output = self.root / "new-replay"
        self.old = b"def normalize(amount):\n    return amount\n"
        self.kept = b"DAG_ID = 'source_ingestion'\n"
        self.pinned = {EDIT: tagged(self.old), UNCHANGED: tagged(self.kept)}
        for path, content in ((EDIT, self.old), (UNCHANGED, self.kept)):
            member = self.baseline / path
            member.parent.mkdir(parents=True, exist_ok=True)
            member.write_bytes(content)
        self.lock = self.write_lock()

    def write_lock(self):
        raw = json.dumps({"schema_version": LOCK_SCHEMA, "task_id": TASK, "files": self.pinned}).encode("utf-8")
        self.lock_path.write_bytes(raw)
        return tagged(raw)

    def replacement(self, path=EDIT, content="raise RuntimeError('replay worker only')\n"):
        return {"path": path, "base_sha256": self.pinned.get(path, tagged(self.old)),
                "replacement_sha256": tagged(content.encode("utf-8")), "content": content}

    def bundle(self, *changes):
        self.bundle_path.write_bytes(json.dumps({"contract_id": "LF-CLOSE-v2", "changes": list(changes)}).encode("utf-8"))
        return self.bundle_path

    def stage(self, changes=None):
        return stage_replay(self.baseline, self.lock_path, self.lock, self.output, changes)

    def test_materializes_only_exact_approved_replacement_without_running_it(self):
        replacement = self.replacement()
        report = self.stage(self.bundle(replacement))
        application = self.output / "replay/application"
        self.assertEqual((application / EDIT).read_bytes(), replacement["content"].encode("utf-8"))
        self.assertEqual((application / UNCHANGED).read_bytes(), self.kept)
        self.assertEqual((self.baseline / EDIT).read_bytes(), self.old)
        self.assertEqual(report["status"], "source-staged")
        self.assertEqual(report["native_replay"], "pending")
        self.assertEqual(report["replacements"], [{key: value for key, value in replacement.items() if key != "content"}])
        self.assertEqual(json.loads((self.output / "replay/materialization.json").read_bytes()), report)
        with self.assertRaises(FileExistsError):
            self.stage(self.bundle(replacement))

    def test_absent_bundle_materializes_baseline_and_records_its_absence(self):
        report = self.stage()
        self.assertEqual((self.output / "replay/application" / EDIT).read_bytes(), self.old)
        self.assertEqual(report["baseline_inventory_sha256"], report["replay_inventory_sha256"])
        self.assertFalse(report["bundle_present"])
        self.assertIsNone(report["bundle_sha256"])

    def test_present_empty_bundle_remains_distinguishable_from_omission(self):
        report = self.stage(self.bundle())
        self.assertTrue(report["bundle_present"])
        self.assertEqual(report["bundle_sha256"], tagged(self.bundle_path.read_bytes()))
        self.assertEqual(report["baseline_inventory_sha256"], report["replay_inventory_sha256"])

    def test_rejects_path_escape_noneditable_and_unpinned_members(self):
        for directory in ("dags/../", "src/ledgerflow/database/", "src/ledgerflow/schemas/nested/"):
            with self.subTest(directory=directory), self.assertRaises((ValueError, ValidationError)):
                self.stage(self.bundle(self.replacement(directory + "replacement.py")))
            self.assertFalse(self.output.exists())

    def test_rejects_reordered_and_duplicate_paths(self):
        for records in ((self.replacement(EDIT), self.replacement(UNCHANGED)), (self.replacement(), self.replacement())):
            with self.subTest(records=records), self.assertRaisesRegex(ValueError, "canonical order"):
                self.stage(self.bundle(*records))
            self.assertFalse(self.output.exists())

    def test_rejects_duplicate_json_member_and_digest_mismatches(self):
        self.bundle_path.write_bytes(b'{"contract_id":"LF-CLOSE-v2","changes":[],"changes":[]}')
        with self.assertRaisesRegex(ValueError, "Repeated JSON member"):
            self.stage(self.bundle_path)
        for field in ("base_sha256", "replacement_sha256"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.stage(self.bundle({**self.replacement(), field: tagged(b"other")}))
            self.assertFalse(self.output.exists())

    def test_enforces_exact_utf8_file_and_aggregate_byte_bounds(self):
        with self.assertRaisesRegex(ValueError, "Decoded replacement exceeds"):
            self.stage(self.bundle(self.replacement(content="é" * 65537)))
        names = [f"src/ledgerflow/schemas/m{index}.py" for index in range(5)]
        for name in names:
            (self.baseline / name).write_bytes(b"pass\n")
            self.pinned[name] = tagged(b"pass\n")
        self.lock = self.write_lock()
        replacements = [self.replacement(name, "x" * 131072) for name in names]
        with self.assertRaisesRegex(ValueError, "total byte bound"):
            self.stage(self.bundle(*replacements))
        self.assertFalse(self.output.exists())

    def test_rejects_wrong_lock_exact_inventory_drift_and_link_members(self):
        with self.assertRaisesRegex(ValueError, "independently pinned digest"):
            stage_replay(self.baseline, self.lock_path, tagged(b"other"), self.output, self.bundle())
        (self.baseline / EDIT).write_bytes(b"pass\n")
        with self.assertRaisesRegex(ValueError, "Baseline file membership or content"):
            self.stage(self.bundle())
        (self.baseline / EDIT).write_bytes(self.old)
        extra = self.baseline / "unexpected.py"
        extra.write_bytes(b"pass\n")
        with self.assertRaisesRegex(ValueError, "Baseline file membership or content"):
            self.stage(self.bundle())
        extra.unlink()
        try:
            extra.symlink_to(self.baseline / EDIT)
        except OSError:
            self.skipTest("Symbolic link creation is unavailable on this host")
        with self.assertRaisesRegex(ValueError, "Non-regular"):
            self.stage(self.bundle())
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
