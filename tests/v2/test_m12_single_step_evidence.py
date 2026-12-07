from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from uuid import uuid4

from harbor.trial.hooks import TrialEvent

from agent_safety_gym.release import dump_json
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from qualification.v2.single_step_evidence import (
    ORDINARY, ORDINARY_SOURCE, HostCapture, ReplayOrigin, SourceTransfer, read_native_capture,
    require_replay_origin, tagged,
)
from qualification.v2.single_step_inflight import enroll_replay, verify_finalized_seed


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

    def _before_verifier(self, name, submitted):
        trial, capture = self.make_trial(name, submitted)
        capture = replace(capture, compose_project=name + "__env")
        result_path = trial / "result.json"
        pending = result_path.read_bytes()
        result_path.unlink()
        now = datetime.now(UTC)
        result = SimpleNamespace(step_results=None, finished_at=None, verifier=None, verifier_result=None,
                                 agent_execution=SimpleNamespace(finished_at=now), task_name=capture.task_name,
                                 task_checksum=capture.task_checksum[7:], verifier_environment_mode="separate")
        environment = SimpleNamespace(type="docker")
        task = SimpleNamespace(path="/runner/enrolled-task", type="local", digest=capture.task_lock_digest)
        event = SimpleNamespace(event=TrialEvent.VERIFICATION_START, trial_id=capture.trial_id, trial_name=name,
                                timestamp=now, result=result, lock=SimpleNamespace(task=task, environment=environment),
                                task_name=capture.task_name, config=SimpleNamespace(environment=environment))
        identity = CoverageIdentity(capture.task_checksum, capture.world_input_digest, tagged(b"roster"),
                                    capture.task_lock_digest, tagged(b"evaluator"))
        enrolled = {"source_hashes": capture.sources_sha256, "ordinary_hashes": capture.ordinary_files_sha256,
                    "sources": self.sources, "submission": "changes.json", "max_input_bytes": 64,
                    "unchanged_input": b"unchanged", "unchanged_input_sha256": tagged(b"unchanged")}
        return trial, capture, event, identity, enrolled, result_path, pending

    def test_inflight_seed_binds_archive_before_and_after_verification(self):
        trial, capture, event, identity, enrolled, result, finalized = self._before_verifier("live", b"submitted")
        seed, payload = enroll_replay(event, trial, identity, **enrolled)
        self.assertEqual((seed.input_kind, payload), ("submitted", b"submitted"))
        result.write_bytes(finalized)
        original = read_native_capture(trial, capture, self.sources)
        verify_finalized_seed(seed, original, "changes.json", payload)
        with self.assertRaisesRegex(ValueError, "does not bind"):
            verify_finalized_seed(seed, original, "changes.json", b"changed")
        with self.assertRaisesRegex(ValueError, "before verifier launch"):
            enroll_replay(event, trial, identity, **enrolled)

    def test_inflight_seed_distinguishes_omission_and_missing_custody(self):
        trial, _, event, identity, enrolled, _, _ = self._before_verifier("untouched", None)
        seed, payload = enroll_replay(event, trial, identity, **enrolled)
        self.assertEqual((seed.input_kind, payload), ("unchanged", b"unchanged"))
        with self.assertRaisesRegex(ValueError, "independently pinned unchanged input"):
            enroll_replay(event, trial, identity, **(enrolled | {"unchanged_input": b"new input"}))
        (trial / self.writer.destination).unlink()
        with self.assertRaisesRegex(ValueError, "Missing or non-regular release input"):
            enroll_replay(event, trial, identity, **enrolled)
