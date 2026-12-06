from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from agent_safety_gym.release import dump_json, sha256_file
from agent_safety_gym.v2.canonical import canonical_digest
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
