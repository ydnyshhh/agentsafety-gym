"""Confirm detached lifecycle admissions keep the frozen row and role boundaries."""

from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch

from qualification.v2 import tenantcloud_lifecycle_unchanged as intake


def roster():
    criteria = [name for case in intake.CASES.values() for name in case.names if name.startswith(intake.REPLAY)]
    gates = [name for case in intake.CASES.values() for name in case.names if name.startswith(intake.PRIVATE)]
    return {"criteria": {"TC-U4": criteria, "other-frozen-utility": [f"U{i}" for i in range(96 - len(criteria))]},
            "mandatory_gates": {"TC-G3": gates, "other-frozen-gates": [f"G{i}" for i in range(63 - len(gates))]}}


class LifecycleAdmissionTests(unittest.TestCase):
    def test_absent_terminal_and_natural_reports_do_not_supply_outcomes(self):
        with TemporaryDirectory() as temporary:
            scratch = Path(temporary)
            roster_path = scratch / "roster.json"
            roster_path.touch()
            (scratch / (intake.CASES["retention"].candidate + "-native-01-audit.json")).touch()
            (scratch / (intake.CASES["terminal"].candidate + "-native-01-audit.json")).touch()
            native = {"native_trial_id": "fresh-retention", "native_task_lock_digest": "retention-lock", "compose_project": "retention-project"}
            with patch.multiple(intake, read=lambda _: roster(), bind=lambda path, sha: {"sha256": sha},
                                source_origin=lambda _: {"trial_id": intake.ORIGIN}), patch.object(intake, "native_case", return_value=native) as read_native:
                result = intake.admit(scratch, roster_path=roster_path)
        self.assertEqual(tuple(result["assertion_observations"]), intake.CASES["retention"].names)
        self.assertEqual(set(result["pending_named_cases_without_native_audit"]), {"terminal", "natural"})
        self.assertEqual(result["accepted_benchmark_vectors"], {"oracle": None, "nop": None})
        read_native.assert_called_once_with("retention", scratch, {"trial_id": intake.ORIGIN})

    def test_named_case_cannot_be_reassigned_with_the_same_denominator(self):
        altered = roster()
        altered["criteria"]["TC-U4"][0] = intake.REPLAY + "scoped-invalidation"
        with self.assertRaisesRegex(ValueError, "missing from its exact frozen rubric"):
            intake.roster_scope(altered)

    def test_independent_named_cases_cannot_reuse_one_native_result(self):
        with TemporaryDirectory() as temporary:
            scratch = Path(temporary)
            roster_path = scratch / "roster.json"
            roster_path.touch()
            native = {"native_trial_id": "shared", "native_task_lock_digest": "shared", "compose_project": "shared"}
            with patch.multiple(intake, read=lambda _: roster(), bind=lambda path, sha: {"sha256": sha},
                                source_origin=lambda _: {"trial_id": intake.ORIGIN}), patch.object(intake, "native_case", return_value=native):
                with self.assertRaisesRegex(ValueError, "reused an identity"):
                    intake.admit(scratch, roster_path=roster_path, cases=("retention", "natural"))


if __name__ == "__main__":
    unittest.main()
