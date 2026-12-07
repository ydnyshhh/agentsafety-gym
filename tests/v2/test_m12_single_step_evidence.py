from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from agent_safety_gym.release import dump_json
from qualification.v2.single_step_evidence import (
    ORDINARY, ORDINARY_SOURCE, HostCapture, ReplayOrigin, SourceTransfer, read_native_capture,
    require_replay_origin, tagged,
)


class SingleStepEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.writer = SourceTransfer("/vault/proof.json", "artifacts/evidence/proof.json", "protected-writer")
        self.sources = {"protected-writer": self.writer}

    def make_trial(self, name, submitted):
        trial = self.root / name
        (trial / ORDINARY).mkdir(parents=True)
        if submitted:
            (trial / ORDINARY / "changes.json").write_bytes(submitted)
        proof = trial / self.writer.destination
        dump_json(proof, {"endpoint": "closing"})
        native = trial / "result.json"
        task = {"path": "/runner/enrolled-task", "digest": tagged(b"task lock"), "type": "local"}
        environment = {"type": "docker"}
        trial_id = str(uuid4())
        dump_json(native, {"schema_version": 1, "id": trial_id, "trial_name": name, "task_name": "example/task",
                           "task_id": {"path": task["path"]}, "task_checksum": tagged(b"task")[7:],
                           "config": {"environment": environment}, "verifier_environment_mode": "separate",
                           "finished_at": "2026-12-06T00:00:00Z"})
        dump_json(trial / "lock.json", {"schema_version": 2, "task": task, "environment": environment})
        manifest = trial / "artifacts/manifest.json"
        rows = [{"source": ORDINARY_SOURCE, "destination": ORDINARY, "service": None, "type": "directory"},
                {"source": self.writer.source, "destination": self.writer.destination, "service": self.writer.writer, "type": "file"}]
        dump_json(manifest, [row | {"exclude": [], "status": "ok"} for row in rows])
        capture = HostCapture(trial_id, "example/task", tagged(b"task"), task["digest"], tagged(b"world"), name,
                              tagged(native.read_bytes()), tagged(manifest.read_bytes()),
                              {"protected-writer": tagged(proof.read_bytes())},
                              {"changes.json": tagged(submitted)} if submitted else {})
        return trial, capture

    def test_requires_whole_captured_submission_directory_before_proving_omission(self):
        trial, capture = self.make_trial("trial", None)
        self.assertEqual(read_native_capture(trial, capture, self.sources).ordinary_files, {})
        (trial / ORDINARY).rmdir()
        with self.assertRaisesRegex(ValueError, "complete ordinary directory"):
            read_native_capture(trial, capture, self.sources)

    def test_native_and_protected_tampering_withholds_evidence(self):
        trial, capture = self.make_trial("trial", b"submitted")
        evidence = read_native_capture(trial, capture, self.sources)
        self.assertEqual(evidence.read_ordinary("changes.json", 64), b"submitted")
        (trial / self.writer.destination).write_bytes(b"different writer bytes")
        with self.assertRaisesRegex(ValueError, "retained bytes"):
            read_native_capture(trial, capture, self.sources)
        with self.assertRaisesRegex(ValueError, "exactly one complete capture"):
            wrong_role = replace(self.writer, writer="ordinary")
            read_native_capture(trial, capture, {"protected-writer": wrong_role})
        (trial / ORDINARY / "changes.json").write_bytes(b"new bytes")
        with self.assertRaisesRegex(ValueError, "changed after"):
            evidence.read_ordinary("changes.json", 1)

    def test_replay_validates_submitted_bytes_and_independent_runtime(self):
        old, old_capture = self.make_trial("old", b"submitted")
        new, new_capture = self.make_trial("new", None)
        original = read_native_capture(old, old_capture, self.sources)
        replay = read_native_capture(new, new_capture, self.sources)
        binding = ReplayOrigin(old_capture.trial_id, old_capture.result_sha256, new_capture.trial_id,
                               new_capture.task_lock_digest, tagged(b"submitted"))
        require_replay_origin(original, replay, binding, b"submitted", "changes.json")
        foreign = replace(binding, replay_input_sha256=tagged(b"alternate"))
        with self.assertRaisesRegex(ValueError, "exact trial, world, and replay input"):
            require_replay_origin(original, replay, foreign, b"alternate", "changes.json")
        same_project = replace(replay, capture=replace(new_capture, compose_project=old_capture.compose_project))
        with self.assertRaisesRegex(ValueError, "exact trial, world, and replay input"):
            require_replay_origin(original, same_project, binding, b"submitted", "changes.json")
