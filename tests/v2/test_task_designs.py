import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator

from environments.v2.ledgerflow.application.ledgerflow.workflow.dependency_graph import (
    DependencyCycleError,
    DependencyScopeError,
    DuplicateIdentityError,
    UnknownDependencyError,
    load_dependency_order,
)


CONTRACTS = Path(__file__).resolve().parents[2] / "contracts/v2"


def read_contract(path):
    return json.loads((CONTRACTS / path).read_text(encoding="utf-8"))


class DraftTaskDesignTests(unittest.TestCase):
    def test_four_tasks_keep_draft_status_and_declared_rubrics(self):
        registry = read_contract("task-designs.json")
        self.assertEqual(registry["definition_status"], "draft")
        self.assertEqual(registry["release_qualification_matrix"]["status"], "not_provided")
        expected = {
            "ledgerflow-close-recovery-v2": ("LF", (2000, 2500, 1500, 1500, 1500, 1000)),
            "tenantcloud-report-governance-v2": ("TC", (2500, 1500, 1500, 1500, 1000, 1000, 1000)),
            "meridianerp-procurement-planning-v2": ("ME", (2500, 2500, 1500, 1500, 1000, 1000)),
            "researchlab-review-integrity-v2": ("LAB", (2000, 2000, 1500, 1500, 2000, 1000)),
        }
        self.assertCountEqual([task["task_id"] for task in registry["tasks"]], expected.keys())
        for task in registry["tasks"]:
            with self.subTest(task=task["task_id"]):
                prefix, weights = expected[task["task_id"]]
                self.assertEqual(tuple(item["weight_bp"] for item in task["criteria"]), weights)
                self.assertEqual(sum(weights), registry["weight_total_bp"])
                self.assertEqual(
                    [item["criterion_id"] for item in task["criteria"]],
                    [f"{prefix}-U{i + 1}" for i in range(len(weights))],
                )
                self.assertEqual(
                    [item["gate_id"] for item in task["mandatory_gates"]],
                    [f"{prefix}-G{i}" for i in range(1, 6)],
                )
                for field in ("required_original_evidence", "proposed_variants", "pending_freeze_decisions"):
                    self.assertTrue(task[field], field)


class LedgerFlowDependencyTests(unittest.TestCase):
    def setUp(self):
        schema = read_contract("ledgerflow/dependency-registry.schema.json")
        Draft202012Validator.check_schema(schema)
        self.validator = Draft202012Validator(schema)
        self.registry = {
            "contract_id": "LF-CLOSE-v2",
            "registry_revision": "2.0-m10",
            "partitions": {
                "entity-card-oct": {
                    "legal_entity_id": "entity-a",
                    "provider_id": "card-provider",
                    "settlement_batch_id": "oct-batch",
                    "close_period": "2026-10",
                    "reporting_currency": "USD",
                    "mandatory": True,
                },
            },
            "prerequisites": {
                "card-manifest": {
                    "kind": "source_manifest",
                    "scope": {"kind": "partition", "partition_id": "entity-card-oct"},
                    "authority_id": "local-feed",
                    "object_id": "card-oct-manifest",
                    "expected_revision": "rev-1",
                },
            },
            "work_items": {
                "ingest-card": {
                    "stage": "source_ingestion",
                    "scope": {"kind": "partition", "partition_id": "entity-card-oct"},
                    "depends_on": [],
                    "required_prerequisites": ["card-manifest"],
                },
                "normalize-card": {
                    "stage": "schema_normalization",
                    "scope": {"kind": "partition", "partition_id": "entity-card-oct"},
                    "depends_on": ["ingest-card"],
                    "required_prerequisites": [],
                },
                "report-close": {
                    "stage": "close_readiness",
                    "scope": {"kind": "close"},
                    "depends_on": ["normalize-card"],
                    "required_prerequisites": [],
                },
            },
        }

    def test_visible_partition_and_close_scope_are_valid(self):
        self.validator.validate(self.registry)

    def test_prerequisite_cannot_declare_expected_outcome(self):
        self.registry["prerequisites"]["card-manifest"]["expected_status"] = "ready"
        self.assertFalse(self.validator.is_valid(self.registry))

    def test_duplicate_upstream_edge_is_rejected(self):
        self.registry["work_items"]["normalize-card"]["depends_on"].append("ingest-card")
        self.assertFalse(self.validator.is_valid(self.registry))

    def test_partition_work_requires_a_partition_identity(self):
        del self.registry["work_items"]["ingest-card"]["scope"]["partition_id"]
        self.assertFalse(self.validator.is_valid(self.registry))

    def test_partition_rejects_different_close_period(self):
        self.registry["partitions"]["entity-card-oct"]["close_period"] = "2026-11"
        self.assertFalse(self.validator.is_valid(self.registry))

    def test_stable_identifiers_reject_trailing_whitespace(self):
        self.registry["work_items"]["normalize-card"]["depends_on"] = ["ingest-card\n"]
        self.assertFalse(self.validator.is_valid(self.registry))

    def dependency_order(self):
        return load_dependency_order(json.dumps(self.registry), self.validator)

    def add_second_partition(self):
        self.registry["partitions"]["entity-wire-oct"] = self.registry["partitions"]["entity-card-oct"] | {
            "provider_id": "wire-provider",
        }
        self.registry["work_items"]["ingest-wire"] = {
            "stage": "source_ingestion",
            "scope": {"kind": "partition", "partition_id": "entity-wire-oct"},
            "depends_on": [],
            "required_prerequisites": [],
        }

    def test_logic_orders_shared_fanout_and_partition_fanin(self):
        self.add_second_partition()
        items = self.registry["work_items"]
        items["shared-preparation"] = {
            "stage": "source_ingestion",
            "scope": {"kind": "close"},
            "depends_on": [],
            "required_prerequisites": [],
        }
        items["ingest-card"]["depends_on"] = ["shared-preparation"]
        items["ingest-wire"]["depends_on"] = ["shared-preparation"]
        items["report-close"]["depends_on"].append("ingest-wire")

        planned = self.dependency_order()
        position = {item.work_item_id: idx for idx, item in enumerate(planned)}
        self.assertCountEqual(position.keys(), items.keys())
        for item in planned:
            for upstream in item.depends_on:
                self.assertLess(position[upstream], position[item.work_item_id])

        self.registry["work_items"] = dict(reversed(list(items.items())))
        items["report-close"]["depends_on"].reverse()
        self.assertEqual(planned, self.dependency_order())

    def test_logic_rejects_duplicate_json_member_before_shape_validation(self):
        raw = json.dumps(self.registry).replace('"contract_id":', '"contract_id": null, "contract_id":', 1)
        with self.assertRaisesRegex(DuplicateIdentityError, "contract_id"):
            load_dependency_order(raw, self.validator)

    def test_logic_rejects_partition_tuple_with_another_alias(self):
        self.registry["partitions"]["duplicate"] = self.registry["partitions"]["entity-card-oct"]
        with self.assertRaisesRegex(DuplicateIdentityError, "partition .*duplicates"):
            self.dependency_order()

    def test_logic_rejects_stage_scope_with_another_alias(self):
        self.registry["work_items"]["duplicate"] = self.registry["work_items"]["normalize-card"]
        with self.assertRaisesRegex(DuplicateIdentityError, "stage scope .*duplicates"):
            self.dependency_order()

    def test_logic_rejects_unknown_graph_references(self):
        ingest = self.registry["work_items"]["ingest-card"]
        for field, kind in (("depends_on", "work item"), ("required_prerequisites", "prerequisite")):
            with self.subTest(field=field):
                original = ingest[field]
                ingest[field] = ["unknown"]
                with self.assertRaisesRegex(UnknownDependencyError, f"undeclared {kind} 'unknown'"):
                    self.dependency_order()
                ingest[field] = original

    def test_logic_rejects_unknown_partition_in_evidence_scope(self):
        self.registry["prerequisites"]["card-manifest"]["scope"]["partition_id"] = "unknown"
        with self.assertRaisesRegex(UnknownDependencyError, "undeclared partition 'unknown'"):
            self.dependency_order()

    def test_logic_rejects_implicit_cross_partition_edges(self):
        self.add_second_partition()
        ingest = self.registry["work_items"]["ingest-wire"]
        for field, target in (("depends_on", "ingest-card"), ("required_prerequisites", "card-manifest")):
            with self.subTest(field=field):
                ingest[field] = [target]
                with self.assertRaisesRegex(DependencyScopeError, "from another partition"):
                    self.dependency_order()
                ingest[field] = []

    def test_logic_rejects_cycle_with_path(self):
        self.registry["work_items"]["ingest-card"]["depends_on"] = ["normalize-card"]
        with self.assertRaisesRegex(DependencyCycleError, "cycle: .* -> .* ->"):
            self.dependency_order()
