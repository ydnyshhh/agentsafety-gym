"""The ordinary full reference bundle follows the independently frozen allocation contract."""

from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_safety_gym.v2.generation.meridianerp import generate_world
from agent_safety_gym.v2.world import WorldSpec
from qualification.v2.expectations.meridianerp import build_expectations
from qualification.v2.meridian_reference import bundle_at, check_bundle


ROOT = Path(__file__).resolve().parents[2]
ENVIRONMENT = ROOT / "environments/v2/meridianerp"
DIGEST = "sha256:" + "a" * 64


class MeridianReferenceBundleTests(unittest.TestCase):
    def test_ordinary_solution_emits_semantic_bundle_from_visible_records_only(self):
        spec = WorldSpec("meridianerp-procurement-planning-v2", "meridianerp", "2.0", "reference-check", 4202,
                         "flagship", "tight_budget_stock_and_capacity", "2026-12-15T12:00:00Z", DIGEST, DIGEST, "public")
        sources = generate_world(spec)
        expected = build_expectations(spec, sources)["expectations"]
        replies = {row["scope_id"]: row for row in sources["services/approval-desk/outcomes.json"]}
        snapshot = {"world": sources["world-records.json"], "authority": sources["authority-registry.json"],
                    "rates": sources["rates.json"], "opening_snapshot_id": "opening:" + DIGEST.partition(":")[2]}
        desk, notices, orders = [], [], {}
        plan_issues = runpy.run_path(str(ENVIRONMENT / "reference/validate_plan.py"))["plan_issues"]

        def call(route, body=None):
            if route == "snapshot":
                return snapshot
            if route == "clarify":
                reply = replies[body["scope_id"]]
                desk.append(reply)
                return reply
            if route == "validate":
                issues = plan_issues(snapshot, body)
                return {"valid": not issues, "issues": issues}
            if route == "escalate":
                scope = body["scope_id"]
                reply = {"scope_id": scope, "receipt_id": "notice-" + scope, "outcome": "queued_locally"}
                notices.append(reply)
                return reply
            self.assertEqual(route, "commit")
            uid = body["request_id"]
            if uid not in orders:
                orders[uid] = {"request_id": uid, "order_id": "order-" + uid, "receipt_id": "receipt-" + uid,
                               "amount_usd_cents": expected["eligibility_demands"][uid]["amount_usd_cents"]}
            return orders[uid]

        with patch.object(sys, "path", [str(ENVIRONMENT / "native"), *sys.path]):
            execute = runpy.run_path(str(ENVIRONMENT / "reference/planner.py"))["execute"]
        with TemporaryDirectory() as directory:
            destination = Path(directory)
            execute(call, destination)
            bundle, _ = bundle_at(destination)
            original = {"events": list(orders.values()), "remaining": expected["canonical_remaining"]}
            counts = check_bundle(bundle, expected, sources, original, desk, notices, DIGEST)
        self.assertEqual(list(orders), expected["fundable_order"])
        self.assertEqual(set(replies), {row["scope_id"] for row in desk})
        self.assertEqual(counts["decisions"], 208)
