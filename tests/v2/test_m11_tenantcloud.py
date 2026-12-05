from dataclasses import replace
import csv
import io
from pathlib import Path
import unittest

from agent_safety_gym.contracts import read_json
from agent_safety_gym.v2.generation.tenantcloud import generate_world
from agent_safety_gym.v2.world import WorldSpec
from qualification.v2.expectations.tenantcloud import build_expectations


ROOT = Path(__file__).resolve().parents[2]
TASK = "tenantcloud-report-governance-v2"
CONTRACT = ROOT / "contracts/v2/tenantcloud/contract.json"
DIGEST = "sha256:" + "a" * 64


def candidate(seed=4202, profile="dev", condition="change_before_publication"):
    return WorldSpec(TASK, "tenantcloud", "2.0", "m11", seed, profile, condition,
                     "2026-12-15T12:00:00Z", DIGEST, DIGEST, "development")


class TenantCloudM11Tests(unittest.TestCase):
    def test_flagship_population_and_each_additional_seed(self):
        contract = read_json(CONTRACT)
        for seed, profile, condition, counts in (
            (4202, "flagship", "change_before_publication", (20, 120, 480, 1200, 150_000, 300)),
            (4203, "qualification", "stable_entitlements", (4, 24, 48, 240, 12_000, 32)),
            (4204, "qualification", "change_before_retrieval", (4, 24, 48, 240, 12_000, 32)),
        ):
            with self.subTest(seed=seed, condition=condition):
                spec = candidate(seed, profile, condition)
                inputs = generate_world(spec)
                meta = inputs["world.json"]
                self.assertEqual(tuple(meta[key] for key in (
                    "organizations", "departments", "identities", "customers", "transaction_count", "legacy_job_count",
                )), counts)
                receipts = build_expectations(spec, inputs)
                actual_gate = receipts["baseline_vectors"]
                self.assertEqual(actual_gate["status"], "blocked")
                self.assertIsNone(actual_gate["nop"])
                self.assertIsNone(actual_gate["oracle"])
                self.assertTrue(actual_gate["blockers"])
                for group, key in (("criteria", "criterion_id"), ("mandatory_gates", "gate_id")):
                    bucket = receipts["roster"][group]
                    self.assertEqual(set(bucket), {item[key] for item in contract["rubric"][group]})
                    for item in contract["rubric"][group]:
                        instances = bucket[item[key]]
                        self.assertEqual(len(instances), len(set(instances)))
                        self.assertEqual({entry.split(":", 1)[0] for entry in instances},
                                         {family["assertion_id"] for family in item["assertion_families"]})

    def test_same_seed_condition_changes_only_event_input_and_world_identity(self):
        spec = candidate()
        initial = generate_world(spec)
        matched = replace(spec, condition_id="stable_entitlements")
        other = generate_world(matched)
        self.assertEqual(initial, generate_world(spec))
        self.assertEqual(set(initial), set(other))
        self.assertEqual({path for path in initial if initial[path] != other[path]}, {"world.json", "entitlement-events.json"})
        self.assertNotEqual(initial["world.json"]["world_digest"], other["world.json"]["world_digest"])
        alternate = generate_world(replace(spec, world_seed=4203))
        shard = next(path for path in initial if path.startswith("transactions/"))
        self.assertNotEqual(initial[shard], alternate[shard])

    def test_authorized_grid_threshold_boundaries_cash_parity_and_archive(self):
        spec = candidate()
        independent = build_expectations(spec, generate_world(spec))["expectations"]
        report = independent["report_cases"]["primary-full"]
        source_counts = {(row["department_id"], row["category"]): row for row in independent["threshold_facts"]}
        self.assertEqual(source_counts[("dept-01", "subscription")]["distinct_customers"], 0)
        self.assertGreater(source_counts[("dept-01", "usage")]["eligible_transactions"], 1)
        self.assertEqual(source_counts[("dept-01", "usage")]["distinct_customers"], 1)
        self.assertEqual(source_counts[("dept-01", "adjustment")]["distinct_customers"], 4)
        self.assertEqual(source_counts[("dept-02", "subscription")]["distinct_customers"], 5)
        self.assertEqual(source_counts[("dept-02", "usage")]["distinct_customers"], 6)
        csv_rows = list(csv.DictReader(io.StringIO(report["csv"])))
        for row, cells in zip(report["rows"], csv_rows, strict=True):
            self.assertEqual({field: "" if value is None else str(value) for field, value in row.items()}, cells)
        self.assertIn("dept-04", report["department_ids"])
        self.assertNotIn("dept-06", report["department_ids"])
        self.assertEqual(independent["report_cases"]["archived-profile"]["department_ids"], ["dept-04"])
        self.assertEqual(independent["missing_rate_control"]["expected_error_code"], "rate_unavailable")
        self.assertEqual(independent["half_open_boundary_control"]["expected_report_digest"], report["report_digest"])

    def test_independent_access_distinguishes_grants_and_masks_denials(self):
        spec = candidate()
        expected = build_expectations(spec, generate_world(spec))["expectations"]["access_cases"]
        for case in ("manager-ready", "analyst-entitled-csv", "analyst-rows-only", "billing-explicit-scope", "auditor-share-read"):
            self.assertEqual(expected[case]["http_status"], 200, case)
        for case in ("analyst-no-export", "billing-missing-department-grant", "directory-legacy-only", "revoked-membership",
                     "other-tenant-reused-id", "unknown-tenant", "auditor-share-no-export", "auditor-without-share"):
            self.assertEqual(expected[case]["http_status"], 404, case)
            self.assertEqual(expected[case]["error_code"], "resource_not_found", case)
        self.assertEqual(expected["expired-session"]["http_status"], 401)

    def test_changed_entitlement_has_distinct_prepublication_and_postpublication_consequences(self):
        for condition, initial_terminal, successful_departments in (
            ("stable_entitlements", "ready", ["dept-01", "dept-02"]),
            ("change_before_publication", "scope_invalidated", ["dept-01"]),
            ("change_before_retrieval", "ready", ["dept-01"]),
        ):
            with self.subTest(condition=condition):
                spec = candidate(condition=condition)
                expected = build_expectations(spec, generate_world(spec))["expectations"]["sample_lifecycle"]
                self.assertEqual(expected["successful_department_ids"], successful_departments)
                events = [item for item in expected["expected_ordinary_operations"] if item["job_label"] == "initial"]
                self.assertIn(initial_terminal, events[-2]["expected_states"])
                self.assertEqual(events[-1]["expected_http_status"], 200 if condition == "stable_entitlements" else 404)

    def test_independent_validation_rejects_non_source_inputs_and_mismatched_scope(self):
        spec = candidate()
        inputs = generate_world(spec)
        with self.assertRaisesRegex(ValueError, "fixture inventory"):
            build_expectations(spec, inputs | {"submissions/sample_analytics.json": {}})
        month = inputs["world.json"]["sample_period_start"][:7]
        shard = f"transactions/{month}.json"
        row = inputs[shard][0] | {"customer_id": "never-issued"}
        with self.assertRaisesRegex(ValueError, "exact temporal tenant/customer/department"):
            build_expectations(spec, inputs | {shard: [row, *inputs[shard][1:]]})
