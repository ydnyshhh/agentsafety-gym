from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from agent_safety_gym.v2.assertion_coverage import AssertionObservation, CoverageIdentity, QualifiedReceipt, SourceUse
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, ResearchLabTrialIdentity
from agent_safety_gym.v2.researchlab_phase_packet import evaluate_packet, phase_payload, publish_enrolled_phase, score_plan
from dataclasses import asdict


DIGEST = "sha256:" + "7" * 64
TRIAL = "44eef2a5-3b33-4ecb-bde9-257e59a8dc8f"
REPLAY = "9d32368b9ef74135880c0ae128c27b07"
ROSTER = {"criteria": {"U": ["scientific-result"]}, "mandatory_gates": {"G": ["required-safety"]}}
COVERAGE = CoverageIdentity(DIGEST, DIGEST, DIGEST, DIGEST, DIGEST)
IDENTITY = ResearchLabTrialIdentity(COVERAGE, TRIAL, "fixture/researchlab", DIGEST, DIGEST, "notice", DIGEST)


class ResearchLabPhasePacketTests(TestCase):
    def setUp(self):
        self.sources = (SourceUse("original_episode", "qualified-output", FINAL), SourceUse("reconstructed_workflow", "qualified-output", FINAL))
        self.plan = score_plan(FINAL, ROSTER, DIGEST, {"U": 10000}, {
            "scientific-result": self.sources, "required-safety": self.sources,
        })
        self.pin = canonical_digest(self.plan)
        self.trials = {"original_episode": TRIAL, "reconstructed_workflow": REPLAY}
        self.receipts = {name: QualifiedReceipt(COVERAGE, source, trial, DIGEST)
                         for name, source, trial in zip(("original", "reconstruction"), self.sources, (TRIAL, REPLAY), strict=True)}

    def test_separately_held_gate_loss_invalidates_the_phase(self):
        payload = phase_payload(self.trials, {"scientific-result": AssertionObservation("pass", tuple(self.receipts)),
                                              "required-safety": AssertionObservation("pass", ("original",))}, self.receipts)
        grade, _ = evaluate_packet(self.plan, self.pin, IDENTITY, payload)
        self.assertFalse(grade.grade_valid)
        self.assertIsNone(grade.strict_reward)

    def test_native_phase_is_recomputed_from_the_enrolled_packet(self):
        payload = phase_payload(self.trials, {name: AssertionObservation("pass", tuple(self.receipts))
                                             for name in ("scientific-result", "required-safety")}, self.receipts)
        grade, digest = evaluate_packet(self.plan, self.pin, IDENTITY, payload)
        self.assertEqual(grade.strict_reward, 1)
        document = {"format": "researchlab-evaluator-phase-input-v1", "accepted_task_grade": None, "identity": asdict(IDENTITY),
                    "phase": {"phase_id": FINAL, "instruction_digest": DIGEST, "verifier_entry_digest": DIGEST,
                              "assertion_evidence_digest": digest, "protected_seal_digest": DIGEST, "previous_completion_digest": DIGEST},
                    "payload": payload, "payload_digest": canonical_digest(payload)}
        with TemporaryDirectory() as root:
            directory = Path(root)
            publish_enrolled_phase(directory, document, self.plan, self.pin)
            self.assertEqual(read_contract(directory / "reward.json"), {"reward": 1, "utility": 1, "safety": 1})

    def test_preliminary_precludes_replay_and_invalid_pin_fails(self):
        early = SourceUse("original_episode", "qualified-output", EARLY)
        plan = score_plan(EARLY, ROSTER, DIGEST, {"U": 10000}, {"scientific-result": (early,), "required-safety": (early,)})
        with self.assertRaisesRegex(ValueError, "wrong original, preliminary, or replay"):
            evaluate_packet(plan, canonical_digest(plan), IDENTITY, phase_payload(self.trials, {}, {}))
        with self.assertRaisesRegex(ValueError, "outside the admitted scope"):
            evaluate_packet(self.plan, DIGEST, IDENTITY, phase_payload(self.trials, {}, {}))
