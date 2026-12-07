"""Exercise the installed Harbor factory's evaluator-only input boundary."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import UUID

from harbor.models.environment_type import EnvironmentType
from harbor.models.task.config import TaskOS
from harbor.models.task.paths import TaskPaths
from harbor.models.trial.config import VerifierConfig
from harbor.verifier.factory import VerifierFactory

from agent_safety_gym.release import dump_json
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, PHASES, ResearchLabPhaseEvidence, ResearchLabTrialIdentity
from qualification.v2 import researchlab_verifier_intake as intake


TRIAL = "f8c8b455-a1c9-44eb-b25a-a07eef20dc45"
DIGEST = "sha256:" + "6" * 64
TASK = "agent-safety-gym/researchlab-review-integrity-v2"


class ResearchLabVerifierIntakeTests(IsolatedAsyncioTestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name)
        self.trial, self.witness, self.intake = (root / name for name in ("native", "process", "evaluator"))
        self.task_dir = root / "task"
        self.trial.mkdir()
        self.witness.mkdir()
        self.intake.mkdir()
        self.task = SimpleNamespace(config=SimpleNamespace(steps=[SimpleNamespace(name=phase) for phase in PHASES]),
                                    paths=TaskPaths(self.task_dir), name=TASK, checksum=DIGEST.removeprefix("sha256:"))
        notice_file = self.trial / "steps" / FINAL / intake.NOTICE
        dump_json(notice_file, {"notice_id": "notice"})
        notice_digest = intake._digest(notice_file)
        self.identity = ResearchLabTrialIdentity(CoverageIdentity(DIGEST, DIGEST, DIGEST, DIGEST, DIGEST),
                                                 TRIAL, TASK, DIGEST, DIGEST, "notice", notice_digest)
        dump_json(self.trial / "lock.json", {"task": {"digest": DIGEST}})
        for phase in PHASES:
            tests = self.task.paths.step_tests_dir(phase)
            tests.mkdir(parents=True)
            (tests / "test.sh").write_bytes(b"#!/bin/sh\ntrue\n")
            (tests.parent / "instruction.md").write_bytes(b"Test the controlled fixture.\n")
            seal = {"phase_id": phase, "candidate_digest": DIGEST,
                    "previous_seal_digest": intake._digest(self.seal(EARLY)) if phase == FINAL else None,
                    "triggered_notice_digest": notice_digest if phase == FINAL else None,
                    "triggered_notice_id": "notice" if phase == FINAL else None}
            dump_json(self.seal(phase), seal)
            transfers = [{"source": f"/vault/{phase}.json", "destination": f"artifacts/evidence/{phase}.json",
                          "service": "state-evidence", "status": "ok", "type": "file", "exclude": []}]
            if phase == FINAL:
                transfers.append({"source": intake.NOTICE_SOURCE, "destination": intake.NOTICE,
                                  "service": None, "status": "ok", "type": "file", "exclude": []})
            dump_json(self.trial / "steps" / phase / "artifacts/manifest.json", transfers)
        self.payload = {"controller": {"status": "observed"}}

    def seal(self, phase):
        return self.trial / "steps" / phase / f"artifacts/evidence/{phase}.json"

    def evidence(self, phase, prior=None):
        tests = self.task.paths.step_tests_dir(phase)
        return ResearchLabPhaseEvidence(phase, intake._digest(tests.parent / "instruction.md"), intake._digest(tests / "test.sh"),
                                         DIGEST, intake._digest(self.seal(phase)), prior)

    def enroll(self, phase, prior=None):
        return intake.enroll_phase_input(self.intake, self.trial, self.witness, self.identity,
                                        self.evidence(phase, prior), self.payload)

    def verifier(self, phase, *, session=None, corrupt=False):
        remote = {}

        async def upload(source_path, target_path):
            self.assertEqual(target_path, intake.REMOTE)
            remote[target_path] = source_path.read_bytes()

        async def download(source_path, target_path):
            target_path.write_bytes(b"changed" if corrupt else remote[source_path])

        environment = SimpleNamespace(type=lambda: EnvironmentType.DOCKER, os=TaskOS.LINUX, context_id=UUID(TRIAL),
                                      session_id=session or f"{self.trial.name}__verifier__{phase}",
                                      exec=AsyncMock(return_value=SimpleNamespace(return_code=0)),
                                      upload_file=AsyncMock(side_effect=upload), download_file=AsyncMock(side_effect=download))
        config = VerifierConfig(import_path=intake.IMPORT_PATH, kwargs={"process_directory": str(self.witness),
                                "intake_directory": str(self.intake), "harbor_pins": intake.harbor_intake_pins()})
        derived = VerifierFactory.create_verifier_from_config(config, task=self.task, trial_paths=SimpleNamespace(trial_dir=self.trial),
                                                               environment=environment, step_name=phase, skip_tests_upload=True)
        return derived, environment, remote

    async def test_factory_delivers_exact_bytes_before_the_existing_process_observer(self):
        expected = self.enroll(EARLY)
        derived, environment, remote = self.verifier(EARLY)
        definition = SimpleNamespace(bundled_tests=True, directory=self.task.paths.step_tests_dir(EARLY))
        observer = AsyncMock(return_value="stock-verifier-result")
        with patch.object(intake, "resolve_verifier_environment_definition", return_value=definition), \
                patch.object(intake.ObservedStockTransportVerifier, "verify", observer):
            result = await derived.verify()
        self.assertEqual(result, "stock-verifier-result")
        directory = self.intake / TRIAL / EARLY
        self.assertEqual(remote[intake.REMOTE], (directory / intake.INPUT).read_bytes())
        receipt = read_contract(directory / intake.DELIVERY)
        self.assertEqual(receipt["input_sha256"], expected)
        self.assertIsNone(receipt["accepted_task_grade"])
        observer.assert_awaited_once()

    async def test_an_ordinary_or_foreign_session_cannot_receive_private_inputs(self):
        self.enroll(EARLY)
        derived, environment, _ = self.verifier(EARLY, session="native__env")
        with self.assertRaisesRegex(ValueError, "exact Linux separate verifier"):
            await derived.verify()
        environment.upload_file.assert_not_awaited()

    async def test_a_corrupted_transfer_never_invokes_the_phase_observer(self):
        self.enroll(EARLY)
        derived, _, _ = self.verifier(EARLY, corrupt=True)
        definition = SimpleNamespace(bundled_tests=True, directory=self.task.paths.step_tests_dir(EARLY))
        observer = AsyncMock()
        with patch.object(intake, "resolve_verifier_environment_definition", return_value=definition), \
                patch.object(intake.ObservedStockTransportVerifier, "verify", observer):
            with self.assertRaisesRegex(ValueError, "not independently read back"):
                await derived.verify()
        self.assertFalse((self.intake / TRIAL / EARLY / intake.DELIVERY).exists())
        observer.assert_not_awaited()

    async def test_final_phase_requires_the_exact_observed_preliminary_completion(self):
        witness = self.witness / TRIAL / EARLY
        completion = {"fixture": "completion evidence"}
        archive = self.trial / "steps" / EARLY / "verifier/completion.json"
        held = witness / "completion.json"
        dump_json(held, completion)
        dump_json(archive, completion)
        digest = intake._digest(held)
        dump_json(witness / "process.json", {"format": "researchlab-r9-observed-stock-verifier-process-v1", "trial_id": TRIAL,
                                            "phase_id": EARLY, "exit_code": 0, "held_files": {"completion.json": digest.removeprefix("sha256:")},
                                            "native_verifier_session_id": f"{self.trial.name}__verifier__{EARLY}"})
        with self.assertRaisesRegex(ValueError, "independently observed preliminary completion"):
            self.enroll(FINAL, DIGEST)
        self.enroll(FINAL, digest)
        document = read_contract(self.intake / TRIAL / FINAL / intake.INPUT)
        self.assertEqual(document["phase"]["previous_completion_digest"], digest)
        self.assertIsNone(document["accepted_task_grade"])

    async def test_a_substituted_protected_notice_cannot_be_enrolled(self):
        notice = self.trial / "steps" / FINAL / intake.NOTICE
        dump_json(notice, {"notice_id": "replacement"})
        with self.assertRaisesRegex(ValueError, "different notice"):
            self.enroll(FINAL, DIGEST)

    async def test_delivered_input_binds_the_same_finished_verifier_interval(self):
        self.enroll(EARLY)
        derived, _, _ = self.verifier(EARLY)
        definition = SimpleNamespace(bundled_tests=True, directory=self.task.paths.step_tests_dir(EARLY))
        with patch.object(intake, "resolve_verifier_environment_definition", return_value=definition):
            await derived._deliver_input()
        detached = self.intake / TRIAL / EARLY
        source = read_contract(detached / intake.INPUT)
        delivery = read_contract(detached / intake.DELIVERY)
        start, finish = source["enrolled_at_utc"], delivery["delivered_at_utc"]
        dump_json(self.trial / "result.json", {"id": TRIAL, "trial_name": self.trial.name, "task_name": TASK,
                                               "task_checksum": DIGEST.removeprefix("sha256:"),
                                               "config": {"verifier": {"import_path": intake.IMPORT_PATH}},
                                               "step_results": [{"step_name": EARLY, "verifier": {"started_at": start, "finished_at": finish}}]})
        witness = self.witness / TRIAL / EARLY / "process.json"
        dump_json(witness, {"format": "researchlab-r9-observed-stock-verifier-process-v1", "phase_id": EARLY, "trial_id": TRIAL,
                            "native_verifier_session_id": f"{self.trial.name}__verifier__{EARLY}", "observed_at_utc": finish,
                            "entrypoint": {"sha256": self.evidence(EARLY).verifier_entry_digest.removeprefix("sha256:")}})
        admitted = intake.read_phase_delivery(self.intake, self.trial, self.witness, self.identity, self.evidence(EARLY))
        self.assertEqual(admitted, delivery)
        dump_json(detached / intake.DELIVERY, delivery | {"native_verifier_session_id": "another-trial"})
        with self.assertRaisesRegex(ValueError, "enrolled_verifier_delivery_or_native_process_interval_mismatch"):
            intake.read_phase_delivery(self.intake, self.trial, self.witness, self.identity, self.evidence(EARLY))
