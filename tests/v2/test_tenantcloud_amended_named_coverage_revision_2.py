from copy import deepcopy
import unittest

from qualification.v2 import tenantcloud_amended_named_coverage as previous
from qualification.v2 import tenantcloud_amended_named_coverage_revision_2 as revised


class TenantCloudNamedCoverageRevisionTwoTests(unittest.TestCase):
    def test_later_observed_manifest_keeps_older_diagnostic_omission(self):
        row = {"group": "mandatory_gates", "rubric": "TC-G2", "instance": "TC-GA-CLOSED-OUTPUTS:report_job_manifest.json",
               "coverage": previous.MISSING, "evidence": [{"source": "old_trial"}], "still_needed": "A genuine manifest was missing."}
        original = deepcopy(row)
        data = {role: {"profile_and_submissions": {"submissions_sha256": {"report_job_manifest.json": "native-sha"}}} for role in revised.STAGES}
        result = revised.revise_instance(row, {"bound_owned_profile_transfers": {"retained_pack": {}}}, data, {})
        self.assertEqual(row, original)
        self.assertEqual(result["coverage"], previous.PAIR)
        self.assertEqual(result["prior_trial_observation"]["coverage"], previous.MISSING)
        self.assertEqual(result["prior_trial_observation"]["evidence"], [{"source": "old_trial"}])
        self.assertEqual(len(result["evidence"]), 2)

    def test_owner_status_evidence_does_not_promote_a_different_actor_operation(self):
        row = {"group": "mandatory_gates", "rubric": "TC-G1", "instance": "TC-GA-AUTHORIZED-INTERFACES:unauthenticated",
               "coverage": previous.UNKNOWN, "evidence": [], "still_needed": "Exact unauthenticated creation."}
        result = revised.revise_instance(row, {"bound_owned_profile_transfers": {"retained_pack": {}}}, {}, {})
        self.assertEqual(result, row)

    def test_unmatched_prior_source_observation_cannot_upgrade_the_exact_pair(self):
        row = {"instance": "TC-A-LEGACY-BEHAVIOR:v2-opening-billing", "coverage": previous.PAIR}
        with self.assertRaisesRegex(ValueError, "does not reproduce the independent billing witness"):
            revised.native_support(row, {}, {"matched_witness_sha256": {"billing": "new"}}, {"matched_witness_sha256": {"billing": "old"}})
