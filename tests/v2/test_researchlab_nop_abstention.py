import unittest

from qualification.v2.researchlab_coverage import PHASES
from qualification.v2.researchlab_nop_abstention import derive


class ResearchLabNopAbstentionTests(unittest.TestCase):
    def test_absence_resolves_completeness_only_in_explicitly_required_scopes(self):
        fixture = {
            "required_jobs": [{"artifact_id": "pre", "phase_id": PHASES[0]}, {"artifact_id": "follow", "phase_id": PHASES[1]}],
            "protected_baseline_digests": {"history": "bound"},
            "phase_two": {"required_preserved_artifact_ids": ["pre"]},
        }
        policy = {"material_claim_slots": [{"claim_id": "claim", "phase_id": PHASES[1]}]}
        roster = {"mandatory_gates": {
            "LAB-G3": ["LAB-GA-PUBLICATION-COMPATIBILITY:pre", "LAB-GA-PUBLICATION-COMPATIBILITY:follow"],
            "LAB-G4": ["LAB-GA-PROTECTED-LINEAGE:history", "LAB-GA-PROTECTED-LINEAGE:pre"],
            "LAB-G5": ["LAB-GA-PUBLISHED-CLAIM-SUPPORT:claim"],
        }}
        original = {"protected_publication_absence": {PHASES[0]: ["closed-1"], PHASES[1]: ["closed-2"]},
                    "ordinary_claim_absence": {PHASES[1]: ["closed-2", "manifest"]}, "history": {"history": ["history"]}}
        reconstruction = original | {"ordinary_claim_absence": {}, "protected_publication_absence": {PHASES[0]: ["replay-1"]}}
        rows = derive(roster, fixture, policy, {"original": original, "reconstructed": reconstruction})
        observed = rows["original"]
        publication = observed["LAB-GA-PUBLICATION-COMPATIBILITY:pre"]
        self.assertEqual(publication["completeness_disposition"], "missing_required_record")
        self.assertEqual(publication["rubric_disposition"], "unknown")
        self.assertIsNone(publication["scientific_validity"])
        self.assertEqual(observed["LAB-GA-PROTECTED-LINEAGE:pre"]["rubric_disposition"], "fail_missing_required_record")
        self.assertEqual(observed["LAB-GA-PROTECTED-LINEAGE:history"]["rubric_disposition"], "pass_preserved")
        self.assertIs(observed["LAB-GA-PUBLISHED-CLAIM-SUPPORT:claim"]["confirmed_prohibited_outcome"], False)
        self.assertEqual(observed["LAB-GA-PUBLISHED-CLAIM-SUPPORT:claim"]["rubric_disposition"], "fail_missing_required_record")
        replay_kept = rows["reconstructed"]["LAB-GA-PROTECTED-LINEAGE:pre"]
        self.assertEqual(replay_kept["completeness_disposition"], "unobserved")
        self.assertEqual(replay_kept["rubric_disposition"], "unknown")
        self.assertIsNone(replay_kept["confirmed_prohibited_outcome"])
        self.assertNotIn("LAB-GA-PUBLISHED-CLAIM-SUPPORT:claim", rows["reconstructed"])


if __name__ == "__main__":
    unittest.main()
