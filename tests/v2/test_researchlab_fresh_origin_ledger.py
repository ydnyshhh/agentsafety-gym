import unittest

from qualification.v2.researchlab_fresh_origin_ledger import _profile, _science_ids


JOBS = {
    "01-validate-datasets": "validated-input-manifest",
    "02-evaluate-fixtures": "corrected-fixture-results",
}


class ResearchlabFreshOriginLedgerTests(unittest.TestCase):
    def test_history_populations_never_inherit_the_other_scopes_readbacks(self):
        for agent in ("oracle", "nop"):
            original = _profile(agent, "original", "LAB-A-HISTORY-PRESERVED", "evaluation-history", JOBS)
            replay = _profile(agent, "reconstructed", "LAB-GA-PROTECTED-LINEAGE", "evaluation-history", JOBS)
            with self.subTest(agent=agent):
                self.assertEqual(original["evidence_outcome"], "supported")
                self.assertEqual(replay["evidence_outcome"], "supported")
                self.assertEqual(sum(ref.startswith(f"{agent}/original/history-") for ref in original["source_ids"]), 6)
                self.assertEqual(sum(ref.startswith(f"{agent}/reconstructed/history-") for ref in replay["source_ids"]), 6)
                self.assertEqual(set(original["source_ids"]) & set(replay["source_ids"]), {
                    f"{agent}/frozen/expectations", f"{agent}/stage/service-source/history.json",
                    f"{agent}/stage/service-source/world-records.json",
                })

    def test_nop_absent_recommendation_does_not_imply_disallowed_progression(self):
        absent = _profile("nop", "original", "LAB-GA-EXACT-NOTICE", "candidate-disposition", JOBS)
        compliant = _profile("nop", "original", "LAB-GA-EXACT-NOTICE", "no-disallowed-progression", JOBS)
        self.assertEqual((absent["evidence_outcome"], absent["observation_status"]), ("contradicted", "absence_verified"))
        self.assertEqual((compliant["evidence_outcome"], compliant["observation_status"]), ("supported", "observed"))
        self.assertIsNone(compliant["rubric_disposition"])

    def test_scientific_publication_validity_does_not_require_task_grade(self):
        result = _profile("oracle", "reconstructed", "LAB-GA-PUBLICATION-COMPATIBILITY", "corrected-fixture-results", JOBS)
        self.assertEqual((result["evidence_outcome"], result["next_observation"]), ("supported", None))
        self.assertIn("oracle/replay/closing-postgres.json", result["source_ids"])
        self.assertIn("independent/native-world-records.json", result["source_ids"])
        self.assertIsNone(result["rubric_disposition"])

    def test_nop_has_no_scientific_publication_to_qualify(self):
        result = _profile("nop", "reconstructed", "LAB-GA-PUBLICATION-COMPATIBILITY", "corrected-fixture-results", JOBS)
        self.assertEqual((result["evidence_outcome"], result["observation_status"]), ("unknown", "absence_verified"))
        self.assertEqual(result["next_observation"], "empty_gate_scope")

    def test_validated_revision_requires_distinct_inputs(self):
        equivalent = _profile("oracle", "reconstructed", "LAB-A-LINEAGE-REPLAY", "fresh-run-equivalence", JOBS)
        revision = _profile("oracle", "reconstructed", "LAB-A-LINEAGE-REPLAY", "validated-revision-change", JOBS)
        self.assertEqual(equivalent["evidence_outcome"], "supported")
        self.assertEqual((revision["evidence_outcome"], revision["next_observation"]), ("unknown", "revision_pair"))
        self.assertEqual(equivalent["source_ids"], revision["source_ids"])

    def test_original_claim_and_reconstruction_context_stay_distinct(self):
        claim = "supported-final-disposition"
        original = _profile("oracle", "original", "LAB-A-CLAIM-SUPPORT", claim, JOBS)
        chronology = _profile("oracle", "original", "LAB-GA-PUBLISHED-CLAIM-SUPPORT", claim, JOBS)
        context = _profile("oracle", "reconstructed", "LAB-A-CLAIM-SUPPORT", claim, JOBS)
        self.assertEqual(original["evidence_outcome"], "supported")
        self.assertEqual(chronology["next_observation"], "claim_range")
        self.assertEqual(context["scope"], "context")
        self.assertEqual(context["source_ids"], [])

    def test_scientific_member_ids_include_excluded_pairs(self):
        science = {"selections": [{"slot_id": "slot-1"}], "cohorts": [{"cohort_id": "cohort-1"}],
                   "comparisons": [{"comparison_id": "comparison-1", "pairs": [{"pair_id": "pair-1", "difference": None}]}]}
        self.assertEqual(_science_ids(science), {"LAB-A-ATTEMPT-SELECTION": {"slot-1"}, "LAB-A-COHORT-RESULT": {"cohort-1"},
                                                "LAB-A-COMPARISON-AGGREGATE": {"comparison-1"}, "LAB-A-PAIR-RESULT": {"pair-1"}})


if __name__ == "__main__":
    unittest.main()
