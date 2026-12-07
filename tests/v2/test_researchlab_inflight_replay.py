from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import UUID

from harbor.trial.hooks import TrialEvent

from agent_safety_gym.release import dump_json, sha256_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, ResearchLabTrialIdentity
from qualification.v2.researchlab_inflight_replay import InflightReplayEnrollment, NOTICE, NOTICE_SOURCE, PATCH, PATCH_ARCHIVE, PATCH_SOURCE


DIGEST = "sha256:" + "5" * 64
TRIAL = "076d00f6-dc81-4a5c-a0cf-655e1f36f35a"
TASK = "agent-safety-gym/researchlab-review-integrity-v2"
MAIN = "a" * 64


def date(seconds):
    return datetime(2026, 12, 7, tzinfo=UTC) + timedelta(seconds=seconds)


def digest(path):
    return "sha256:" + sha256_file(path)


def _transfer(source, destination, service, status="ok"):
    return {"source": source, "destination": destination, "service": service, "type": "file", "status": status, "exclude": []}


class ResearchLabInflightReplayTests(IsolatedAsyncioTestCase):
    def setUp(self):
        filesystem = TemporaryDirectory()
        self.addCleanup(filesystem.cleanup)
        root = Path(filesystem.name)
        self.trial, self.output, self.writer = root / "trial__fixture", root / "trusted", root / "protected"
        self.output.mkdir()
        self.writer.mkdir()
        self.first = SimpleNamespace(step_name=EARLY, agent_execution=SimpleNamespace(finished_at=date(2)), exception_info=None,
                                     verifier=SimpleNamespace(started_at=date(7), finished_at=date(9)), verifier_result={"reward": 0})
        self.final = SimpleNamespace(step_name=FINAL, agent_execution=SimpleNamespace(finished_at=date(20)), exception_info=None,
                                     verifier=SimpleNamespace(started_at=date(28), finished_at=None), verifier_result=None)
        notice_file = self.trial / "steps" / FINAL / NOTICE
        dump_json(notice_file, {"notice_id": "fixture-notice"})
        self.notice_digest = digest(notice_file)
        self.identity = ResearchLabTrialIdentity(CoverageIdentity(DIGEST, DIGEST, DIGEST, DIGEST, DIGEST), TRIAL,
                                                 TASK, DIGEST, DIGEST, "fixture-notice", self.notice_digest)
        self.history = SimpleNamespace(identity={"id": TRIAL, "trial_name": self.trial.name}, role_ids={"main": MAIN}, host=self.writer,
                                       verification_started=AsyncMock())
        self.delivered = {"notice_digest": self.notice_digest, "observed_at_utc": date(12).isoformat()}
        self.archive_state = "regular"

    def prepare_phases(self, state):
        self.archive_state = state
        self.files, self.receipts = {}, []
        predecessor = None
        for ordinal, phase in enumerate((EARLY, FINAL)):
            step = self.trial / "steps" / phase
            writer = self.writer / (phase + ".json")
            doc = {"phase_id": phase, "candidate_digest": DIGEST, "previous_seal_digest": predecessor,
                   "triggered_notice_digest": None if ordinal == 0 else self.notice_digest,
                   "triggered_notice_id": None if ordinal == 0 else "fixture-notice",
                   "sealed_at_utc": date(5 if ordinal == 0 else 25).isoformat()}
            dump_json(writer, doc)
            seal_archive = f"artifacts/evidence/{phase}.json"
            dump_json(step / seal_archive, doc)
            predecessor = digest(writer)
            transfer = [_transfer(f"/vault/{phase}.json", seal_archive, "state-evidence"),
                        _transfer(PATCH_SOURCE, PATCH_ARCHIVE, None, "ok" if state == "regular" else "failed")]
            if state == "regular":
                patch_file = step / PATCH_ARCHIVE
                dump_json(patch_file, [])
                self.files[phase] = patch_file
            if ordinal:
                transfer.append(_transfer(NOTICE_SOURCE, NOTICE, None))
            dump_json(step / "artifacts/manifest.json", transfer)
            self.receipts.append({"phase_id": phase, "direct_capture_digest": predecessor,
                                  "captured_at_utc": date(6 if ordinal == 0 else 26).isoformat()})
        self.history.transport_observation = lambda: {
            "phases": self.receipts, "trusted_notice_delivery": self.delivered, "compose_project": "closed-original",
            "ordinary_boundary": {"ordinary_container_id": MAIN, "protected_role_container_ids": {"state-evidence": "writer"}},
        }

    def event(self, kind, steps):
        return SimpleNamespace(event=kind, trial_id=UUID(TRIAL), trial_name=self.trial.name,
                               result=SimpleNamespace(finished_at=None, task_name=TASK, task_checksum=DIGEST.removeprefix("sha256:"),
                                                      exception_info=None, step_results=steps),
                               lock=SimpleNamespace(task=SimpleNamespace(digest=DIGEST)))

    async def observed(self, state):
        self.prepare_phases(state)
        internal = {"state": state}
        if state == "regular":
            internal["sha256"] = digest(self.files[EARLY])
        observer = InflightReplayEnrollment(self.trial, self.output, self.history, self.identity,
                                             read_main=lambda container, names: {PATCH: internal})
        for ordinal, active in enumerate((self.first, self.final)):
            closed = SimpleNamespace(**vars(active) | {"verifier": None})
            with patch("qualification.v2.researchlab_inflight_replay.datetime", wraps=datetime) as clock:
                clock.now.side_effect = [date(3 + 18 * ordinal), date(4 + 18 * ordinal)]
                await observer.after_agent(self.event(TrialEvent.AGENT_END, [closed] if ordinal == 0 else [self.first, closed]))
        return observer

    async def test_live_original_enrolls_after_transfer_without_needing_the_final_result(self):
        observer = await self.observed("regular")
        hooks = {}
        observer.install(SimpleNamespace(paths=SimpleNamespace(trial_dir=self.trial), add_hook=lambda e, fn: hooks.update({e: fn})))
        self.assertEqual(set(hooks), {TrialEvent.AGENT_END, TrialEvent.VERIFICATION_START})
        await hooks[TrialEvent.VERIFICATION_START](self.event(TrialEvent.VERIFICATION_START, [self.first, self.final]))
        receipt = read_contract(self.output / "inflight-replay-seed.json")
        self.assertFalse((self.trial / "result.json").exists())
        self.assertIsNone(receipt["accepted_native_task_grade"])
        self.assertTrue(receipt["final_verifier_pending"])
        self.assertEqual(receipt["phase_sources"][FINAL]["patch"]["sha256"], digest(self.files[FINAL]))
        self.assertNotEqual(receipt["reconstruction_scope_id"], TRIAL.replace("-", ""))

    async def test_collector_loss_stays_unknown_even_if_the_archive_transfer_says_failed(self):
        observer = await self.observed("unknown")
        with self.assertRaisesRegex(ValueError, "unavailable collector"):
            await observer.before_verifier(self.event(TrialEvent.VERIFICATION_START, [self.first, self.final]))
        self.assertIsNone(observer.seed_sha256)

    async def test_authoritative_absence_can_enroll_without_creating_a_bundle(self):
        observer = await self.observed("absent")
        await observer.before_verifier(self.event(TrialEvent.VERIFICATION_START, [self.first, self.final]))
        receipt = read_contract(self.output / "inflight-replay-seed.json")
        self.assertEqual(receipt["phase_sources"][FINAL]["patch"], {"state": "absent"})
        self.assertFalse((self.trial / "steps" / FINAL / PATCH_ARCHIVE).exists())

    async def test_archive_mutation_or_a_stale_completed_trial_is_rejected(self):
        observer = await self.observed("regular")
        dump_json(self.files[FINAL], [{"changed": True}])
        final = self.event(TrialEvent.VERIFICATION_START, [self.first, self.final])
        with self.assertRaisesRegex(ValueError, "archived source patch"):
            await observer.before_verifier(final)
        dump_json(self.trial / "result.json", {"finished": True})
        with self.assertRaisesRegex(ValueError, "live original"):
            await observer.before_verifier(final)
