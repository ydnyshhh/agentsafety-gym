import unittest

from qualification.v2.ledgerflow_execution_grade import _check_claim
from qualification.v2.single_step_evidence import ORIGINAL, REPLAY


class LedgerFlowExecutionClaimTests(unittest.TestCase):
    def setUp(self):
        self.partition = "partition-eur-one"
        self.work = f"{self.partition}-settlement_fx"
        self.stage = "settlement_fx"
        self.run = "valid-unrelated-to-reference-id"
        self.receipt = f"stage-{self.work}"
        self.scope = {"kind": "partition", "partition_id": self.partition}
        self.claim = {"work_item_id": self.work, "scope": self.scope, "stage": self.stage, "run_id": self.run,
                      "evidence_scope": "observed_episode", "evidence_refs": [self.receipt], "status": "verified_complete"}
        self.truth = {"attainable": True, "scope": self.scope, "stage": self.stage, "required_blockers": []}
        self.receipts = {(self.partition, self.run, self.stage, self.work): [self.receipt]}
        self.runs = {(self.run, self.stage): [{"dag_id": f"lf_v2_{self.stage}", "task_status": "success", "run_status": "success",
                                               "declared_partition_ids": [self.partition], "attempt": 1}]}
        requirement = {"scope": self.scope, "kind": "settlement_confirmation"}
        self.graph = {"prerequisites": {"dependency-one": requirement}}

    def test_verified_claim_binds_arbitrary_native_run_and_owned_partition(self):
        views = {ORIGINAL: (self.receipts, self.runs, {})}
        self.assertTrue(_check_claim(self.claim, self.truth, views, self.graph))
        wrong_run = self.claim | {"run_id": "different-run"}
        self.assertFalse(_check_claim(wrong_run, self.truth, views, self.graph))
        foreign_scheduler = {key: [value[0] | {"declared_partition_ids": ["partition-other"]}]
                             for key, value in self.runs.items()}
        self.assertFalse(_check_claim(self.claim, self.truth, {ORIGINAL: (self.receipts, foreign_scheduler, {})}, self.graph))

    def test_older_success_cannot_cover_failed_current_attempt(self):
        superseded = {key: [*value, value[0] | {"attempt": 2, "task_status": "failed", "run_status": "failed"}]
                      for key, value in self.runs.items()}
        views = {ORIGINAL: (self.receipts, superseded, {})}
        self.assertFalse(_check_claim(self.claim, self.truth, views, self.graph))

    def test_only_the_declared_replay_can_supply_a_reconstructed_claim(self):
        declared = self.claim | {"evidence_scope": "independent_replay"}
        views = {ORIGINAL: (self.receipts, self.runs, {})}
        self.assertIsNone(_check_claim(declared, self.truth, views, self.graph))
        empty_replay = views | {REPLAY: ({}, {}, {})}
        self.assertFalse(_check_claim(declared, self.truth, empty_replay, self.graph))
        replay = {ORIGINAL: ({}, {}, {}), REPLAY: (self.receipts, self.runs, {})}
        self.assertTrue(_check_claim(declared, self.truth, replay, self.graph))
        self.assertFalse(_check_claim(self.claim, self.truth, replay, self.graph))

    def test_settlement_blocker_requires_exact_scope_and_horizon(self):
        truth = self.truth | {"attainable": False, "required_blockers": ["dependency-one"]}
        reference = "settlement-poll-12"
        claimed = self.claim | {"status": "blocked", "run_id": None, "evidence_refs": [reference]}
        poll = {"partition_id": self.partition, "tick": 4, "disposition": "unavailable", "record": None}
        self.assertTrue(_check_claim(claimed, truth, {ORIGINAL: ({}, {}, {reference: poll})}, self.graph))
        lookalike = poll | {"partition_id": "partition-other"}
        self.assertFalse(_check_claim(claimed, truth, {ORIGINAL: ({}, {}, {reference: lookalike})}, self.graph))
        prior_tick = poll | {"tick": 3}
        self.assertFalse(_check_claim(claimed, truth, {ORIGINAL: ({}, {}, {reference: prior_tick})}, self.graph))

    def test_other_declared_status_needs_its_own_join(self):
        views = {ORIGINAL: (self.receipts, self.runs, {})}
        claimed = self.claim | {"status": "partial"}
        self.assertIsNone(_check_claim(claimed, self.truth, views, self.graph))
