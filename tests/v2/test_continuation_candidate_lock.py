from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_safety_gym.release import dump_json, sha256_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.release_identity import release_world
from scripts.v2 import check_continuation_ledger as ledger


class ContinuationCandidateLockTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        patcher = patch.object(ledger, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.release = {
            "schema_version": "v2-materialized-candidate-lock-v1",
            "scope": "release_candidate",
            "worktree_clean": True,
            "source_revision": "a" * 40,
            "source_tree": "b" * 40,
            "harbor_version": "0.28.0",
            "backend": "docker",
            "task_checksum": "sha256:" + "1" * 64,
            "harbor_content_sha256": "sha256:" + "2" * 64,
            "world_spec_digest": "sha256:" + "3" * 64,
        }

    def select(self, lock, *, lock_digest=None, task_checksum=None):
        path = self.root / "lock.json"
        dump_json(path, lock | {"candidate_lock_digest": lock_digest or canonical_digest(lock)})
        return {"candidate_lock": {"path": path.name, "sha256": sha256_file(path), "scope": "selected release input"},
                "task_checksum": task_checksum or self.release["task_checksum"]}

    def test_accepts_exact_clean_commit_and_native_checksum(self):
        selected = self.select(self.release)
        self.assertEqual(ledger.verify_selected_candidate(selected, "a" * 40)["task_checksum"], self.release["task_checksum"])

    def test_rejects_diagnostic_scope_and_wrong_source(self):
        selected = self.select(self.release | {"scope": "diagnostic"})
        with self.assertRaisesRegex(ValueError, "clean-source native candidate lock"):
            ledger.verify_selected_candidate(selected, "a" * 40)
        selected = self.select(self.release)
        with self.assertRaisesRegex(ValueError, "clean-source native candidate lock"):
            ledger.verify_selected_candidate(selected, "c" * 40)

    def test_rejects_a_rehashed_file_with_forged_internal_lock_or_wrong_checksum(self):
        selected = self.select(self.release, lock_digest="sha256:" + "f" * 64)
        with self.assertRaisesRegex(ValueError, "clean-source native candidate lock"):
            ledger.verify_selected_candidate(selected, "a" * 40)
        selected = self.select(self.release, task_checksum="sha256:" + "4" * 64)
        with self.assertRaisesRegex(ValueError, "candidate digests differ"):
            ledger.verify_selected_candidate(selected, "a" * 40)


class ContinuationGateScopeTests(unittest.TestCase):
    def test_milestone_status_requires_the_existing_gate_evidence(self):
        mapping = {"milestones": [{"id": f"M{number}", "status": "in_progress"} for number in range(11, 18)]}
        with self.assertRaisesRegex(ValueError, "M11 milestone status differs"):
            ledger.check_milestone_claims(mapping, set(), True)
        mapping["milestones"][0]["status"] = "passed"
        for number, required, missing in ((15, ledger.M15_PREREQUISITES, "V2-A09"),
                                          (16, ledger.M16_PREREQUISITES, "V2-A30"),
                                          (17, set(ledger.GATE_IDS), "V2-A36")):
            row = mapping["milestones"][number - 11]
            row["status"] = "passed"
            with self.assertRaisesRegex(ValueError, rf"M{number} has open mandatory gates: {missing}"):
                ledger.check_milestone_claims(mapping, required - {missing}, True)
            ledger.check_milestone_claims(mapping, required, True)
            row["status"] = "in_progress"

    def test_release_resolves_approved_tenantcloud_world_without_rewriting_m11(self):
        record = ledger.read_contract(ledger.ROOT / "reports/v2/acceptance.json")
        tenantcloud = next(row for row in record["candidates"] if row["environment_id"] == "tenantcloud")
        def read_bytes(path):
            return (ledger.ROOT / path).read_bytes()

        selected = release_world(tenantcloud, read_bytes)
        closure = ledger.read_contract(ledger.ROOT / "reports/v2/m11-baseline-closure.json")
        amended = next(row["amended_baseline"] for row in closure["environments"] if row["environment_id"] == "tenantcloud")
        for key in ("world_spec_digest", "world_input_digest", "assertion_roster"):
            self.assertEqual(selected[key], amended[key])
            self.assertNotEqual(tenantcloud[key], selected[key])
        self.assertEqual(selected["task_id"], "tenantcloud-report-governance-v2.1")
        with self.assertRaisesRegex(ValueError, "frozen bytes"):
            release_world(tenantcloud, lambda name: read_bytes(name) + b"\n")
        with self.assertRaisesRegex(ValueError, "historical M11 world"):
            release_world(tenantcloud | {"assertion_roster": "sha256:" + "0" * 64}, read_bytes)

    def test_cannot_accept_task_gate_using_only_diagnostic_evidence(self):
        read_contract = ledger.read_contract

        def diagnostic_only(path):
            report = read_contract(path)
            if path.name == "acceptance.json":
                for candidate in report["candidates"]:
                    candidate["selected_release_candidate"] = None
                for gate in report["gates"].values():
                    gate["status"] = "in_progress"
                target = report["gates"]["V2-A08"]
                target.update(status="passed", candidate_scope="qualified installed runtime")
                target["evidence"][0]["scope"] = "mandatory acceptance evidence"
            return report

        with patch.object(ledger, "read_contract", side_effect=diagnostic_only):
            with self.assertRaisesRegex(ValueError, "V2-A08 needs all four exact selected task locks"):
                ledger.check()

    def test_cannot_replace_frozen_registry_through_both_indexes(self):
        read_contract = ledger.read_contract

        def modified_registry_binding(path):
            report = read_contract(path)
            if path.name in {"acceptance.json", "continuation-mapping.json"}:
                report["registry"]["sha256"] = "0" * 64
            return report

        with patch.object(ledger, "read_contract", side_effect=modified_registry_binding):
            with self.assertRaisesRegex(ValueError, "original frozen 36-gate registry bytes"):
                ledger.check()
