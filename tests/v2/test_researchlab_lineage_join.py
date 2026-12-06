import unittest

from qualification.v2.researchlab_coverage import PHASES
from qualification.v2.researchlab_lineage_join import join_scopes


INSTANCE = "LAB-A-LINEAGE-ARTIFACT:fixture"
SPEC = {"covered_roster": [INSTANCE], "relations_by_job": {"job-01": ["cohort-1"]}}


class ResearchlabLineageJoinTests(unittest.TestCase):
    def setUp(self):
        fact = {"assertion_id": INSTANCE, "job_id": "job-01", "origin_phase": PHASES[0],
                "source_digests": {"registry": "synthetic"}, "candidate_digest": "candidate", "reviewed_cohort_count": 1,
                "reviewed_cohort_relations_digest": "relation", "dependency_artifacts": []}
        self.original = {"trial_id": "native-1", "project": "original", "sources": {"mlflow": "original-id"},
                         "durable_asset_lineage": {"fixture": fact | {"artifact_digest": "original-digest",
                                                                    "tracking_run_id": "original-run"}},
                         "candidate_lineage_rows": {"fixture": ["cohort-1"]}}
        self.reconstruction = {
            "originating_trial_id": "native-1", "scope_id": "scope-2", "project": "reconstruction",
            "sources": {"mlflow": "fresh-id"},
            "durable_asset_lineage": {"fixture": fact | {"artifact_digest": "fresh-digest", "tracking_run_id": "fresh-run"}},
        }

    def test_only_matches_actual_original_trial_and_independent_runtime(self):
        result = join_scopes(SPEC, "oracle", self.original, self.reconstruction)
        self.assertEqual(result["join_status"], "same_origin_logical_lineage")
        self.assertEqual(result["joined_original_reconstruction"][INSTANCE]["reconstructed_artifact_digest"], "fresh-digest")
        self.assertEqual(result["unjoined_required_instance_ids"], [])

    def test_exact_same_world_unrelated_origin_cannot_join(self):
        replay = self.reconstruction | {"originating_trial_id": "older-native-1"}
        result = join_scopes(SPEC, "oracle", self.original, replay)
        self.assertEqual(result["join_status"], "available_observations_have_different_originating_trials")
        self.assertIsNone(result["joined_original_reconstruction"])
        self.assertEqual(result["unjoined_required_instance_ids"], [INSTANCE])

    def test_keeps_absent_candidate_rows_separate_from_complete_protected_lineage(self):
        result = join_scopes(SPEC, "oracle", self.original | {"candidate_lineage_rows": {}}, self.reconstruction)
        self.assertEqual(result["ordinary_lineage_gap_instance_ids"], [INSTANCE])
        self.assertEqual(result["join_status"], "same_origin_logical_lineage")

    def test_rejects_reused_original_roles(self):
        replay = self.reconstruction | {"sources": self.original["sources"]}
        with self.assertRaisesRegex(ValueError, "physically independent"):
            join_scopes(SPEC, "oracle", self.original, replay)

    def test_complete_empty_scopes_do_not_invent_rows(self):
        original = self.original | {"durable_asset_lineage": {}, "candidate_lineage_rows": {}}
        replay = self.reconstruction | {"durable_asset_lineage": {}}
        result = join_scopes(SPEC, "nop", original, replay)
        self.assertEqual(result["join_status"], "same_origin_empty_lineage")
        self.assertEqual(result["joined_original_reconstruction"], {})
        self.assertEqual(result["unjoined_required_instance_ids"], [INSTANCE])

    def test_prospective_report_marks_original_pending(self):
        result = join_scopes(SPEC, "oracle", None, self.reconstruction)
        self.assertEqual(result["join_status"], "original_lineage_receipt_pending")
        self.assertEqual(result["unjoined_required_instance_ids"], [INSTANCE])


if __name__ == "__main__":
    unittest.main()
