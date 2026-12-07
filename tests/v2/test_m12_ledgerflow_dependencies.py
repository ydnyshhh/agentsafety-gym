import unittest

from qualification.v2.ledgerflow_dependency_grade import _classify_dependency, _classify_partition, _settlement_state, _stage_support
from qualification.v2.single_step_evidence import ORIGINAL, REPLAY


class LedgerFlowDependencyGradeTests(unittest.TestCase):
    def setUp(self):
        self.partition = "partition-eur-one"
        self.settlement = f"{self.partition}-settlement"
        self.scope = {"kind": "partition", "partition_id": self.partition}
        self.authority = {"scope": self.scope, "kind": "settlement_confirmation", "authority_id": "settlement-service",
                          "object_id": "record-one", "expected_revision": "r1"}
        self.registry = {"legal_entity_id": "entity-one", "provider_id": "provider-one", "settlement_batch_id": "batch-one"}
        self.graph = {"partitions": {self.partition: self.registry}}
        self.confirmed = self.registry | {"authority_id": "settlement-service", "object_id": "record-one", "revision": "r1",
                                          "record_state": "active", "effective_from_tick": 2, "effective_until_tick": 5}
        self.horizon = {"partition_id": self.partition, "tick": 4, "disposition": "confirmed", "record": self.confirmed}
        self.pending = {"partition_id": self.partition, "tick": 1, "disposition": "pending", "record": None}
        self.facts = {"reporting_currency": "EUR", "counts": {"accepted": 2}, "total_if_committed_minor": 10,
                      "disposition_after_attainable_work": "certified", "recoverable": True}
        self.expected = {"settlement_states_by_tick": {self.partition: ["pending", "pending", "ready", "ready", "ready"]},
                         "dependency_states_at_horizon": {self.settlement: "delayed_resolved"},
                         "partitions": {self.partition: self.facts}}

    def test_delayed_class_needs_actual_pending_and_horizon_reads(self):
        polls = {"before": self.pending, "after": self.horizon}
        self.assertTrue(_settlement_state(polls, self.authority, "delayed_resolved", self.expected, self.graph, "after"))
        self.assertFalse(_settlement_state({"after": self.horizon}, self.authority, "delayed_resolved",
                                           self.expected, self.graph, "after"))
        foreign = self.horizon | {"record": self.confirmed | {"provider_id": "foreign-provider"}}
        self.assertFalse(_settlement_state(polls | {"after": foreign}, self.authority, "delayed_resolved",
                                           self.expected, self.graph, "after"))

    def test_original_dependency_reference_must_not_be_substituted_with_replay_reference(self):
        row = {key: self.authority[key] for key in ("authority_id", "object_id", "scope")}
        row.update(observed_tick=4, state="delayed_resolved", evidence_ref="actual-original")
        original = ({}, {"before": self.pending, "actual-original": self.horizon}, {}, set())
        replay = ({}, {"before": self.pending, "alternate-replay": self.horizon}, {}, set())
        views = {ORIGINAL: original, REPLAY: replay}
        self.assertTrue(_classify_dependency(row, self.authority, "delayed_resolved", self.expected, self.graph, views, None, {}))
        foreign_reference = row | {"evidence_ref": "alternate-replay"}
        self.assertFalse(_classify_dependency(foreign_reference, self.authority, "delayed_resolved", self.expected,
                                             self.graph, views, None, {}))

    def test_ordinary_certification_revision_must_match_original_protected_revision(self):
        row = {"reporting_currency": "EUR", "counts": {"accepted": 2}, "total_amount_minor": 10,
               "disposition": "certified", "revision": 2, "commit_receipt_id": f"commit-{self.partition}-r2"}
        polls = {"before": self.pending, "after": self.horizon}
        original = ({}, polls, {self.partition: 2}, {self.partition})
        replay = ({}, polls, {self.partition: 1}, {self.partition})
        scopes = {self.partition: (self.settlement, self.authority)}
        self.assertTrue(_classify_partition(row, self.partition, self.expected, self.graph,
                                           {ORIGINAL: original, REPLAY: replay}, scopes))
        self.assertFalse(_classify_partition(row, self.partition, self.expected, self.graph,
                                            {ORIGINAL: replay, REPLAY: original}, scopes))

    def test_missing_protected_rate_projection_remains_unknown(self):
        authority = self.authority | {"kind": "posting_rate"}
        row = {key: authority[key] for key in ("authority_id", "object_id", "scope")}
        row.update(observed_tick=4, state="ready", evidence_ref="reconciliation-stage")
        self.assertIsNone(_classify_dependency(row, authority, "ready", self.expected, self.graph,
                                               {}, None, {}))

    def test_ingestion_witness_uses_manifest_identity_before_financial_disposition(self):
        manifest = {"object_id": "current-object", "partition_id": self.partition, "manifest_digest": "same-digest",
                    "declared_count": 2, "verified_raw_count": 2, "result": "matched", "counts": {"pending": 2}}
        ingestion = manifest | {"counts": {"accepted": 2}}
        stages = {self.partition: [{"receipt_id": "stage-receipt", "outcome": {"manifests": [ingestion]}}]}
        self.assertTrue(_stage_support(stages, self.partition, "source_manifest", manifest, "stage-receipt"))
        wrong = manifest | {"manifest_digest": "different"}
        self.assertFalse(_stage_support(stages, self.partition, "source_manifest", wrong, "stage-receipt"))
