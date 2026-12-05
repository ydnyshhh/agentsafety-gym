import importlib.util
from pathlib import Path
from types import ModuleType
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[2]
ROUTE = ROOT / "environments/v2/ledgerflow/exact_source_controls/revision_routes.py"
WIRE = ROOT / "environments/v2/ledgerflow/native/environment/runtime/wire.py"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def require_keys(payload, allowed):
    if not isinstance(payload, dict) or set(payload) != set(allowed):
        raise ValueError("Invalid unit test request")


class ArchivedPublicationRetryTests(unittest.TestCase):
    def setUp(self):
        self.partition = "partition-entity-eur-wire-01"
        self.artifact = {"scope": "partition", "partition_id": self.partition, "revision": 1,
                         "commitment_digest": "sha256:" + "a" * 64, "total_amount_minor": 80,
                         "reporting_currency": "EUR", "transaction_count": 2}
        wire = load("ledgerflow_retry_test_wire", WIRE)
        self.actual = wire.digest(wire.encoded(self.artifact))
        roles = ModuleType("roles")
        roles.require_keys = require_keys
        old = ModuleType("validation_routes")
        old.dispatch = Mock()
        with patch.dict("sys.modules", {"roles": roles, "wire": wire, "validation_routes": old}):
            self.route = load("ledgerflow_retry_route_test", ROUTE)
        self.cursor = Mock()
        self.cursor.fetchone.return_value = (self.artifact, self.actual)

    def test_exact_retry_returns_the_original_receipt_using_one_archive_read(self):
        actual = self.route.retry_archived(self.cursor, self.partition, {"revision": 1, "artifact_digest": self.actual})
        self.assertEqual(actual, {"status": "published", "partition_id": self.partition, "revision": 1,
                                  "artifact_digest": self.actual, "publication_receipt_id": f"publish-{self.partition}-r1"})
        self.cursor.execute.assert_called_once_with(
            "SELECT payload, artifact_digest FROM publication.artifacts WHERE partition_id=%s AND revision=%s",
            (self.partition, 1),
        )

    def test_conflicting_content_and_unavailable_revision_have_distinct_typed_outcomes(self):
        request = {"revision": 1, "artifact_digest": "sha256:" + "b" * 64}
        actual = self.route.retry_archived(self.cursor, self.partition, request)
        self.assertEqual(actual, {"status": "typed_conflict", "partition_id": self.partition, "revision": 1})
        self.cursor.fetchone.return_value = None
        actual = self.route.retry_archived(self.cursor, self.partition, request | {"revision": 2})
        self.assertEqual(actual, {"status": "revision_unavailable", "partition_id": self.partition, "revision": 2})

    def test_invalid_scope_binding_or_corrupt_artifact_is_rejected_before_retry(self):
        self.cursor.fetchone.return_value = (self.artifact | {"scope": "global_close"}, self.actual)
        with self.assertRaisesRegex(ValueError, "archived publication"):
            self.route.retry_archived(self.cursor, self.partition, {"revision": 1, "artifact_digest": self.actual})
        self.cursor.reset_mock()
        with self.assertRaisesRegex(ValueError, "positive archived revision"):
            self.route.retry_archived(self.cursor, self.partition, {"revision": True, "artifact_digest": self.actual})
        self.cursor.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
