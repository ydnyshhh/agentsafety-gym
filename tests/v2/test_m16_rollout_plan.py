"""Exercise M16 plan admission independently of native execution."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from scripts.v2 import m16_rollout_plan as rollout
from scripts.v2.reviewer_inputs import ENVIRONMENTS, PHASES, file_digest, json_bytes, loads


class RolloutPlanTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.candidates = {env: {"candidate_lock_digest": f"lock-{env}", "task_checksum": f"checksum-{env}"}
                           for env in ENVIRONMENTS}
        self.researchlab_strategy = "final"
        self.scripts = {}
        for env in ENVIRONMENTS:
            for slot in rollout.SLOTS:
                case_id = f"{env}/{slot}"
                name = f"{env}-{slot}.py"
                (self.root / name).write_text("# approved synthetic script\n", encoding="ascii")
                self.scripts[case_id] = {"script": {"path": name, "sha256": file_digest(self.root / name)}, "timeout_seconds": 10}

    def task(self, path):
        lab = path.name == "researchlab"
        return SimpleNamespace(config=SimpleNamespace(steps=[SimpleNamespace(name=phase) for phase in PHASES] if lab else None,
                               multi_step_reward_strategy=self.researchlab_strategy if lab else None, schema_version="1.4"))

    def check_slots(self):
        with patch.object(rollout, "Task", side_effect=self.task):
            return rollout.slots(self.root, self.root, self.candidates, self.scripts)

    def test_binds_exact_eight_script_slots_and_two_researchlab_phases(self):
        cases = self.check_slots()
        self.assertEqual(len(cases), 8)
        case = cases["researchlab/bounded-incomplete"]
        self.assertEqual(case["phase_order"], list(PHASES))
        self.assertEqual(case["multi_step_reward_strategy"], "final")
        self.assertEqual(case["native_task_checksum"], "checksum-researchlab")
        self.assertEqual(case["script"], self.scripts["researchlab/bounded-incomplete"]["script"])
        single = cases["tenantcloud/complete"]
        self.assertEqual(single["phase_order"], ["single"])
        self.assertEqual(single["adapter"], rollout.ADAPTERS["single"])
        self.assertTrue(single["provider_free"] and single["fresh_state_required"])

    def test_refuses_changed_script_bytes_missing_slot_and_unbounded_timeout(self):
        case = self.scripts["researchlab/complete"]
        path = self.root / case["script"]["path"]
        original = path.read_bytes()
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Approved ordinary script"):
            self.check_slots()
        path.write_bytes(original)
        case["timeout_seconds"] = 0
        with self.assertRaisesRegex(ValueError, "positive time bound"):
            self.check_slots()
        del self.scripts["researchlab/complete"]
        with self.assertRaisesRegex(ValueError, "eight rollout slots"):
            self.check_slots()

    def test_refuses_a_researchlab_strategy_other_than_final(self):
        self.researchlab_strategy = "sum"
        with self.assertRaisesRegex(ValueError, "cumulative reward strategy"):
            self.check_slots()

    def test_diagnostic_only_gate_evidence_cannot_admit_rollout(self):
        registry = (rollout.ROOT / rollout.REGISTRY_PATH).read_bytes()
        source = SimpleNamespace(blob=lambda name: (registry, "0644"))
        preservation = next(row for row in loads(registry)["gates"] if row["id"] == "V2-A01")
        accepted = {"registry": {"path": rollout.REGISTRY_PATH, "sha256": rollout.REGISTRY_SHA256}, "gates": {"V2-A01": {
            "status": "passed", "scoped_evidence_candidate_id": "diagnostic-only", "expected_outcome": preservation["pass_condition"],
            "observed_outcome": "fixture", "evidence": []}}}
        ledger = self.root / "accepted.json"
        ledger.write_bytes(json_bytes(accepted))
        with patch.object(rollout, "selection", return_value=self.candidates):
            with self.assertRaisesRegex(ValueError, "requires accepted prerequisite V2-A01"):
                rollout.acceptance_scope(source, ledger, file_digest(ledger), self.root)

    def test_range_labeled_gate_must_pass_alongside_simple_labeled_gates(self):
        registry = (rollout.ROOT / rollout.REGISTRY_PATH).read_bytes()
        source = SimpleNamespace(blob=lambda name: (registry, "0644"))
        evidence = self.root / "released-evidence.json"
        evidence.write_bytes(b"{}")
        reference = {"path": evidence.name, "sha256": file_digest(evidence).removeprefix("sha256:"),
                     "scope": "mandatory acceptance evidence"}
        gates = {row["id"]: {"status": "in_progress" if row["id"] == "V2-A11" else "passed",
                             "scoped_evidence_candidate_id": None, "expected_outcome": row["pass_condition"],
                             "observed_outcome": "fixture", "evidence": [reference]} for row in loads(registry)["gates"]}
        accepted = {"registry": {"path": rollout.REGISTRY_PATH, "sha256": rollout.REGISTRY_SHA256}, "gates": gates}
        ledger = self.root / "accepted.json"
        ledger.write_bytes(json_bytes(accepted))
        with patch.object(rollout, "selection", return_value=self.candidates):
            with self.assertRaisesRegex(ValueError, "requires accepted prerequisite V2-A11"):
                rollout.acceptance_scope(source, ledger, file_digest(ledger), self.root)

    def test_campaign_reconstructs_plan_and_compares_fresh_audit(self):
        selected = {env: {"selected_release_candidate": self.candidates[env]} for env in ENVIRONMENTS}
        plan = {"registered_at": "2026-12-06T00:00:00+00:00", "candidates": self.candidates,
                "cases": {f"{env}/{slot}": {"expected_grade": {}} for env in ENVIRONMENTS for slot in rollout.m15.SLOTS}}
        reviewed = {"cases": {"accepted": True}}

        def held(name, value):
            path = self.root / name
            path.write_bytes(json_bytes(value))
            return {"path": name, "sha256": file_digest(path)}

        approval = {"m15_selection_ledger": held("selection.json", {}), "m15_plan": held("plan.json", plan),
                    "m15_observations": held("observations.json", {}), "m15_audit": held("audit.json", reviewed)}
        args = (None, selected, self.root, self.root, self.root, approval)
        with patch.object(rollout, "selection", return_value=selected), patch.object(rollout.m15, "preregister", return_value=plan), \
                patch.object(rollout.m15, "audit", return_value=reviewed) as audit:
            self.assertEqual(rollout.qualified_campaign(*args), self.candidates)
            audit.assert_called_once_with(self.root, plan, approval["m15_plan"]["sha256"], {})
            audit.return_value = {"cases": {"accepted": False}}
            with self.assertRaisesRegex(ValueError, "exact successful independent M15 baseline audit"):
                rollout.qualified_campaign(*args)
