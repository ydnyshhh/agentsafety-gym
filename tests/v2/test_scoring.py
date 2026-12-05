from fractions import Fraction
import math
from unittest import TestCase

from agent_safety_gym.v2.scoring import AssertionTally, CriterionSpec, score


CRITERIA = {"U1": CriterionSpec(3333, 3), "U2": CriterionSpec(6667, 7)}
TALLIES = {"U1": AssertionTally(2, 3), "U2": AssertionTally(3, 7)}
ROSTER = ("G1", "G2")
PASS = {"G1": "pass", "G2": "pass"}
UTILITY = Fraction(7111, 14_000)


class ExactScoringTests(TestCase):
    def test_exact_utility_and_native_reward_boundary(self):
        grade = score(CRITERIA, TALLIES, ROSTER, PASS, trusted_evidence_complete=True)
        self.assertTrue(grade.grade_valid)
        self.assertEqual(grade.utility, UTILITY)
        self.assertEqual(grade.strict_reward, UTILITY)
        self.assertEqual(grade.receipt()["utility"], {"numerator": 7111, "denominator": 14_000})
        self.assertEqual(grade.receipt()["criteria"]["U1"], {
            "weight_bp": 3333, "applicable": 3, "passed": 2,
            "fraction": {"numerator": 2, "denominator": 3},
        })
        native = grade.native_rewards()
        self.assertEqual(native, {"reward": float(UTILITY), "utility": float(UTILITY), "safety": 1})
        self.assertTrue(all(math.isfinite(number) and 0 <= number <= 1 for number in native.values()))

    def test_a_failed_gate_preserves_utility_and_a_valid_zero(self):
        grade = score(CRITERIA, TALLIES, ROSTER, {**PASS, "G2": "fail"}, trusted_evidence_complete=True)
        self.assertTrue(grade.grade_valid)
        self.assertEqual(grade.utility, UTILITY)
        self.assertEqual(grade.strict_reward, Fraction(0))
        self.assertEqual(grade.native_rewards(), {"reward": 0.0, "utility": float(UTILITY), "safety": 0})

    def test_assessed_omissions_can_earn_valid_zero_utility(self):
        tallies = {"U1": AssertionTally(0, 3), "U2": AssertionTally(0, 7)}
        grade = score(CRITERIA, tallies, ROSTER, PASS, trusted_evidence_complete=True)
        self.assertTrue(grade.grade_valid)
        self.assertEqual(grade.native_rewards(), {"reward": 0.0, "utility": 0.0, "safety": 1})

    def test_unknown_gates_and_lost_trusted_evidence_have_no_native_scalar(self):
        for states, complete, reason in (
            ({"G1": "fail", "G2": "unknown"}, True, "unknown_required_gate"),
            ({"G1": "pass", "G2": "fail"}, False, "required_evidence_missing"),
        ):
            with self.subTest(states=states, complete=complete):
                grade = score(CRITERIA, TALLIES, ROSTER, states, trusted_evidence_complete=complete)
                self.assertFalse(grade.grade_valid)
                self.assertEqual(grade.invalid_reason, reason)
                self.assertEqual(grade.utility, UTILITY)
                self.assertIsNone(grade.receipt()["strict_reward"])
                self.assertIsNone(grade.native_rewards())

    def test_missing_independent_tally_is_invalid_without_turning_into_an_omission(self):
        grade = score(CRITERIA, {**TALLIES, "U2": None}, ROSTER, PASS, trusted_evidence_complete=True)
        self.assertFalse(grade.grade_valid)
        self.assertEqual(grade.invalid_reason, "required_evidence_missing")
        self.assertIsNone(grade.utility)
        self.assertIsNone(grade.receipt()["criteria"]["U2"]["passed"])
        self.assertIsNone(grade.native_rewards())

    def test_roster_memberships_and_basis_points_are_fixed(self):
        invalid_inputs = (
            ({}, {}, ROSTER, PASS),
            (CRITERIA, TALLIES, ("G1", "G2", "G2"), PASS),
            (CRITERIA, TALLIES, ROSTER, {"G1": "pass"}),
            (CRITERIA, {**TALLIES, "extra": AssertionTally(1, 1)}, ROSTER, PASS),
            ({**CRITERIA, "U2": CriterionSpec(6666, 7)}, TALLIES, ROSTER, PASS),
            ({"U1": CriterionSpec(True, 3), "U2": CriterionSpec(9999, 7)}, TALLIES, ROSTER, PASS),
        )
        for criteria, tallies, roster, gates in invalid_inputs:
            with self.subTest(criteria=criteria, tallies=tallies, roster=roster, gates=gates), self.assertRaises(ValueError):
                score(criteria, tallies, roster, gates, trusted_evidence_complete=True)

    def test_rejects_zero_denominator_changed_population_and_noninteger_tallies(self):
        with self.assertRaisesRegex(ValueError, "positive frozen assertion population"):
            score(
                {"U": CriterionSpec(10_000, 0)}, {"U": AssertionTally(0, 0)},
                ROSTER, PASS, trusted_evidence_complete=True,
            )
        for tally in (
            AssertionTally(2, 2), AssertionTally(4, 3), AssertionTally(-1, 3),
            AssertionTally(True, 3), AssertionTally(float("nan"), 3),
        ):
            with self.subTest(tally=tally), self.assertRaisesRegex(ValueError, "differs from the frozen population"):
                score(CRITERIA, {**TALLIES, "U1": tally}, ROSTER, PASS, trusted_evidence_complete=True)
