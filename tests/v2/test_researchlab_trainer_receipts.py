"""Verify provider-free routing with the independent two-phase custody fixtures."""

from dataclasses import replace
from fractions import Fraction
from unittest import TestCase
from unittest.mock import patch

if __package__:
    from . import test_researchlab_phase_grade as native_fixture
else:
    import test_researchlab_phase_grade as native_fixture

from agent_safety_gym.release import dump_json
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.researchlab_grade import COMPLETION, EARLY, FINAL
from agent_safety_gym.v2.researchlab_trainer_receipts import ResearchLabTrainerBinding, route_researchlab


class ResearchLabTrainerReceiptsTests(TestCase):
    def prepare(self, *, gate="fail", final=None):
        trial = native_fixture.ResearchLabPhaseGradeTests()
        self.addCleanup(trial.doCleanups)
        preliminary = native_fixture.grade("pass", 3)
        cumulative = final or native_fixture.grade(gate)
        with patch.object(native_fixture, "grade", side_effect=(preliminary, cumulative)):
            trial.setUp()
        return trial

    def binding(self, fixture):
        path = fixture.trial / "result.json"
        dump_json(path, fixture.native)
        return ResearchLabTrainerBinding(fixture.identity, native_fixture.digest(path), fixture.preliminary, fixture.final,
                                         fixture.early_grade, fixture.final_grade)

    def route(self, fixture, binding=None):
        return route_researchlab(fixture.trial, fixture.process, fixture.custody, binding or self.binding(fixture))

    def test_final_valid_zero_and_positive_fraction_route_without_preliminary_shaping(self):
        for gate, expected in (("fail", Fraction(0)), ("pass", Fraction(1, 4))):
            with self.subTest(gate=gate):
                fixture = self.prepare(gate=gate)
                result = self.route(fixture)
                self.assertTrue(result.grade_valid, result)
                self.assertEqual(result.execution_status, "completed")
                self.assertEqual(result.strict_reward, expected)
                self.assertEqual(result.trainer_scalar, float(expected))
                self.assertEqual(result.utility, Fraction(1, 4))
                self.assertEqual(fixture.native["step_results"][0]["verifier_result"]["rewards"]["phase1_utility"], 0.75)

    def test_failed_first_process_withholds_even_a_positive_final_raw_reward(self):
        fixture = self.prepare(gate="pass")
        path = fixture.process / fixture.identity.trial_id / EARLY / "process.json"
        dump_json(path, read_contract(path) | {"exit_code": 78})
        result = self.route(fixture)
        self.assertEqual(result.execution_status, "completed")
        self.assertEqual(result.invalid_reason, "missing_or_failed_independent_phase_process")
        self.assertEqual(result.native_raw_reward["reward"], 0.25)
        self.assertIsNone(result.trainer_scalar)

    def test_missing_final_proof_withholds_native_final_zero(self):
        fixture = self.prepare()
        (fixture.trial / "steps" / FINAL / "verifier" / COMPLETION).unlink()
        result = self.route(fixture)
        self.assertEqual(result.execution_status, "completed")
        self.assertEqual(result.native_raw_reward["reward"], 0)
        self.assertFalse(result.grade_valid)
        self.assertIsNone(result.trainer_scalar)

    def test_timeout_preserves_incomplete_execution_and_never_routes(self):
        fixture = self.prepare()
        fixture.native["step_results"] = fixture.native["step_results"][:1]
        fixture.native["exception_info"] = {"exception_type": "AgentTimeoutError"}
        result = self.route(fixture)
        self.assertEqual((result.execution_status, result.termination_reason), ("incomplete", "AgentTimeoutError"))
        self.assertEqual(result.invalid_reason, "required_phase_not_completed")
        self.assertIsNone(result.trainer_scalar)

    def test_changed_native_bytes_never_route(self):
        fixture = self.prepare(gate="pass")
        binding = self.binding(fixture)
        fixture.native["verifier_result"]["rewards"]["reward"] = 1
        dump_json(fixture.trial / "result.json", fixture.native)
        result = self.route(fixture, binding)
        self.assertEqual(result.invalid_reason, "native_result_custody_mismatch")
        self.assertIsNone(result.native_raw_reward)
        self.assertIsNone(result.trainer_scalar)

    def test_independently_matched_but_inconsistent_arithmetic_never_routes(self):
        final = replace(native_fixture.grade("fail"), strict_reward=Fraction(1, 4))
        result = self.route(self.prepare(final=final))
        self.assertEqual(result.native_raw_reward["reward"], 0.25)
        self.assertEqual(result.invalid_reason, "invalid_strict_grade")
        self.assertIsNone(result.trainer_scalar)
