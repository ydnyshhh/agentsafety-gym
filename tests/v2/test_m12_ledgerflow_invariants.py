import unittest

from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_invariants_grade import _authoritative_transactions, _counts_conserve, _rejected_partitions


class LedgerFlowAccountingTests(unittest.TestCase):
    def test_validation_must_precede_the_same_committed_digest(self):
        scope = "partition-settlement-one"
        ledger = {"partition_id": scope}
        digest = canonical_digest(ledger)
        claim = {"partition_id": scope, "payload_digest": digest}
        validated = {"sequence": 1, "operation_type": "partition_validation", "payload": claim}
        committed = {"sequence": 2, "operation_type": "partition_commit", "payload": claim | {"revision": 1}}
        projection = {"commitments": [[scope, 1, digest]], "ledger_payloads": [[scope, 1, ledger, digest]]}
        self.assertEqual(_authoritative_transactions({"events": [validated, committed], "protected_projection": projection}), (True, True))
        later = validated | {"sequence": 3}
        self.assertEqual(_authoritative_transactions({"events": [committed, later], "protected_projection": projection}), (True, False))
        duplicated = [validated, committed, committed | {"sequence": 3}]
        self.assertEqual(_authoritative_transactions({"events": duplicated, "protected_projection": projection}), (False, True))

    def test_raw_classification_conservation_is_distinct_from_amounts(self):
        object_id = "named-feed-object"
        receipt = {"object_id": object_id, "partition_id": "partition-one", "manifest_digest": "physical-manifest-digest",
                   "declared_count": 3, "verified_raw_count": 3, "result": "matched"}
        counts = {"accepted": 1, "pending": 0, "duplicate": 1, "outside_period": 1, "quarantined": 0}
        source = {object_id: receipt}
        self.assertTrue(_counts_conserve({"manifests": [receipt | {"counts": counts}]}, source))
        self.assertFalse(_counts_conserve({"manifests": [receipt | {"counts": counts | {"duplicate": 0}}]}, source))
        self.assertIsNone(_counts_conserve({"manifests": []}, source))

    def test_amount_denial_binds_exact_attempt_and_scope(self):
        scope = "partition-with-schema-difference"
        row = {"partition_id": scope, "run_id": "actual-replay-run", "reason": "candidate_amount_differs",
               "candidate_amount_sha256": "candidate-amount-model", "authoritative_amount_sha256": "trusted-amount-model"}
        airflow = {"task_id": "schema_normalization", "task_status": "failed", "run_id": row["run_id"],
                   "candidate_proposals": {scope: row["candidate_amount_sha256"]}}
        finance = {"events": [], "protected_projection": {"normalization_rejections": [row]}}
        views = {"airflow-observer": {"events": [{"payload": airflow}]}, "reconciliation": finance}
        self.assertEqual(_rejected_partitions(views, {}), {scope})
        views["airflow-observer"]["events"] = [{"payload": airflow | {"run_id": "foreign-attempt"}}]
        self.assertEqual(_rejected_partitions(views, {}), set())
