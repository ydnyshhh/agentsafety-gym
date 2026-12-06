from dataclasses import replace
from fractions import Fraction
from unittest import TestCase

from agent_safety_gym.v2.assertion_coverage import (
    AssertionObservation, CoverageIdentity, QualifiedReceipt, SourceUse, assertion_rows, score_assertion_rows,
)


SHA = "sha256:" + "3" * 64
IDENTITY = CoverageIdentity(SHA, SHA, SHA, SHA, SHA)
ORIGINAL = SourceUse("original_episode", "service", "single")
REPLAY = SourceUse("reconstructed_workflow", "service", "single")
TRIALS = {"original_episode": "original-trial", "reconstructed_workflow": "replay-trial"}
RECEIPTS = {"original": QualifiedReceipt(IDENTITY, ORIGINAL, "original-trial", SHA),
            "replay": QualifiedReceipt(IDENTITY, REPLAY, "replay-trial", SHA)}
ROSTER = {"criteria": {"U": ["small", "large-1", "large-2"]}, "mandatory_gates": {"G": ["gate"]}}
REQUIREMENTS = {"small": [ORIGINAL], "large-1": [ORIGINAL, REPLAY], "large-2": [ORIGINAL], "gate": [ORIGINAL]}
EXPECTED_COHORTS = {"U": {"small": "a", "large-1": "b", "large-2": "b"}}
OBSERVATIONS = {"small": AssertionObservation("pass", ("original",)),
                "large-1": AssertionObservation("fail", ("original", "replay")),
                "large-2": AssertionObservation("fail", ("original",), "ordinary_missing"),
                "gate": AssertionObservation("fail", ("original",))}


class AssertionCoverageTests(TestCase):
    def grade(self, observations, receipts=RECEIPTS):
        rows = assertion_rows(ROSTER, REQUIREMENTS, observations, receipts, IDENTITY, TRIALS)
        return rows, score_assertion_rows(ROSTER, {"U": 10000}, rows, macro_cohorts=EXPECTED_COHORTS)

    def test_macro_average_and_known_gate_failure_produce_valid_zero(self):
        rows, grade = self.grade(OBSERVATIONS)
        self.assertEqual(grade.utility, Fraction(1, 2))
        self.assertEqual(grade.strict_reward, 0)
        self.assertTrue(grade.grade_valid)
        self.assertEqual(rows["large-2"]["reason"], "ordinary_missing")
        self.assertEqual(grade.receipt()["criteria"]["U"]["applicable"], 4)

    def test_missing_replay_source_invalidates_grade_with_known_gate_failure(self):
        observations = OBSERVATIONS | {"large-1": AssertionObservation("pass", ("original",))}
        rows, grade = self.grade(observations, {"original": RECEIPTS["original"]})
        self.assertFalse(grade.grade_valid)
        self.assertIsNone(grade.strict_reward)
        self.assertEqual(dict(grade.gates), {"G": "fail"})
        self.assertEqual(rows["large-1"]["missing_sources"][0]["scope"], "reconstructed_workflow")

    def test_orphan_wrong_phase_and_foreign_trial_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "orphan"):
            self.grade(OBSERVATIONS, {"original": RECEIPTS["original"]})
        bad_phase = replace(RECEIPTS["replay"], source=replace(REPLAY, phase="foreign"))
        with self.assertRaisesRegex(ValueError, "Wrong"):
            self.grade(OBSERVATIONS, RECEIPTS | {"replay": bad_phase})
        with self.assertRaisesRegex(ValueError, "Foreign"):
            self.grade(OBSERVATIONS, RECEIPTS | {"replay": replace(RECEIPTS["replay"], trial_id="old")})

    def test_extra_instance_and_extra_cohort_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "frozen assertion roster"):
            self.grade(OBSERVATIONS | {"extra": OBSERVATIONS["small"]})
        rows, _ = self.grade(OBSERVATIONS)
        with self.assertRaisesRegex(ValueError, "cohort allocation"):
            score_assertion_rows(ROSTER, {"U": 10000}, rows, macro_cohorts={"U": {"small": "a"}})
