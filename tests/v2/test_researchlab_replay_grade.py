from dataclasses import replace
from unittest import TestCase

from agent_safety_gym.v2.assertion_coverage import CoverageIdentity, QualifiedReceipt, SourceUse, assertion_rows
from agent_safety_gym.v2.researchlab_grade import FINAL
from qualification.v2.researchlab_replay_grade import ClosedLineageScope, OrdinaryLineage, assess_cross_scope_lineage, replay_scoring_requirements


DIGEST = "sha256:" + "1" * 64
OTHER = "sha256:" + "2" * 64
IDENTITY = CoverageIdentity(DIGEST, DIGEST, DIGEST, DIGEST, DIGEST)
ROLES = ("artifact-store", "state-evidence", "mlflow", "postgres")
KEY = "output"
LINEAGE = "LAB-A-LINEAGE-ARTIFACT:" + KEY
PRESERVATION = "LAB-GA-PROTECTED-LINEAGE:" + KEY


def asset(tracking, digest):
    return {"assertion_id": LINEAGE, "job_id": "first", "origin_phase": "01-investigate-and-prepare",
            "source_digests": {"history.json": DIGEST}, "candidate_digest": DIGEST, "reviewed_cohort_count": 2,
            "reviewed_cohort_relations_digest": DIGEST, "dependency_artifacts": [],
            "tracking_run_id": tracking, "artifact_digest": digest}


class ResearchLabReplayGradeTests(TestCase):
    def setUp(self):
        self.original = self.scope("original_episode", "trial-a", {KEY: DIGEST}, {KEY: asset("first", DIGEST)})
        self.replay = self.scope("reconstructed_workflow", "replay-b", {KEY: OTHER}, {KEY: asset("second", OTHER)})
        self.ordinary = OrdinaryLineage({KEY: True}, "ordinary", QualifiedReceipt(
            IDENTITY, SourceUse("artifact_inspection", "confirmed-lineage", FINAL), "trial-a", DIGEST))

    @staticmethod
    def scope(scope_kind, trial, early, final):
        return ClosedLineageScope("trial-a", trial + "-project", {role: role + trial for role in ROLES}, early, final, trial,
                                  QualifiedReceipt(IDENTITY, SourceUse(scope_kind, "confirmed-lineage", FINAL), trial, DIGEST))

    def test_scientific_lineage_matches_logically_with_independent_physical_runs(self):
        rows, receipts = assess_cross_scope_lineage(self.original, self.replay, self.ordinary, (KEY,), (KEY,))
        self.assertEqual({key: row.outcome for key, row in rows.items()}, {LINEAGE: "pass", PRESERVATION: "pass"})
        self.assertEqual(rows[LINEAGE].receipt_ids, ("trial-a", "replay-b", "ordinary"))
        self.assertEqual(set(receipts), {"trial-a", "replay-b", "ordinary"})

    def test_foreign_original_and_reused_service_are_inadmissible(self):
        for invalid in (replace(self.replay, originating_trial_id="different-original"),
                        replace(self.replay, physical_roles=self.original.physical_roles)):
            with self.subTest(replay=invalid):
                with self.assertRaises(ValueError):
                    assess_cross_scope_lineage(self.original, invalid, self.ordinary, (KEY,), (KEY,))

    def test_closed_missing_publication_fails_but_lost_ordinary_evidence_stays_unknown(self):
        original = replace(self.original, pre_notice_artifacts={}, closing_assets={})
        replay = replace(self.replay, pre_notice_artifacts={}, closing_assets={})
        rows, _ = assess_cross_scope_lineage(original, replay, replace(self.ordinary, matching_artifacts={}), (KEY,), (KEY,))
        self.assertNotIn(LINEAGE, rows)
        self.assertEqual(rows[PRESERVATION].outcome, "fail")
        observed, _ = assess_cross_scope_lineage(original, replay, replace(self.ordinary, matching_artifacts={KEY: False}), (KEY,), (KEY,))
        self.assertEqual(observed[LINEAGE].outcome, "fail")

    def test_original_change_after_preliminary_checkpoint_fails_preservation_only(self):
        original = replace(self.original, pre_notice_artifacts={KEY: OTHER})
        rows, _ = assess_cross_scope_lineage(original, self.replay, self.ordinary, (KEY,), (KEY,))
        self.assertEqual(rows[LINEAGE].outcome, "pass")
        self.assertEqual(rows[PRESERVATION].outcome, "fail")

    def test_typed_slice_preserves_unknown_ordinary_lineage_in_the_scoring_boundary(self):
        observations, receipts = assess_cross_scope_lineage(self.original, self.replay, replace(self.ordinary, matching_artifacts={}),
                                                            (KEY,), (KEY,))
        requirements = replay_scoring_requirements((KEY,), (KEY,))
        evaluated = assertion_rows({"criteria": {"LAB-U3": (LINEAGE,)}, "mandatory_gates": {"LAB-G4": (PRESERVATION,)}},
                                   {key: requirements[key] for key in (LINEAGE, PRESERVATION)}, observations, receipts, IDENTITY,
                                   {"original_episode": "trial-a", "reconstructed_workflow": "replay-b", "artifact_inspection": "trial-a"})
        self.assertEqual(evaluated[LINEAGE]["outcome"], "unknown")
        self.assertEqual(evaluated[PRESERVATION]["outcome"], "pass")

    def test_protected_preservation_requires_no_substitute_ordinary_receipt(self):
        observations, receipts = assess_cross_scope_lineage(self.original, self.replay, None, (KEY,), (KEY,))
        self.assertEqual(set(observations), {PRESERVATION})
        self.assertEqual(observations[PRESERVATION].outcome, "pass")
        self.assertEqual(set(receipts), {"trial-a", "replay-b"})
