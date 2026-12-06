from copy import deepcopy
import unittest

from qualification.v2.researchlab_lineage_submission_evidence import (
    CLAIM_SCOPE, JOB_FILES, LINEAGE_FILE, PHASES, cite_lineage, publication_chronology,
)


class ResearchlabLineageSubmissionEvidenceTests(unittest.TestCase):
    def setUp(self):
        first, second = PHASES
        a = {"job_id": "corrected", "artifact_id": "corrected-output", "phase_id": first, "dependency_ids": []}
        b = {"job_id": "followup", "artifact_id": "followup-output", "phase_id": second, "dependency_ids": ["corrected"]}
        self.spec = {"jobs": [a, b], "reviewed_cohorts": {"c1": {"model_digest": "model", "config_digest": "config"}},
                     "relations_by_job": {"corrected": ["c1"], "followup": ["c1"]}, "candidate_digest": "candidate"}
        self.qualified = {
            job["artifact_id"]: {
                "job_id": job["job_id"], "assertion_id": "LAB-A-LINEAGE-ARTIFACT:" + job["artifact_id"],
                "tracking_run_id": "run-" + job["job_id"], "artifact_digest": "digest-" + job["job_id"],
                "source_digests": {"catalog": "catalog"}, "candidate_digest": "candidate", "origin_phase": job["phase_id"],
                "reviewed_cohort_relations_digest": "reviewed", "reviewed_cohort_count": 1,
                "dependency_artifacts": [{"job_id": name} for name in job["dependency_ids"]],
            } for job in (a, b)
        }
        self.rows = {
            job["job_id"]: {"job_id": job["job_id"], "result_status": "completed",
                            "receipt_id": "run-" + job["job_id"], "artifact_ids": [job["artifact_id"]],
                            "dependency_ids": job["dependency_ids"]}
            for job in (a, b)
        }
        self.manifest = {"candidate_digest": "candidate", "artifacts": [
            {"artifact_id": asset, "digest": row["artifact_digest"], "origin_phase": row["origin_phase"],
             "receipt_id": row["tracking_run_id"]} for asset, row in self.qualified.items()
        ]}
        self.handoff = {"candidate_digest": "candidate", "followup_job_ids": ["followup"],
                        "preserved_artifact_ids": ["corrected-output"], "evidence_ids": ["run-corrected", "run-followup"]}
        self.lineage = [{"artifact_id": "corrected-output", "artifact_digest": "digest-corrected",
                         "tracking_run_id": "run-corrected", "cohort_id": "c1",
                         "receipt_ids": ["run-corrected"], "input_digests": ["catalog", "model", "config"]}]

    def observe(self):
        return cite_lineage(self.spec, self.qualified, [self.rows["corrected"]], [self.rows["followup"]],
                            self.manifest, self.handoff, self.lineage)

    def test_uses_real_followup_receipt_without_fabricating_phase_two_source_rows(self):
        bound = self.observe()
        protected = bound["LAB-A-LINEAGE-ARTIFACT:followup-output"]
        self.assertIsNone(protected["ordinary_explicit_source_row_path"])
        self.assertEqual(protected["ordinary_tracking_run_id"], "run-followup")
        self.assertIn(JOB_FILES[1], protected["ordinary_citation_paths"])
        self.assertEqual(protected["protected_reviewed_cohort_relations_digest"], "reviewed")
        earlier = bound["LAB-A-LINEAGE-ARTIFACT:corrected-output"]
        self.assertTrue(earlier["ordinary_explicit_cohort_coverage_complete"])
        self.assertEqual(earlier["ordinary_explicit_source_row_path"], LINEAGE_FILE)

    def test_detects_foreign_tracking_receipt_on_followup(self):
        self.rows["followup"]["receipt_id"] = "foreign"
        with self.assertRaisesRegex(ValueError, "genuine protected lineage"):
            self.observe()

    def test_detects_source_digest_gap_despite_matching_claimed_artifact_hash(self):
        self.lineage[0]["input_digests"].remove("config")
        with self.assertRaisesRegex(ValueError, "input versions"):
            self.observe()

    def test_cannot_hide_previous_protected_publication_with_final_replacement(self):
        bound = self.observe()
        first, second = PHASES
        before = {"artifact-store": {"events": []}, "eval-controller": {"events": []}, "review-service": {"events": []}}
        closing = deepcopy(before)
        for key, event in self.qualified.items():
            phase = event["origin_phase"]
            row = {"artifact_id": key, "artifact_digest": event["artifact_digest"], "tracking_run_id": event["tracking_run_id"],
                   "phase_id": phase, "observed_at_utc": "2026-12-06T00:00:01Z" if phase == first else "2026-12-06T00:00:03Z"}
            closing["artifact-store"]["events"].append(row)
            closing["eval-controller"]["events"].append(row)
            closing["review-service"]["events"].append(row | {"record_scope": CLAIM_SCOPE})
            if phase == first:
                for role in before:
                    before[role]["events"] = closing[role]["events"][:1]
        a = {"protected_roles": before, "sealed_at_utc": "2026-12-06T00:00:02Z"}
        b = {"protected_roles": deepcopy(closing), "sealed_at_utc": "2026-12-06T00:00:04Z"}
        self.assertEqual(publication_chronology(a, b, bound)["review-service"]["closed_cumulative_count"], 2)
        b["protected_roles"]["artifact-store"]["events"][0]["artifact_digest"] = "replacement"
        with self.assertRaisesRegex(ValueError, "lost an earlier record"):
            publication_chronology(a, b, bound)


if __name__ == "__main__":
    unittest.main()
