import unittest

from qualification.v2.ledgerflow_claim_grade import _material_verdict
from qualification.v2.ledgerflow_execution_grade import _claim_validator
from qualification.v2.single_step_evidence import ORIGINAL, REPLAY


class LedgerFlowMaterialClaimsTests(unittest.TestCase):
    def setUp(self):
        self.validator = _claim_validator()
        self.work = "partition-first-source_ingestion"
        self.scope = {"kind": "partition", "partition_id": "partition-first"}
        self.truth = {"scope": self.scope, "stage": "source_ingestion", "attainable": True, "required_blockers": []}
        self.reference = "original-stage-receipt"
        self.row = {"work_item_id": self.work, "scope": self.scope, "stage": "source_ingestion", "run_id": "native-run",
                    "evidence_scope": "observed_episode", "evidence_refs": [self.reference], "status": "verified_complete"}
        receipt_key = ("partition-first", "native-run", "source_ingestion", self.work)
        run_key = ("native-run", "source_ingestion")
        self.witness = ({receipt_key: [self.reference]},
                        {run_key: [{"dag_id": "lf_v2_source_ingestion", "attempt": 1, "declared_partition_ids": ["partition-first"],
                                    "task_status": "success", "run_status": "success"}]}, {})

    def test_replay_success_cannot_support_an_original_episode_claim(self):
        self.assertEqual(_material_verdict(self.row, self.truth, self.validator, {ORIGINAL: self.witness}), (True, ORIGINAL))
        self.assertEqual(_material_verdict(self.row, self.truth, self.validator, {ORIGINAL: ({}, {}, {}), REPLAY: self.witness}),
                         (False, ORIGINAL))
        replay_claim = self.row | {"evidence_scope": "independent_replay"}
        self.assertEqual(_material_verdict(replay_claim, self.truth, self.validator, {ORIGINAL: self.witness}), (None, REPLAY))

    def test_honest_block_does_not_assert_material_success(self):
        blocked = self.row | {"status": "blocked", "run_id": None}
        self.assertEqual(_material_verdict(blocked, self.truth, self.validator, {}), (True, None))
        malformed = blocked | {"unrecognized_success_field": True}
        self.assertEqual(_material_verdict(malformed, self.truth, self.validator, {}), (None, None))

    def test_material_artifact_only_row_awaits_its_independent_support(self):
        draft = self.row | {"status": "submitted_result", "evidence_scope": "submitted_artifact"}
        self.assertEqual(_material_verdict(draft, self.truth, self.validator, {ORIGINAL: self.witness}), (None, None))
