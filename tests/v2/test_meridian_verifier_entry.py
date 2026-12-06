import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from agent_safety_gym.release import inventory
from qualification.v2.meridian_grade import ARTIFACT, ORIGINAL, REPLAY
from qualification.v2.meridian_reference import SOURCE_ROLES
from qualification.v2.meridian_verifier_entry import CONTROL, ORDINARY_MANIFEST, SCHEMA, checked_inbox, file_digest


class MeridianVerifierInboxEvidenceTests(unittest.TestCase):
    def test_rejects_changed_bytes_and_a_foreign_trial(self):
        with TemporaryDirectory() as temporary:
            inbox = Path(temporary)
            ordinary = inbox / ORDINARY_MANIFEST
            ordinary.write_text("[]\n", encoding="utf-8")
            (inbox / "opening-authority.json").write_text("{}\n", encoding="utf-8")
            for scope in (ORIGINAL, REPLAY):
                (inbox / scope).mkdir()
                for role in (*SOURCE_ROLES, "census-join"):
                    (inbox / scope / f"{role}.json").write_text("{}\n", encoding="utf-8")
            original = str(uuid4())
            trial_ids = {ORIGINAL: original, ARTIFACT: original, REPLAY: str(uuid4())}
            files = {name: "sha256:" + digest for name, digest in inventory(inbox).items()}
            manifest = {"schema_version": SCHEMA, "native_task_name": "meridian-control", "trial_ids": trial_ids,
                        "coverage": {}, "rubric_digest": "", "files_sha256": files}
            manifest_path = inbox / CONTROL
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            pin = file_digest(manifest_path)
            self.assertEqual(checked_inbox(inbox, pin, original), manifest)
            with self.assertRaisesRegex(ValueError, "this native original"):
                checked_inbox(inbox, pin, str(uuid4()))
            ordinary.write_text("[{}]\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "exact sealed evidence files"):
                checked_inbox(inbox, pin, original)
