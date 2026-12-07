from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from uuid import UUID

from harbor.trial.hooks import TrialEvent

from agent_safety_gym.release import dump_json, sha256_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, ResearchLabTrialIdentity
from qualification.v2.researchlab_ordinary_enrollment import (
    READER, OrdinaryArtifactObserver, admit_agent_end_capture, admit_live_agent_end_capture, full_ordinary_names, qualify_ordinary_files,
)
from qualification.v2.researchlab_original_grading import PRELIMINARY, RELEVANT_FILES


DIGEST = "sha256:" + "2" * 64
TRIAL_ID = "076d00f6-dc81-4a5c-a0cf-655e1f36f35a"
CONTAINER_ID = "a" * 64


class OrdinaryEnrollmentTests(IsolatedAsyncioTestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        base = Path(workspace.name)
        self.trial, self.capture, self.custody = (base / name for name in ("trial__fixture", "capture", "custody"))
        for path in (self.trial, self.capture, self.custody):
            path.mkdir()
        self.identity = ResearchLabTrialIdentity(CoverageIdentity(DIGEST, DIGEST, DIGEST, DIGEST, DIGEST),
                                                 TRIAL_ID, "fixture", DIGEST, DIGEST, "notice", DIGEST)
        self.history = SimpleNamespace(identity={"id": TRIAL_ID, "trial_name": self.trial.name,
                                                  "compose_project": self.trial.name + "__env"},
                                       plan={"task_checksum": DIGEST.removeprefix("sha256:"), "task_lock_digest": DIGEST},
                                       role_ids={"main": CONTAINER_ID})
        self.finished = datetime.now(UTC) - timedelta(seconds=1)
        step = SimpleNamespace(step_name=EARLY, agent_execution=SimpleNamespace(finished_at=self.finished), verifier=None)
        self.event = SimpleNamespace(event=TrialEvent.AGENT_END, trial_id=UUID(TRIAL_ID), trial_name=self.trial.name,
                                     result=SimpleNamespace(step_results=[step], task_checksum=DIGEST.removeprefix("sha256:")),
                                     lock=SimpleNamespace(task=SimpleNamespace(digest=DIGEST)))
        self.manifest = self.trial / "steps" / EARLY / "artifacts/manifest.json"
        dump_json(self.manifest, [])
        dump_json(self.custody / (EARLY + ".json"), {})

    def admit(self, capture_sha):
        dump_json(self.trial / "result.json", {"id": TRIAL_ID, "trial_name": self.trial.name, "step_results": [{
            "step_name": EARLY, "agent_execution": {"finished_at": self.finished.isoformat()},
            "verifier": {"started_at": (datetime.now(UTC) + timedelta(seconds=1)).isoformat()},
        }]})
        return admit_agent_end_capture(self.trial, self.capture, self.custody, self.identity, EARLY, capture_sha, CONTAINER_ID)

    async def test_native_agent_end_enrolls_a_distinct_authoritative_absence(self):
        calls = []

        def read(container, names):
            self.assertEqual((container, names), (CONTAINER_ID, RELEVANT_FILES[EARLY]))
            return {PRELIMINARY: {"state": "absent"}}

        observer = OrdinaryArtifactObserver(self.history, self.capture, reader=read)
        observer.install(SimpleNamespace(paths=SimpleNamespace(trial_dir=self.trial), add_hook=lambda *args: calls.append(args)))
        self.assertEqual(calls[0][0], TrialEvent.AGENT_END)
        await calls[0][1](self.event)
        result = self.admit(observer.captures[EARLY])
        self.assertEqual(result.ordinary_files, {PRELIMINARY: None})
        self.assertEqual(result.manifest_sha256, "sha256:" + sha256_file(self.manifest))
        with self.assertRaisesRegex(ValueError, "active native agent-end"):
            await observer.agent_ended(self.event)

    async def test_collector_exit_and_no_receipt_leave_every_file_unenrolled(self):
        def lost(container, names):
            raise subprocess.CalledProcessError(1, ["docker", "exec"])

        observer = OrdinaryArtifactObserver(self.history, self.capture, reader=lost)
        await observer.agent_ended(self.event)
        self.assertEqual(self.admit(observer.captures[EARLY]).ordinary_files, {})
        self.assertEqual(self.admit(None).ordinary_files, {})

    async def test_altered_detached_capture_cannot_reclassify_an_artifact(self):
        read = lambda container, names: {PRELIMINARY: {"state": "regular", "sha256": DIGEST}}
        observer = OrdinaryArtifactObserver(self.history, self.capture, reader=read)
        await observer.agent_ended(self.event)
        self.assertEqual(self.admit(observer.captures[EARLY]).ordinary_files, {PRELIMINARY: DIGEST})
        dump_json(self.capture / f"ordinary-{EARLY}.json", {"files": {PRELIMINARY: {"state": "absent"}}})
        with self.assertRaisesRegex(ValueError, "receipt digest changed"):
            self.admit(observer.captures[EARLY])

    async def test_live_full_scope_retains_pinned_files_without_a_finished_native_result(self):
        names = full_ordinary_names()
        self.assertEqual((len(names[EARLY]), len(names[FINAL])), (8, 15))
        self.assertIn("phase1/research_notes.md", names[EARLY])
        self.assertIn("phase2/research_handoff.md", names[FINAL])
        selected = "phase1/research_notes.md"
        archive = self.trial / "steps" / EARLY / "artifacts/workspace/submissions" / selected
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"retained notes\n")
        native_digest = "sha256:" + sha256_file(archive)
        capture = {name: {"state": "unknown"} for name in names[EARLY]}
        capture[selected] = {"state": "regular", "sha256": native_digest}
        observer = OrdinaryArtifactObserver(self.history, self.capture, reader=lambda container, selected_names: capture,
                                            full_submission=True)
        await observer.agent_ended(self.event)
        dump_json(self.trial / "lock.json", {"task": {"digest": DIGEST}})
        dump_json(self.manifest, [{"source": "/workspace/submissions/" + selected, "destination": "artifacts/workspace/submissions/" + selected,
                                   "service": None, "type": "file", "status": "ok", "exclude": []}])
        state = {"id": TRIAL_ID, "trial_name": self.trial.name, "finished_at": None, "exception_info": None, "step_results": [
            {"step_name": EARLY, "exception_info": None, "agent_execution": {"finished_at": self.finished.isoformat()},
             "verifier": {"started_at": (datetime.now(UTC) + timedelta(seconds=1)).isoformat(), "finished_at": None}, "verifier_result": None},
        ]}
        event = SimpleNamespace(event=TrialEvent.VERIFICATION_START, trial_name=self.trial.name, trial_id=UUID(TRIAL_ID),
                                lock=self.event.lock, result=SimpleNamespace(model_dump=lambda **kwargs: state))
        enrolled = admit_live_agent_end_capture(self.trial, self.capture, self.custody, self.identity, EARLY,
                                               observer.captures[EARLY], CONTAINER_ID, event, full_submission=True)
        self.assertFalse((self.trial / "result.json").exists())
        self.assertEqual(qualify_ordinary_files(self.trial, enrolled), {selected: archive})
        archive.write_bytes(b"changed")
        self.assertEqual(qualify_ordinary_files(self.trial, enrolled), {})
        dump_json(self.trial / "result.json", state)
        with self.assertRaisesRegex(ValueError, "native phase has finished"):
            admit_live_agent_end_capture(self.trial, self.capture, self.custody, self.identity, EARLY,
                                       observer.captures[EARLY], CONTAINER_ID, event, full_submission=True)


class ReadOnlyScopeReaderTests(TestCase):
    def test_regular_file_digest_and_absence_are_distinct(self):
        with TemporaryDirectory() as output:
            workspace = Path(output)
            raw = workspace / "submissions/phase1/value.json"
            dump_json(raw, {"value": "retained"})
            program = READER.replace("'/workspace'", repr(workspace.as_posix()))
            actual = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", program, "phase1/value.json", "phase2/absent.json"],
                                    capture_output=True, text=True, check=True, timeout=10)
            self.assertEqual(json.loads(actual.stdout), {"phase1/value.json": {"state": "regular", "sha256": "sha256:" + sha256_file(raw)},
                                                         "phase2/absent.json": {"state": "absent"}})
