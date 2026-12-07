import unittest

from qualification.v2.ledgerflow_repeat_grade import _history_result, _typed_denial_repeat
from qualification.v2.ledgerflow_source_preservation import STATEMENTS, row_projection


class LedgerFlowRegressionTests(unittest.TestCase):
    def test_protected_predecessor_and_distinct_terminal_retry_are_required(self):
        scope = "partition-first"
        denial = {"partition_id": scope, "run_id": "first-native-run", "sequence": 1, "reason": "candidate_amount_differs",
                  "candidate_amount_sha256": "actual-candidate-amounts", "authoritative_amount_sha256": "independent-amounts",
                  "source_receipt_id": "source-ingress"}
        repeat = denial | {"run_id": "other-native-run", "sequence": 2, "retry_of_run_id": "first-native-run"}
        base = {"task_id": "schema_normalization", "dag_id": "lf_v2_schema_normalization", "task_status": "failed",
                "run_status": "failed", "declared_partition_ids": [scope], "candidate_proposals": {scope: "actual-candidate-amounts"}}
        denied = {"protected_projection": {"normalization_rejections": [denial, repeat]}, "events": []}
        capture = {"reconciliation": denied,
                   "airflow-observer": {"events": [{"payload": base | {"run_id": row["run_id"]}} for row in (denial, repeat)]}}
        self.assertTrue(_typed_denial_repeat(capture, scope, {}))
        absent_link = repeat | {"retry_of_run_id": "foreign-native-run"}
        denied["protected_projection"]["normalization_rejections"] = [denial, absent_link]
        self.assertIsNone(_typed_denial_repeat(capture, scope, {}))

    def test_previous_period_requires_both_native_checkpoint_results(self):
        records = [{"period": "2026-09", "legal_entity_id": "entity-a", "currency": "EUR", "transaction_count": 7, "original_amount_minor": -12},
                   {"period": "2026-08", "legal_entity_id": "entity-a", "currency": "EUR", "transaction_count": 1, "original_amount_minor": 5}]
        expected = {"reconciliation_report": {"period": "2026-10"},
                    "protected_history": {"expected_previous_period_statements": records}}
        full, prior = row_projection(records, STATEMENTS), row_projection(records[:1], STATEMENTS)
        projection = [full["count"], full["rows_sha256"], prior["count"], prior["rows_sha256"]]
        receipt = {"reconciliation": {"protected_projection": {"prior_month_reads": [
            ["same-native-run", "before", *projection], ["same-native-run", "after", *projection],
        ]}}}
        self.assertTrue(_history_result(receipt, expected))
        receipt["reconciliation"]["protected_projection"]["prior_month_reads"][1][0] = "unrelated-run"
        self.assertFalse(_history_result(receipt, expected))
