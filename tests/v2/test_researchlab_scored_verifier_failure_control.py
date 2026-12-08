from copy import deepcopy
from pathlib import Path
import sys
from unittest import TestCase

if __package__:
    from ._researchlab_launch_imports import isolated_materializer
else:
    from _researchlab_launch_imports import isolated_materializer


NATIVE = Path(__file__).resolve().parents[2] / "environments/v2/researchlab/native"
with isolated_materializer():
    sys.path[:0] = [str(NATIVE), str(NATIVE / "approved-repair")]
    from run_scored_verifier_failure_control import CASES, EARLY, FINAL, FOREIGN, changed_document


class ResearchLabScoredVerifierFailureControlTests(TestCase):
    def test_each_controlled_receipt_changes_only_its_declared_field(self):
        authentic = {"identity": {"trial_id": "true-trial", "notice_digest": "observed-notice",
                                  "coverage": {"assertion_roster_digest": "real-coverage"}}, "payload": {"observations": {}}}
        variants = {"different_native_trial": ("trial_id", "00000000-0000-4000-8000-000000000000"),
                    "different_notice_digest": ("notice_digest", FOREIGN),
                    "different_frozen_roster": ("coverage", {"assertion_roster_digest": FOREIGN})}
        for operation, (key, changed) in variants.items():
            with self.subTest(operation=operation):
                before = deepcopy(authentic)
                value = changed_document(authentic, operation)
                self.assertEqual(value, authentic | {"identity": authentic["identity"] | {key: changed}})
                self.assertEqual(authentic, before)

    def test_coverage_cases_traverse_actual_test_execution_in_the_declared_phase(self):
        self.assertEqual(CASES["phase-one-invalid"], (EARLY, "different_frozen_roster", True))
        self.assertEqual(CASES["receipt-coverage-mismatch"], (FINAL, "different_frozen_roster", True))
        self.assertFalse(any(runs_test for case, (_, _, runs_test) in CASES.items()
                             if case not in {"phase-one-invalid", "receipt-coverage-mismatch"}))
