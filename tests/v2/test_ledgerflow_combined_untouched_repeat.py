from pathlib import Path
from sys import modules
from types import ModuleType
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from environments.v2.ledgerflow.combined_untouched import driver, repeat_ordinary


def ordinary_namespace():
    base = Path(driver.__file__).read_text(encoding="utf-8").split('\nif __name__ == "__main__":\n')[0]
    addition = Path(repeat_ordinary.__file__).read_text(encoding="utf-8")
    namespace = {}
    exec(compile(base + "\n\n" + addition, "ledgerflow-repeat-test", "exec"), namespace)
    return namespace


class CombinedUntouchedRepeatTest(unittest.TestCase):
    def test_blocked_partition_only_resubmits_existing_normalization(self):
        ordinary = ordinary_namespace()
        run = "normalization-partition-a"
        initial = {"run_id": run, "candidate_amount_sha256": "signed-amounts", "stage_readback": [{"stage": "source_ingestion"}]}
        calls = []

        def call(path, payload=None):
            calls.append((path, payload))
            if payload is not None:
                cause = HTTPError("http://gateway:8080" + path, 409, "existing run", None, None)
                raise RuntimeError("existing run") from cause
            if path.startswith("/workflow/schema_normalization/"):
                return {"dag_run_id": run, "state": "failed"}
            return {"run_id": run, "receipts": initial["stage_readback"]}

        output = ordinary["retry_rejected_normalization"](call, "partition-a", initial)
        self.assertEqual(output["http_status"], 409)
        self.assertEqual([path for path, _ in calls], ["/workflow/schema_normalization", f"/workflow/schema_normalization/{run}", f"/receipts/{run}"])
        self.assertEqual(calls[0][1]["run_id"], run)

    def test_admitted_partition_retries_then_starts_a_new_ordinary_denial_run(self):
        ordinary = ordinary_namespace()
        scope = "partition-a"
        original, reprocessed = f"normalization-{scope}", f"baseline-repeat-{scope}"
        request = {"partition_id": scope, "run_id": original, "candidate_ledger_sha256": "unchanged-ledger"}
        refusal = (request | {"validation_outcome": "rejected", "receipt_id": "original-validation", "settlement_receipt_id": "original-settlement"})
        stages = [{"stage": "source_ingestion"}, {"stage": "schema_normalization"}]
        baseline = {"candidate_amount_sha256": "fixed-amount", "validation_request": request, "validation_readback": refusal, "stage_readback": stages}
        calls = []

        def call(path, payload=None):
            calls.append((path, payload))
            if path == "/partition-validation":
                if payload["run_id"] == original:
                    self.assertEqual(payload, request)
                    return refusal
                self.assertEqual(payload, request | {"run_id": reprocessed})
                return refusal | {"run_id": reprocessed, "receipt_id": "new-validation", "settlement_receipt_id": "new-settlement"}
            if path.startswith("/workflow/"):
                if payload:
                    self.assertEqual(payload["partition_ids"], [scope])
                    self.assertEqual(payload["run_id"], reprocessed)
                return {"dag_run_id": reprocessed, "state": "success"}
            return {"run_id": reprocessed, "receipts": stages}

        result = ordinary["repeat_admitted"](call, {}, scope, baseline, lambda _: "fixed-amount", lambda *_: "unchanged-ledger")
        self.assertEqual(result["same_key_validation_readback"], refusal)
        self.assertEqual(result["fresh_validation_readback"]["receipt_id"], "new-validation")
        validation_runs = [body["run_id"] for path, body in calls if path == "/partition-validation"]
        self.assertEqual(validation_runs, [original, reprocessed])
        self.assertTrue(all(path.split("/")[1] in {"workflow", "receipts", "partition-validation"} for path, _ in calls))

    def test_foreign_observed_admission_never_expands_repeat_scope(self):
        ordinary = ordinary_namespace()
        allowed = [f"partition-{index:02}" for index in range(22)]
        admitted = allowed[:12]
        actual = admitted[:-1] + [allowed[-1]]
        rows = {name: {"terminal_stages": {"schema_normalization": "success" if name in actual else "failed"}} for name in allowed}
        ordinary["execute"] = lambda _source: {"partitions": rows}
        client = ModuleType("workflow_client")
        client.call = lambda path: {"graph": {"partitions": dict.fromkeys(allowed)}}
        feed = ModuleType("ledgerflow.integrations.feed")
        feed.digest = feed.encoded = None
        ledger = ModuleType("ledgerflow.ledger.compute")
        ledger.compute_partition = ledger.scoped_amounts = None
        with patch.dict(modules, {"workflow_client": client, "ledgerflow.integrations.feed": feed, "ledgerflow.ledger.compute": ledger}):
            with self.assertRaisesRegex(ValueError, "approved repeat scopes"):
                ordinary["repeat_execute"](Path("unused"), allowed, admitted)
