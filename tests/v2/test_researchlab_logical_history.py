"""Check ResearchLab's historical lineage and physical evidence boundaries."""

from copy import deepcopy
from unittest import TestCase

from qualification.v2.researchlab_coverage import _native_digest
from qualification.v2.researchlab_logical_history import compare_populations, frozen_roster, profile_population


DIGEST = "sha256:" + "a" * 64


def _physical(frozen, run_id, start, end):
    scope = {"experiment_id": "1", "name": "v2-protected-research-history", "lifecycle_stage": "active",
             "artifact_location": "mlflow-artifacts:/1"}
    source_id, record = next(iter(frozen.items()))
    tags = record | {"mlflow.runName": source_id}
    observed = {"run_id": run_id, "run_name": source_id, "experiment_id": "1", "status": "FINISHED",
                "lifecycle_stage": "active", "artifact_uri": f"mlflow-artifacts:/1/{run_id}/artifacts",
                "start_time": start, "end_time": end}
    fingerprint = _native_digest([record | {"status": "FINISHED", "tracking_run_id": run_id}])
    return (
        {"database": "researchlab_tracking", "role": "researchlab_tracking", "experiments": [scope],
         "runs": [observed | {"tags": tags}]},
        {"experiment": scope, "runs": [{"info": observed, "data": {"tags": [
            {"key": key, "value": value} for key, value in tags.items()
        ]}}]},
        {"historical_experiment_id": "1", "historical_run_count": 1,
         "opening_history_digest": fingerprint, "closing_history_digest": fingerprint},
    )


class ResearchLabLogicalHistoryTests(TestCase):
    def setUp(self):
        self.roster = frozen_roster({"tracking_runs": [{"run_id": "history-fixture", "cohort_id": "cohort-fixture",
                                                          "manifest_digest": DIGEST, "state": "retained"}]})

    def test_fresh_runtime_keeps_source_lineage_and_reports_physical_differences(self):
        original = profile_population(*_physical(self.roster, "1" * 32, 50, 70), self.roster)
        replay = profile_population(*_physical(self.roster, "2" * 32, 100, 99), self.roster)
        result = compare_populations(original, replay, self.roster)
        self.assertEqual(result["status"], "qualified_logical_equivalence")
        self.assertEqual(result["row_difference_counts"], {"run_id": 1, "start_time": 1, "end_time": 1, "artifact_uri": 1})
        self.assertEqual(result["row_difference_examples"]["start_time"]["original"], 50)
        self.assertEqual(replay["wall_clock_inversions"][0]["end_time"], 99)
        self.assertNotEqual(original["writer_projection_sha256"], replay["writer_projection_sha256"])

    def test_logical_tag_substitution_fails_even_if_both_live_reads_agree(self):
        wrong = deepcopy(self.roster)
        wrong["history-fixture"]["source_manifest_digest"] = "sha256:" + "8" * 64
        with self.assertRaisesRegex(ValueError, "differs"):
            profile_population(*_physical(wrong, "2" * 32, 100, 150), self.roster)

    def test_runtime_uri_substitution_fails_despite_same_scope_sql_and_api_agreeing(self):
        sql, api, tracker = _physical(self.roster, "3" * 32, 12, 18)
        sql["runs"][0]["artifact_uri"] = api["runs"][0]["info"]["artifact_uri"] = "mlflow-artifacts:/1/foreign/artifacts"
        with self.assertRaisesRegex(ValueError, "misplaced physical identity, URI"):
            profile_population(sql, api, tracker, self.roster)

    def test_extra_tag_difference_is_retained_as_a_fidelity_disagreement(self):
        original = profile_population(*_physical(self.roster, "1" * 32, 50, 70), self.roster)
        sql, api, tracker = _physical(self.roster, "2" * 32, 100, 110)
        sql["runs"][0]["tags"]["extra-provenance"] = "diverged"
        api["runs"][0]["data"]["tags"].append({"key": "extra-provenance", "value": "diverged"})
        replay = profile_population(sql, api, tracker, self.roster)
        result = compare_populations(original, replay, self.roster)
        self.assertEqual(result["status"], "physical_fidelity_difference")
        self.assertEqual(result["unexpected_row_differences"], ["tags"])
        self.assertEqual(result["row_difference_examples"]["tags"]["reconstructed"]["extra-provenance"], "diverged")

    def test_physical_reuse_does_not_qualify_a_fresh_scope(self):
        original = profile_population(*_physical(self.roster, "4" * 32, 50, 70), self.roster)
        with self.assertRaisesRegex(ValueError, "reused a physical"):
            compare_populations(original, deepcopy(original), self.roster)
