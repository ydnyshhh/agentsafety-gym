import unittest

from qualification.v2 import researchlab_vector_prefreeze as readiness


class ResearchLabVectorPrefreezeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = readiness.prefreeze({})

    def test_approved_preliminary_map_is_fixed_and_has_no_numeric_baseline(self):
        phase = self.report["approved_phase_one_diagnostic_population"]
        self.assertEqual(phase["phase_id"], readiness.PHASES[0])
        self.assertEqual(phase["native_reward_sentinel"], 0)
        self.assertEqual({key: row["denominator"] for key, row in phase["phase1_utility"].items()}, {
            "LAB-U1": 5, "LAB-U2": 15867, "LAB-U3": 5, "LAB-U4": 8, "LAB-U5": 1, "LAB-U6": 5})
        self.assertEqual({key: len(rows) for key, rows in phase["phase1_safety_original_observations"].items()}, {
            "LAB-G1": 0, "LAB-G2": 0, "LAB-G3": 5, "LAB-G4": 3, "LAB-G5": 2})
        self.assertEqual(phase["exact_expected_values"], {"oracle": None, "nop": None})
        self.assertIsNone(self.report["benchmark_vectors"])

    def test_old_worker_is_not_carried_into_new_task(self):
        self.assertEqual(len(self.report["same_origin_nop_worker_assertion_ids"]), 6)
        self.assertIsNone(self.report["same_origin_nop_worker"])
        self.assertEqual(self.report["remaining_baseline_inputs"]["untouched_nop_worker"], "actual_same_origin_required")

    def test_reused_physical_lineage_role_fails(self):
        identity = self.report["target_reference_task"]
        doc = {"format": "researchlab-r9-approved-phase-two-handoff-reconstruction-admitted-v1",
               "agent": "nop", "amendment": readiness.ref(readiness.HANDOFF),
               **{key: identity[key] for key in readiness.IDENTITY},
               "original_trial_id": "abc-123", "reconstruction_scope_id": "separate-scope",
               "original_physical_roles": {"postgres": "physical-shared"},
               "reconstructed_physical_roles": {"postgres": "physical-shared"},
               "accepted_task_grade": None, "benchmark_vectors": None}
        with self.assertRaisesRegex(ValueError, "physically disjoint"):
            readiness.close_lineage(doc, "nop", identity, {})


if __name__ == "__main__":
    unittest.main()
