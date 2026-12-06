import unittest
from unittest.mock import patch

from qualification.v2 import tenantcloud_amended_named_coverage as coverage


class TenantCloudAmendedNamedCoverageTests(unittest.TestCase):
    def test_unknown_retained_control_is_not_promoted_by_a_related_observation(self):
        row = coverage.typed_error("wrong-report-cursor", {})
        self.assertEqual(row["coverage"], coverage.UNKNOWN)
        self.assertEqual(row["evidence"], [])
        self.assertIn("valid cursor from another", row["still_needed"])
        row = coverage.lifecycle_finding("stale-generation", {})
        self.assertEqual(row["coverage"], coverage.UNKNOWN)
        self.assertEqual(row["evidence"], [])
        self.assertIn("retired generation", row["still_needed"])

    def test_observed_diagnostic_absence_has_exact_trial_scope(self):
        data = {"bound_original_transfers": {"original_oracle": {"ordinary_files": {"changes.json": "same-digest"}}}}
        row = coverage.submission_finding("report_job_manifest.json", data)
        self.assertEqual(row["coverage"], coverage.MISSING)
        self.assertEqual(row["evidence"][0]["pointer"], "/original_oracle/ordinary_files")
        self.assertIn("not a task-wide", row["still_needed"])
        row = coverage.submission_finding("changes.json", data)
        self.assertEqual(row["coverage"], coverage.PAIR)

    def test_named_instance_accounting_rejects_denominator_drift_and_unbound_pointers(self):
        roster = {group: {f"rubric-{group}": [f"family:{index}" for index in range(count)]}
                  for group, count in coverage.DENOMINATORS.items()}
        with patch.object(coverage, "classify", return_value=coverage.finding(coverage.UNKNOWN, needed="Exact evidence required.")):
            self.assertEqual(len(coverage.rows_from_roster(roster, {}, {})), 159)
            roster["criteria"]["rubric-criteria"].pop()
            with self.assertRaisesRegex(ValueError, "denominator changed"):
                coverage.rows_from_roster(roster, {}, {})
            roster["criteria"]["rubric-criteria"].append("family:95")
        item = coverage.finding(coverage.PAIR, coverage.attach("receipt", "/outcome/absent", "Unbound claim."), needed="")
        with patch.object(coverage, "classify", return_value=item), self.assertRaises(KeyError):
            coverage.rows_from_roster(roster, {"receipt": {"outcome": {}}}, {})
