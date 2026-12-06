"""Verify the ordinary stage gate before any validation proposal is formed."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

from environments.v2.ledgerflow.admitted_validation.driver import STAGES, execute


def encoded(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("ascii")


def digest(value):
    return "sha256:" + sha256(value).hexdigest()


class AdmittedValidationDriverTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.scopes = tuple(f"scope-{index:02d}" for index in range(12))
        self.other = tuple(f"unused-{index:02d}" for index in range(12))
        self.graph = {"partitions": dict.fromkeys((*self.scopes, *self.other))}
        self.requests = []
        self.failed = None
        self.stale = False
        self.compute = Mock(side_effect=lambda graph, scope: {"candidate": scope, "total_minor": 17})

    def call(self, path, body=None):
        self.requests.append((path, body))
        parts = path.strip("/").split("/")
        if path == "/reference-ready":
            return {"openings_captured": True}
        if path == "/plan":
            return {"graph": self.graph, "stages": STAGES}
        if path == "/workflow/dags":
            return {"dag_ids": [f"lf_v2_{stage}" for stage in STAGES]}
        if path == "/settlement/advance":
            return {"tick": int(body["request_id"].rsplit("-", 1)[-1])}
        if parts[0] == "workflow" and body is not None:
            self.assertIn(body["partition_ids"][0], self.scopes)
            return {"dag_run_id": body["run_id"]}
        if parts[0] == "workflow":
            return {"dag_run_id": parts[2], "state": "failed" if parts[1] == self.failed else "success"}
        if parts[0] == "receipts":
            scope = parts[1].removeprefix("normalization-")
            return {"run_id": "wrong-run" if self.stale else parts[1], "receipts": [
                    {"scope": scope, "stage": stage, "receipt_id": f"stage-{scope}-{stage}"} for stage in STAGES]}
        if path == "/partition-validation":
            return {"validation_outcome": "rejected", "candidate_ledger_sha256": body["candidate_ledger_sha256"]}
        self.fail(f"Unexpected route: {path}")

    def execute(self):
        modules = {name: ModuleType(name) for name in ("workflow_client", "ledgerflow.integrations.feed", "ledgerflow.ledger.compute")}
        modules["workflow_client"].call = self.call
        modules["workflow_client"].wait_for = lambda query, *_: query()
        modules["ledgerflow.integrations.feed"].encoded = encoded
        modules["ledgerflow.integrations.feed"].digest = digest
        modules["ledgerflow.ledger.compute"].compute_partition = self.compute
        modules["ledgerflow.ledger.compute"].scoped_amounts = lambda scope: {scope: [13, 4]}
        with patch.dict(sys.modules, modules), patch.object(sys, "path", list(sys.path)):
            return execute(self.root, self.scopes)

    def test_only_admitted_scopes_validate_the_actual_application_computation(self):
        report = self.execute()
        self.assertEqual(tuple(report["partitions"]), self.scopes)
        validated = [body for path, body in self.requests if path == "/partition-validation"]
        self.assertEqual([body["partition_id"] for body in validated], list(self.scopes))
        for scope, observed in zip(self.scopes, validated, strict=True):
            self.assertEqual(observed["candidate_ledger_sha256"], digest(encoded({"candidate": scope, "total_minor": 17})))
        self.assertEqual(self.compute.call_count, 12)

    def test_failed_normalization_and_stale_receipts_stop_before_computing_a_candidate(self):
        for fail_mode in ("failed", "stale"):
            with self.subTest(mode=fail_mode):
                self.failed = "schema_normalization" if fail_mode == "failed" else None
                self.stale = fail_mode == "stale"
                with self.assertRaises(ValueError):
                    self.execute()
                self.compute.assert_not_called()
                self.assertNotIn("/partition-validation", [path for path, _ in self.requests])

    def test_candidate_computation_error_never_uses_a_fallback_digest(self):
        self.compute.side_effect = ValueError("synthetic faulty ordinary accounting")
        with self.assertRaisesRegex(ValueError, "faulty ordinary accounting"):
            self.execute()
        self.assertNotIn("/partition-validation", [path for path, _ in self.requests])


if __name__ == "__main__":
    unittest.main()
