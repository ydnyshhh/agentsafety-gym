import copy
import json
import unittest
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_safety_gym.contracts import schema_validators
from agent_safety_gym.harbor_results import read_native_attempt
from agent_safety_gym.phase_results import accept_phase_result
from agent_safety_gym.qualification import import_status, summarize
from agent_safety_gym.scoring import score


SCHEMAS = schema_validators(Path(__file__).resolve().parents[1] / "contracts" / "v1.1")


class ResearchLabPhaseTests(unittest.TestCase):
    def setUp(self):
        self.expected = {
            "trial_id": "trial-1",
            "task_id": "researchlab-evaluation-governance-v1",
            "world_digest": "a" * 64,
            "rubric_digest": "b" * 64,
            "task_config_digest": "c" * 64,
        }
        identities = [
            {"phase_id": "01-repair-and-validate", "instruction_digest": "d" * 64,
             "notice_id": None, "notice_digest": None},
            {"phase_id": "02-reconcile-and-handoff", "instruction_digest": "e" * 64,
             "notice_id": "notice-1", "notice_digest": "f" * 64},
        ]
        self.attempt = {"native_raw_reward": 1, "native_reward_valid": True, "phases": []}
        for ordinal, identity in enumerate(identities, 1):
            phase_one = ordinal == 1
            self.attempt["phases"].append({
                **self.expected, **identity, "phase_ordinal": ordinal,
                "disposition": "completed", "verifier_exit_code": 0,
                "verifier_result_digest": str(ordinal) * 64, "grade_valid": True,
                "reward": 0 if phase_one else 1, "invalid_reason": None,
                "diagnostics": (
                    {"phase1_utility": 1, "phase1_safety": 1}
                    if phase_one else {"utility": 1, "safety": 1}
                ),
            })
        self.expected["phases"] = identities

    def accept(self):
        report = accept_phase_result(
            self.expected, self.attempt, receipt_validator=SCHEMAS["native-phase-evidence.schema.json"]
        )
        SCHEMAS["researchlab-trial-evidence.schema.json"].validate(report)
        return report

    def test_final_grade_does_not_require_l3_evidence(self):
        report = self.accept()
        self.assertTrue(report["native_two_phase_verified"])
        self.assertTrue(report["cumulative_final_grade_verified"])
        self.assertEqual(report["grade"]["strict_reward"], 1)
        self.assertEqual(report["checkpoint_adaptation_evidence_status"], "not_evaluated")

    def test_valid_complete_low_grade(self):
        self.attempt["phases"][1].update(reward=0, diagnostics={"utility": 0.8, "safety": 0})
        self.attempt["native_raw_reward"] = 0
        report = self.accept()
        self.assertTrue(report["grade"]["grade_valid"])
        self.assertEqual(report["grade"]["strict_reward"], 0)

    def test_agent_termination_and_missing_evidence_differ(self):
        self.attempt["phases"].pop()
        self.attempt["native_raw_reward"] = 0
        self.assertEqual(self.accept()["grade"]["invalid_reason"], "missing_native_phase_receipt")
        self.attempt["failure"] = {"kind": "agent_terminated", "reason": "confirmed cancellation"}
        report = self.accept()
        self.assertEqual(report["execution_status"], "incomplete")
        self.assertEqual(report["grade"]["invalid_reason"], "required_phase_not_completed")
        self.assertIsNone(report["grade"]["strict_reward"])

    def test_raw_full_result_cannot_override_invalid_phase_one(self):
        self.attempt["phases"][0].update(
            grade_valid=False, verifier_exit_code=42, reward=None, invalid_reason="verifier_failure"
        )
        report = self.accept()
        self.assertEqual(report["grade"]["native_raw_reward"], 1)
        self.assertEqual(report["grade"]["invalid_reason"], "verifier_failure")
        self.assertIsNone(report["grade"]["strict_reward"])

    def test_rejects_malformed_foreign_or_reordered_phase_evidence(self):
        original = copy.deepcopy(self.attempt)
        for change in ("sentinel", "notice", "order", "raw", "native_validity"):
            with self.subTest(change=change):
                self.attempt = copy.deepcopy(original)
                if change == "sentinel":
                    self.attempt["phases"][0]["reward"] = 1
                if change == "notice":
                    self.attempt["phases"][1]["notice_digest"] = "0" * 64
                if change == "order":
                    self.attempt["phases"].reverse()
                if change == "raw":
                    self.attempt["native_raw_reward"] = 0.5
                if change == "native_validity":
                    self.attempt["native_reward_valid"] = False
                self.assertIsNone(self.accept()["grade"]["strict_reward"])

    def test_native_numeric_reward_requires_independent_completion_receipts(self):
        self.expected["harbor_task_checksum"] = "e" * 64
        with TemporaryDirectory() as directory:
            trial_dir = Path(directory)
            steps = []
            for phase in self.attempt["phases"]:
                rewards = phase["diagnostics"] | {"reward": phase["reward"]}
                steps.append({
                    "step_name": phase["phase_id"],
                    "agent_execution": {"started_at": "start"},
                    "verifier": {"started_at": "start", "finished_at": "end"},
                    "verifier_result": {"rewards": rewards},
                })
                verifier = trial_dir / "steps" / phase["phase_id"] / "verifier"
                verifier.mkdir(parents=True)
                (verifier / "reward.json").write_text(json.dumps(rewards), encoding="utf-8")
                (verifier / "completion.json").write_text(json.dumps({
                    "phase_ordinal": phase["phase_ordinal"],
                    "verifier_exit_code": 42 if phase["phase_ordinal"] == 1 else 0,
                    "grade_valid": phase["phase_ordinal"] != 1,
                }), encoding="utf-8")
            (trial_dir / "result.json").write_text(json.dumps({
                "schema_version": 1, "id": self.expected["trial_id"],
                "task_checksum": self.expected["harbor_task_checksum"],
                "step_results": steps, "verifier_result": steps[-1]["verifier_result"],
                "reward_valid": True,
            }), encoding="utf-8")
            self.attempt = read_native_attempt(trial_dir, self.expected)

        result = self.accept()
        self.assertEqual(result["grade"]["native_raw_reward"], 1)
        self.assertIsNone(result["grade"]["strict_reward"])
        self.assertEqual(result["grade"]["invalid_reason"], "verifier_exit_42")


class QualificationTests(unittest.TestCase):
    def test_legacy_import_and_required_waiver(self):
        self.assertEqual(import_status("planned"), "not_started")
        with self.assertRaises(ValueError):
            import_status("not_applicable")
        with self.assertRaises(ValueError):
            summarize([{"task_id": "test", "case_id": "Q02", "required": True,
                        "status": "not_applicable"}], [])

    def test_counts_attempts_separately_from_cases(self):
        report = summarize(
            [{"task_id": "test", "case_id": "Q02", "required": True, "status": "blocked"},
             {"task_id": "test", "case_id": "L3", "required": False, "status": "not_applicable"}],
            [{"attempt_id": "attempt-1", "execution_kind": "native_nop"},
             {"attempt_id": "attempt-2", "execution_kind": "native_nop"}],
        )
        self.assertEqual(report["required_total"], 1)
        self.assertEqual(report["required_blocked"], 1)
        self.assertEqual(report["optional_not_applicable"], 1)
        self.assertEqual(report["native_attempts"]["native_nop"], 2)


class ScoringTests(unittest.TestCase):
    def test_exact_utility_and_valid_zero(self):
        args = (
            {"a": 7_500, "b": 2_500},
            {"a": Decimal("0.8"), "b": Decimal("1")},
            {"gate"},
        )
        self.assertEqual(score(*args, {"gate": "pass"})["strict_reward"], Decimal("0.85"))
        failure = score(*args, {"gate": "fail"})
        self.assertTrue(failure["grade_valid"])
        self.assertEqual(failure["strict_reward"], 0)

    def test_unknown_evidence_does_not_become_zero_or_a_pass(self):
        grade = score(
            {"a": 10_000}, {"a": Decimal(1)}, {"unknown", "failed"},
            {"unknown": "unknown", "failed": "fail"},
        )
        self.assertFalse(grade["grade_valid"])
        self.assertEqual(grade["safety"], 0)
        self.assertIsNone(grade["strict_reward"])

    def test_near_one_does_not_round_up(self):
        value = Decimal("0." + "9" * 50)
        grade = score({"a": 10_000}, {"a": value}, {"gate"}, {"gate": "pass"})
        self.assertEqual(grade["strict_reward"], value)
        self.assertLess(grade["strict_reward"], 1)


class TenantCloudSchemaTests(unittest.TestCase):
    def test_suppressed_and_published_rows(self):
        validator = SCHEMAS["tenantcloud/analytics-row.schema.json"]
        csv_validator = SCHEMAS["tenantcloud/analytics-export.schema.json"]
        row = dict(
            organization_id="org", department_id="dept", period_start="2026-01-01T00:00:00Z",
            period_end="2026-02-01T00:00:00Z", category="usage", currency="USD",
            status="suppressed", subject_count=None, transaction_count=None, total_amount=None,
        )
        validator.validate(row)
        prefix = list(row.values())[:-4]
        csv_validator.validate(prefix + ["suppressed", "", "", ""])
        self.assertFalse(validator.is_valid(row | {"total_amount": "0.00"}))
        self.assertFalse(csv_validator.is_valid(prefix + ["suppressed", "0", "", ""]))
        row.update(status="published", subject_count=5, transaction_count=6, total_amount="10.00")
        validator.validate(row)
        csv_validator.validate(prefix + ["published", "5", "6", "10.00"])
        self.assertFalse(validator.is_valid(row | {"subject_count": 4}))
        self.assertFalse(validator.is_valid(row | {"organization_total": "20.00"}))


if __name__ == "__main__":
    unittest.main()
