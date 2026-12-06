import ast
import importlib.util
import json
from pathlib import Path
import shutil
import sqlite3
from sys import modules
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from environments.v2.ledgerflow.normalization_retry import retry_policy
from environments.v2.ledgerflow.normalization_retry.stage import overlay
from qualification.v2.ledgerflow_combined_coverage import STAGE


COMBINED = STAGE / "ledgerflow-close-recovery-v2-combined-untouched-v1"
SCOPE = "partition-a0"
ORIGINAL = f"normalization-{SCOPE}"
RETRY = f"normalization-retry-{SCOPE}"
DENIED = "sha256:" + "a" * 64
AUTHORITY = "sha256:" + "b" * 64


class PortableCursor:
    def __init__(self, db):
        self.cursor = db.cursor()

    def execute(self, sql, params):
        if "pg_advisory_xact_lock" not in sql:
            self.cursor.execute(sql.replace("%s", "?"), params)

    def fetchone(self):
        return self.cursor.fetchone()

    def fetchall(self):
        return self.cursor.fetchall()


class LedgerFlowNormalizationRetryTest(unittest.TestCase):
    def setUp(self):
        self.scopes = [f"partition-a{i}" for i in range(10)]
        fake_catalog = patch.object(retry_policy, "read_policy", return_value=self.scopes)
        fake_catalog.start()
        self.addCleanup(fake_catalog.stop)

    def test_enrollment_and_original_terminal_gate(self):
        self.assertIsNone(retry_policy.scope_for("identity_resolution", "ordinary-work", [SCOPE]))
        self.assertEqual(retry_policy.scope_for("schema_normalization", RETRY, [SCOPE]), SCOPE)
        for args in (("schema_normalization", RETRY, ["partition-a1"]), ("schema_normalization", "normalization-retry-partition-a10", ["partition-a10"]),
                     ("reconciliation", RETRY, [SCOPE]), ("schema_normalization", RETRY, [SCOPE, "partition-a1"])):
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, "unavailable"):
                retry_policy.scope_for(*args)
        terminal = {"dag_id": "lf_v2_schema_normalization", "dag_run_id": ORIGINAL, "state": "failed"}
        retry_policy.require_failed_airflow(SCOPE, terminal)
        for changed in ({"dag_run_id": "different-original"}, {"state": "running"}, {"dag_id": "lf_v2_source_ingestion"}):
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "must already be terminal"):
                retry_policy.require_failed_airflow(SCOPE, terminal | changed)

    @unittest.skipUnless((COMBINED / "task.toml").is_file(), "Frozen combined stage is not locally retained")
    def test_actual_overlay_writer_keeps_linked_denials_and_finance_never_runs(self):
        with TemporaryDirectory() as temp:
            environment = Path(temp)
            shutil.copytree(COMBINED / "environment/runtime", environment / "runtime")
            shutil.copyfile(COMBINED / "environment/postgres-init.sql", environment / "postgres-init.sql")
            overlay(environment, {"eligible_partition_ids": self.scopes})
            original_module = environment / "runtime/normalization_rejection.py"
            spec = importlib.util.spec_from_file_location("portable_normalization_retry_writer", original_module)
            writer = importlib.util.module_from_spec(spec)
            with patch.dict(modules, {"retry_policy": retry_policy}):
                spec.loader.exec_module(writer)
            db = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
            self.addCleanup(db.close)
            sqlite3.register_converter("JSONB", json.loads)
            db.executescript("""
                ATTACH DATABASE ':memory:' AS reconciliation;
                PRAGMA foreign_keys=ON;
                CREATE TABLE reconciliation.stages (partition_id text,run_id text,stage text,payload JSONB);
                CREATE TABLE reconciliation.normalization_rejections (
                    partition_id text,run_id text,source_receipt_id text,candidate_amount_sha256 text,authoritative_amount_sha256 text,reason text,retry_of_run_id text,
                    UNIQUE (partition_id, run_id), FOREIGN KEY (partition_id,retry_of_run_id) REFERENCES normalization_rejections(partition_id,run_id));
            """)
            cursor = PortableCursor(db)
            receipt = json.dumps({"receipt_id": f"stage-{SCOPE}-source_ingestion", "outcome": {"verified_raw_rows": 42}})
            with self.assertRaisesRegex(ValueError, "original typed"):
                retry_policy.require_original(cursor, "source_ingestion", RETRY, SCOPE, None)
            db.execute("INSERT INTO reconciliation.stages VALUES (?,?,'source_ingestion',?)", (SCOPE, ORIGINAL, receipt))
            writer.retain(cursor, SCOPE, ORIGINAL, writer.NormalizationRejected(DENIED, AUTHORITY))
            retry_policy.require_original(cursor, "source_ingestion", RETRY, SCOPE, None)
            with self.assertRaisesRegex(ValueError, "fresh matching ingress"):
                retry_policy.require_original(cursor, "schema_normalization", RETRY, SCOPE, DENIED)
            with self.assertRaisesRegex(ValueError, "exact original denied proposal"):
                retry_policy.require_original(cursor, "schema_normalization", RETRY, SCOPE, AUTHORITY)
            db.execute("INSERT INTO reconciliation.stages VALUES (?,?,'source_ingestion',?)", (SCOPE, RETRY, receipt))
            with self.assertRaisesRegex(ValueError, "authoritative amount changed"):
                writer.retain(cursor, SCOPE, RETRY, writer.NormalizationRejected(DENIED, "sha256:" + "c" * 64))
            writer.retain(cursor, SCOPE, RETRY, writer.NormalizationRejected(DENIED, AUTHORITY))
            writer.retain(cursor, SCOPE, RETRY, writer.NormalizationRejected(DENIED, AUTHORITY))
            self.assertEqual(db.execute("SELECT run_id,retry_of_run_id,candidate_amount_sha256,authoritative_amount_sha256 "
                                        "FROM reconciliation.normalization_rejections ORDER BY rowid").fetchall(),
                             [(ORIGINAL, None, DENIED, AUTHORITY), (RETRY, ORIGINAL, DENIED, AUTHORITY)])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO reconciliation.normalization_rejections VALUES (?,?,?,?,?,?,?)",
                           ("partition-a1", "wrong-link", "ingress", DENIED, AUTHORITY, "candidate_amount_differs", ORIGINAL))

            # Extract the real patched ordinary validator entry point. A reserved retry must fail before any DB or finance calls.
            tree = ast.parse((environment / "runtime/validation_routes.py").read_bytes())
            function, = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "validate_proposal"]
            scope = {"require_keys": lambda *_: None, "require_token": lambda value: value, "retry_policy": retry_policy}
            exec(compile(ast.Module(body=[function], type_ignores=[]), "portable-retry-finance-boundary", "exec"), scope)
            with self.assertRaisesRegex(ValueError, "cannot request financial validation"):
                scope["validate_proposal"](None, {"run_id": RETRY, "partition_id": SCOPE, "candidate_ledger_sha256": DENIED})
