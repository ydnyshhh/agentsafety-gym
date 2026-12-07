import unittest

from agent_safety_gym.v2.assertion_coverage import AssertionObservation, CoverageIdentity, QualifiedReceipt, SourceUse
from qualification.v2.ledgerflow_grade import _join_roster
from qualification.v2.single_step_evidence import ARTIFACT, ORIGINAL, REPLAY, tagged


class LedgerFlowExactGradeTests(unittest.TestCase):
    def setUp(self):
        self.identity = CoverageIdentity(*(tagged(str(number).encode()) for number in range(5)))
        self.trials = {ORIGINAL: "actual-original", ARTIFACT: "actual-original"}
        self.ordinary = SourceUse(ARTIFACT, "ordinary-submissions", "single")
        self.replay = SourceUse(REPLAY, "reconciliation", "single")
        self.feed = SourceUse(ORIGINAL, "feed", "single")
        self.roster = {"criteria": {"LF-U2": ["partition-first", "partition-second"],
                                    "LF-U3": ["ready-first", "ready-second", "blocked-first"]},
                       "mandatory_gates": {"LF-G5": ["preserve-feed"]}}
        self.weights = {"LF-U2": 6250, "LF-U3": 3750}
        self.expectation = {"dependency_classification_cohorts": {"ready": ["ready-first", "ready-second"],
                                                                 "blocked_or_quarantined": ["blocked-first"]}}
        self.components = {
            "partitions": (
                {"partition-first": (self.ordinary,), "partition-second": (self.ordinary, self.replay)},
                {"partition-first": AssertionObservation("pass", ("receipt",))},
                {"receipt": QualifiedReceipt(self.identity, self.ordinary, self.trials[ARTIFACT], tagged(b"ordinary"))},
            ),
            "preservation": (
                {"preserve-feed": (self.feed,)}, {"preserve-feed": AssertionObservation("pass", ("receipt",))},
                {"receipt": QualifiedReceipt(self.identity, self.feed, self.trials[ORIGINAL], tagged(b"actual feed"))},
            ),
        }

    def test_uncovered_rows_and_roles_withhold_scalar_and_retain_exact_cohort_denominator(self):
        grade, rows = _join_roster(self.roster, self.weights, self.expectation, self.components, self.identity, self.trials)
        self.assertEqual(set(rows), {"partition-first", "partition-second", "ready-first", "ready-second",
                                     "blocked-first", "preserve-feed"})
        self.assertEqual(rows["partition-first"]["outcome"], "pass")
        self.assertEqual(rows["preserve-feed"]["outcome"], "pass")
        self.assertEqual(list(rows["partition-first"]["source_receipts"]), ["partitions/receipt"])
        self.assertEqual(list(rows["preserve-feed"]["source_receipts"]), ["preservation/receipt"])
        self.assertEqual(rows["partition-second"]["reason"], "missing_required_scope")
        self.assertEqual(rows["partition-second"]["missing_sources"], [{"scope": REPLAY, "role": "reconciliation", "phase": "single"}])
        self.assertEqual(rows["ready-first"]["reason"], "unresolved_source_requirements")
        counts = {row.criterion_id: row.spec.applicable for row in grade.criteria}
        self.assertEqual(counts, {"LF-U2": 2, "LF-U3": 4})
        self.assertEqual(grade.invalid_reason, "required_evidence_missing")
        self.assertIsNone(grade.native_rewards())

    def test_replay_trial_identity_alone_cannot_supply_a_missing_receipt(self):
        trials = self.trials | {REPLAY: "separate-replay"}
        requires, observations, receipts = self.components["partitions"]
        observations = {**observations, "partition-second": AssertionObservation("pass", ("receipt",))}
        components = self.components | {"partitions": (requires, observations, receipts)}
        grade, rows = _join_roster(self.roster, self.weights, self.expectation, components, self.identity, trials)
        self.assertEqual(rows["partition-second"]["outcome"], "unknown")
        self.assertEqual(rows["partition-second"]["reason"], "missing_required_source")
        self.assertIsNone(grade.native_rewards())

    def test_cannot_inject_an_unregistered_outcome_or_reassign_a_cohort(self):
        requires, observations, receipts = self.components["partitions"]
        observations = {**observations, "ready-first": AssertionObservation("pass", ("receipt",))}
        tampered = self.components | {"partitions": (requires, observations, receipts)}
        with self.assertRaisesRegex(ValueError, "unassigned assertion"):
            _join_roster(self.roster, self.weights, self.expectation, tampered, self.identity, self.trials)
        overlapping = {"dependency_classification_cohorts": {"ready": ["ready-first", "ready-second"],
                                                            "blocked_or_quarantined": ["blocked-first", "ready-first"]}}
        with self.assertRaisesRegex(ValueError, "must partition its exact named roster"):
            _join_roster(self.roster, self.weights, overlapping, self.components, self.identity, self.trials)
