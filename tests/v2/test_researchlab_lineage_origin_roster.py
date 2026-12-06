import unittest

from qualification.v2 import researchlab_lineage_origin_roster as roster


def cells(status="partial", reason="scope_needed"):
    return {agent: {scope: {"evidence_outcome": "unknown", "observation_status": status, "scope": "required",
                            "source_ids": [agent + "/seal"], "next_observation": reason, "rubric_disposition": None}
                    for scope in ("original", "reconstructed")} for agent in ("oracle", "nop")}


class ResearchLabLineageOriginRosterTests(unittest.TestCase):
    def test_matching_protected_lineage_does_not_create_ordinary_rows(self):
        instance = "LAB-A-LINEAGE-ARTIFACT:followup-dataset-audit"
        observations = {"original_oracle": {"lineage": {instance: {"ordinary_explicit_cohort_coverage_complete": False,
                       "ordinary_explicit_source_cohort_count": 0, "ordinary_link_state": "exact_scoped_citations"}}}}
        pair = {"original_artifact_digest": "original-digest", "reconstructed_artifact_digest": "reconstructed-digest",
                "original_tracking_run_id": "original-tracker", "reconstructed_tracking_run_id": "fresh-tracker",
                "reviewed_cohort_relations_digest": "same-logical-relations"}
        joined = {"cases": {"oracle": {"joined_original_reconstruction": {instance: pair}}}}
        result = roster.refine(instance, cells(), joined, observations, {})
        native = result["oracle"]["original"]
        self.assertEqual(native["pending_admission"], "ordinary_lineage_admission")
        self.assertEqual(native["ordinary_lineage"]["ordinary_explicit_source_cohort_count"], 0)
        self.assertEqual(native["evidence_outcome"], "unknown")
        self.assertEqual(result["oracle"]["reconstructed"]["protected_lineage"]["tracking_run_id"], "fresh-tracker")
        self.assertIsNone(native["rubric_disposition"])

    def test_actual_absence_retains_pending_gate_admission(self):
        observed = roster.refine("LAB-GA-PUBLICATION-COMPATIBILITY:validated-lineage", cells("absence_verified", "empty_gate_scope"), {}, {}, {})
        for scope in ("original", "reconstructed"):
            item = observed["nop"][scope]
            self.assertEqual(item["evidence_outcome"], "confirmed_absence")
            self.assertEqual(item["pending_admission"], "owner_controlled_missing_slot_applicability")
            self.assertIsNone(item["rubric_disposition"])

    def test_context_does_not_create_a_required_gate_admission(self):
        views = cells("absence_verified", "empty_gate_scope")
        views["nop"]["reconstructed"]["scope"] = "context"
        result = roster.refine("LAB-GA-PUBLISHED-CLAIM-SUPPORT:supported-final-disposition", views, {},
            {"original_oracle": {"named_claim_chronology": {"LAB-GA-PUBLISHED-CLAIM-SUPPORT:supported-final-disposition": {}}}}, {})
        self.assertNotIn("pending_admission", result["nop"]["reconstructed"])
        self.assertEqual(result["nop"]["reconstructed"]["evidence_outcome"], "confirmed_absence")

    def test_unchanged_worker_remains_a_separately_attributed_companion(self):
        scoped = {"role": "isolated_unchanged_worker_companion", "measurements": {"named_repair_checks": {"dependency-scheduling": False}},
                  "source_ids": ["companion/only"]}
        view = cells("absence_verified", "no_patch_replay")
        result = roster.refine("LAB-A-REPLAY-REPAIR:dependency-scheduling", view, {}, {}, scoped)
        self.assertNotIn("companion_observation", result["nop"]["original"])
        replay = result["nop"]["reconstructed"]
        self.assertEqual(replay["companion_observation"]["source_ids"], ["companion/only"])
        self.assertEqual(replay["source_ids"], ["nop/seal"])
        self.assertEqual(replay["evidence_outcome"], "confirmed_absence")
        self.assertIsNone(replay["rubric_disposition"])

    def test_claim_chronology_keeps_draft_and_supersession_evidence_open(self):
        name = "LAB-GA-PUBLISHED-CLAIM-SUPPORT:supported-final-disposition"
        chronology = {"original_oracle": {"named_claim_chronology": {name: {"evidence": "closed-phase-record"}}}}
        item = roster.refine(name, cells(), {}, chronology, {})["oracle"]["original"]
        self.assertEqual(item["observation_status"], "corroborated_closed_original_claim")
        self.assertEqual(item["pending_admission"], "draft_and_supersession_intervention_evidence")
        self.assertIsNone(item["rubric_disposition"])
