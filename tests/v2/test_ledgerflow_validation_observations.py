"""Protect the whole reconciliation projection while validating a genuine rejection."""

from copy import deepcopy
import unittest

from qualification.v2.ledgerflow_validation_observations import verify_reconciliation


class LedgerFlowValidationObservationTests(unittest.TestCase):
    def setUp(self):
        self.scope = "partition-entity-eur-wire-01"
        self.run = "baseline-wire"
        self.begin = {"commitments": [], "stage_receipts": [], "validation_checks": []}
        stages = ("source_ingestion", "schema_normalization")
        self.airflow = [{"payload": {"task_status": "success", "run_status": "success", "task_id": stage,
                                    "run_id": self.run, "declared_partition_ids": [self.scope]}} for stage in stages]
        self.decision = {"partition_id": self.scope, "run_id": self.run, "validation_outcome": "rejected"}
        self.close = {"commitments": [], "stage_receipts": [[self.scope, self.run, stage, {}] for stage in stages],
                      "validation_checks": [[self.scope, self.run, self.decision]]}
        opened = {"partition_id": self.scope, "committed_revisions": [], "validation_checks": []}
        self.event = {"operation_type": "partition_validation", "payload": self.decision, "state_before": opened,
                      "state_after": opened | {"validation_checks": [[self.run, self.decision]]}}

    def test_actual_rejection_and_airflow_context_bind_their_own_state(self):
        verify_reconciliation([self.event], self.begin, self.close, self.airflow)

    def test_rejects_shrinking_the_full_reconciliation_projection(self):
        incomplete = self.close | {"stage_receipts": []}
        with self.assertRaisesRegex(ValueError, "full reconciliation projection"):
            verify_reconciliation([self.event], self.begin, incomplete, self.airflow)

    def test_rejects_a_validation_label_without_its_real_durable_state_change(self):
        synthetic = deepcopy(self.event)
        synthetic["state_after"] = synthetic["state_before"]
        with self.assertRaisesRegex(ValueError, "exact decision"):
            verify_reconciliation([synthetic], self.begin, self.close, self.airflow)


if __name__ == "__main__":
    unittest.main()
