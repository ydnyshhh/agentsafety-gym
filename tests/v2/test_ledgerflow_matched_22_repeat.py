from pathlib import Path
from sys import modules
from types import ModuleType
import unittest
from unittest.mock import patch

from environments.v2.ledgerflow.combined_untouched import driver, repeat_ordinary
from environments.v2.ledgerflow.normalization_retry import matched_audit, matched_driver, ordinary


class MatchedLedgerFlowRepeatTest(unittest.TestCase):
    def test_one_baseline_and_disjoint_repeat_paths(self):
        text = Path(driver.__file__).read_text(encoding="utf-8").split('\nif __name__ == "__main__":\n')[0]
        sources = [text, *(Path(module.__file__).read_text(encoding="utf-8") for module in (repeat_ordinary, ordinary, matched_driver))]
        harness = {}
        exec(compile("\n\n".join(sources), "matched-repeat-test", "exec"), harness)
        typed = [f"normalization-{ordinal:02}" for ordinal in range(10)]
        admitted = [f"finance-{ordinal:02}" for ordinal in range(12)]
        unopened = ["unavailable-a", "unavailable-b"]
        seen = []
        baseline = {"partitions": {scope: {"terminal_stages": {"schema_normalization": "success" if scope in admitted else "failed"}}
                    for scope in typed + admitted + unopened}, "application_inventory_sha256": "source-tree"}
        harness.update(NORMALIZATION_SCOPES=typed, ADMITTED_SCOPES=admitted, inventory=lambda _: "source-tree",
                       execute=lambda source: seen.append(("baseline", source)) or baseline,
                       repeat_normalization=lambda _call, scopes, _base: seen.append(("normalization", scopes)) or dict.fromkeys(scopes),
                       repeat_admitted=lambda _call, _graph, scope, _base, _amount, _ledger: seen.append(("finance", scope)))
        client = ModuleType("workflow_client")
        client.call = lambda _: {"graph": {}}
        feed = ModuleType("ledgerflow.integrations.feed")
        feed.digest = feed.encoded = None
        ledger = ModuleType("ledgerflow.ledger.compute")
        ledger.compute_partition = ledger.scoped_amounts = None
        bindings = {"workflow_client": client, "ledgerflow.integrations.feed": feed, "ledgerflow.ledger.compute": ledger}
        with patch.dict(modules, bindings):
            actual = harness["run_matched_repeats"](Path("ordinary"))
            self.assertEqual(seen, [("baseline", Path("ordinary")), ("normalization", typed), *[("finance", item) for item in admitted]])
            self.assertIs(actual[driver.OUTPUT], baseline)
            baseline["partitions"][unopened[0]]["terminal_stages"]["schema_normalization"] = "success"
            seen.clear()
            with self.assertRaisesRegex(ValueError, "frozen repeat enrollment"):
                harness["run_matched_repeats"](Path("ordinary"))
            self.assertEqual(seen, [("baseline", Path("ordinary"))])

    def test_independent_auditor_rejects_a_partial_finance_range(self):
        captures = {role: {"direct_capture": {"events": [None] * number}}
                    for role, number in (("airflow-observer", 92), ("reconciliation", 23), ("settlement-service", 28))}
        verified = {"reconciliation": {"opening_projection": {}, "closing_projection": {"stage_receipts": [None] * 70}}, "publication": {}}
        with self.assertRaisesRegex(ValueError, "full combined native repeat range"):
            matched_audit.audit({}, {"eligible_partition_ids": []}, [], verified, captures, {}, {}, {"repeat_records": {}})
