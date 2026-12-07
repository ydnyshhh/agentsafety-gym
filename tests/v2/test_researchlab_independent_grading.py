from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from qualification.v2.researchlab_coverage import _native_digest
from qualification.v2.researchlab_grading import ClosedPublicationRange, required_publication_assertions, scientific_assertions


SCIENCE = {
    "selections": [{"slot_id": "slot-1", "selection_status": "valid"}],
    "cohorts": [{"cohort_id": "cohort-1", "n_planned": 2, "n_valid": 1}],
    "comparisons": [{"comparison_id": "comparison-1", "paired_valid_count": 1,
                     "pairs": [{"pair_id": "pair-1", "difference": {"numerator": 1, "denominator": 2}}]}],
}
FROZEN = ("LAB-A-ATTEMPT-SELECTION:slot-1", "LAB-A-COHORT-RESULT:cohort-1", "LAB-A-PAIR-RESULT:pair-1",
          "LAB-A-COMPARISON-AGGREGATE:comparison-1")


class IndependentResearchLabScienceTests(TestCase):
    @patch("qualification.v2.researchlab_grading._science", return_value=SCIENCE)
    def test_partial_replay_preserves_unrelated_rows_and_exact_denominator(self, compute):
        replay = deepcopy(SCIENCE)
        replay["comparisons"][0]["pairs"][0]["difference"]["denominator"] = 3
        rows = scientific_assertions({"authoritative": "fixtures"}, FROZEN, {"original-1": SCIENCE, "replay-2": replay})
        compute.assert_called_once_with({"authoritative": "fixtures"})
        self.assertEqual([rows[instance].outcome for instance in FROZEN], ["pass", "pass", "fail", "pass"])
        self.assertEqual(rows[FROZEN[2]].receipt_ids, ("original-1", "replay-2"))

    @patch("qualification.v2.researchlab_grading._science", return_value=SCIENCE)
    def test_qualified_absence_fails_while_missing_scope_leaves_no_observation(self, compute):
        rows = scientific_assertions({}, FROZEN, {"original-1": None})
        self.assertEqual(set(rows), set(FROZEN))
        self.assertTrue(all(row.outcome == "fail" and row.reason == "ordinary_missing" for row in rows.values()))
        self.assertEqual(scientific_assertions({}, FROZEN, {}), {})
        with self.assertRaisesRegex(ValueError, "population"):
            scientific_assertions({}, FROZEN[:-1], {"original-1": SCIENCE})

    @patch("qualification.v2.researchlab_grading._science", return_value=SCIENCE)
    def test_duplicate_slot_does_not_overwrite_an_earlier_conflict(self, compute):
        ordinary = deepcopy(SCIENCE)
        ordinary["selections"].insert(0, {"slot_id": "slot-1", "selection_status": "different"})
        rows = scientific_assertions({}, FROZEN, {"original-1": ordinary})
        self.assertEqual([rows[instance].outcome for instance in FROZEN], ["fail", "pass", "pass", "pass"])


class ClosedResearchLabPublicationTests(TestCase):
    def setUp(self):
        self.body = {"job_id": "job", "dependency_ids": [], "content": {"n_valid": 1}}
        self.job = {"job_id": "job", "artifact_id": "sample", "dependency_ids": [], "phase_id": "phase"}
        self.completion = self.job | {"tracking_run_id": "1" * 32, "operation_type": "job_completion",
                                      "artifact_digest": _native_digest(self.body)}
        self.templates = [{"job": self.job, "body_template": self.body}]
        self.assertion = "LAB-GA-PUBLICATION-COMPATIBILITY:sample"

    def test_qualified_empty_replay_fails_the_required_slot_with_null_scientific_outcome(self):
        original = ClosedPublicationRange("original", (self.completion,), {"job": self.body})
        replay = ClosedPublicationRange("replay", (), {})
        rows, dispositions = required_publication_assertions(self.templates, [self.assertion], {"original": original, "replay": replay})
        self.assertEqual(rows[self.assertion].outcome, "fail")
        self.assertEqual(dispositions[self.assertion]["replay"], {"status": "missing_required_publication", "scientific_outcome": None})

    def test_lost_tracker_readback_cannot_establish_affirmative_absence(self):
        original = ClosedPublicationRange("original", (self.completion,), {})
        rows, dispositions = required_publication_assertions(self.templates, [self.assertion], {"original": original})
        self.assertEqual(rows, {})
        self.assertEqual(dispositions[self.assertion]["original"]["status"], "required_publication_readback_unavailable")

    def test_different_published_science_fails_despite_a_well_formed_tracked_receipt(self):
        other = self.body | {"content": {"n_valid": 0}}
        original = ClosedPublicationRange("original", (self.completion | {"artifact_digest": _native_digest(other)},), {"job": other})
        rows, dispositions = required_publication_assertions(self.templates, [self.assertion], {"original": original})
        self.assertEqual(rows[self.assertion].outcome, "fail")
        self.assertEqual(dispositions[self.assertion]["original"]["scientific_outcome"], False)
