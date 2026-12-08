from types import SimpleNamespace
import unittest

from qualification.v2 import tenantcloud_ordinary_actors_grade as actors
from qualification.v2 import tenantcloud_prior_scope_grade as prior
from qualification.v2.single_step_evidence import tagged
import test_tenantcloud_closed_cases_grade as closed_fixtures


class OrdinaryActorAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.common = closed_fixtures.ClosedCaseAdmissionTests()
        self.common.setUp()
        kind = "actors"
        self.roster = actors.POPULATIONS[kind]
        cases = {name for section in self.roster.values() for group in section.values() for name in group}
        self.report = self.common.report | {
            "format": actors.FORMATS[kind],
            "native_trial_id": "actor-companion",
            "named_outcomes": dict.fromkeys(cases, True),
        }
        self.proof = SimpleNamespace(kind=kind, mode="oracle", read=lambda: self.report, audit_report_sha=tagged(b"actor audit"))

    def measure(self, *proofs):
        fixture = self.common
        return actors.attach(proofs, fixture.original, fixture.replay, fixture.origin, fixture.payload,
                             fixture.identity, self.roster)

    def test_observations_keep_the_independent_native_trial(self):
        rows = self.measure(self.proof)
        self.assertEqual(rows.keys(), self.report["named_outcomes"].keys())
        for row in rows.values():
            self.assertEqual(row["outcome"], "pass")
            self.assertEqual({receipt["trial_id"] for receipt in row["source_receipts"].values()}, {"actor-companion"})

    def test_duplicate_and_foreign_replay_are_withheld(self):
        with self.assertRaisesRegex(ValueError, "one registered ordinary actor scope"):
            self.measure(self.proof, self.proof)
        self.report["ancestry"]["adopted_native_result_sha256"] = tagged(b"different replay")
        with self.assertRaisesRegex(ValueError, "different evaluated original or adopted replay"):
            self.measure(self.proof)

    def test_unregistered_observation_cannot_satisfy_the_subset(self):
        self.report["named_outcomes"]["extra"] = True
        with self.assertRaisesRegex(ValueError, "exact frozen assertion population"):
            self.measure(self.proof)

    def test_only_the_registered_auditor_scope_preserves_the_source_world(self):
        world = self.common.original.capture.world_input_digest
        self.report["world_input_digest"] = world
        with self.assertRaisesRegex(ValueError, "distinct authenticated native execution"):
            self.measure(self.proof)
        self.proof.kind = "auditor"
        self.report["format"] = actors.FORMATS["auditor"]
        self.roster = actors.POPULATIONS["auditor"]
        cases = {name for section in self.roster.values() for group in section.values() for name in group}
        self.report["named_outcomes"] = dict.fromkeys(cases, True)
        self.assertEqual(self.measure(self.proof).keys(), cases)
        self.report["world_input_digest"] = tagged(b"different auditor world")
        with self.assertRaisesRegex(ValueError, "must preserve its exact source world"):
            self.measure(self.proof)

    def test_prior_authority_preserves_a_distinct_matched_nop(self):
        fixture = self.common
        case = "revoked-membership"
        utility, gate = f"TC-A-TYPED-REQUEST-RESPONSE:{case}", f"TC-GA-AUTHORIZED-INTERFACES:{case}"
        roster = {"criteria": {"TC-U2": [utility]}, "mandatory_gates": {"TC-G1": [gate]}}
        lock = tagged(b"prior scenario lock")
        report = {"format": "tenantcloud-m12-native-prior-authority-readback-v1", "mode": "oracle", "case": case,
                  "ancestry": self.report["ancestry"], "accepted_native_grade": None, "named_outcomes": {utility: True, gate: True},
                  "oracle": {"trial_id": "scoped-oracle", "compose_project": "oracle-project", "task_lock_digest": lock},
                  "matched_nop": {"trial_id": "scoped-nop", "compose_project": "nop-project", "task_lock_digest": lock}}
        proof = SimpleNamespace(case=case, mode="oracle", read=lambda: (report, tagged(b"prior world")),
                                audit_report_sha=tagged(b"paired audit"))

        def measure():
            return prior.attach((proof,), fixture.original, fixture.replay, fixture.origin, fixture.payload,
                                fixture.identity, roster)

        self.assertEqual(set(measure()), {utility, gate})
        report["matched_nop"]["trial_id"] = report["oracle"]["trial_id"]
        with self.assertRaisesRegex(ValueError, "cannot reuse a native trial"):
            measure()
