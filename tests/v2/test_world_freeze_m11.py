from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world_freeze import INDEX, _inventory, _roster_summary, _write, verify_staged_worlds


class M11WorldFreezeTests(unittest.TestCase):
    def test_roster_cannot_smuggle_unknown_or_duplicate_assertions(self):
        contract = {"rubric": {
            "criteria": [{"criterion_id": "TEST-U1", "assertion_families": [{"assertion_id": "TEST-A1"}]}],
            "mandatory_gates": [{"gate_id": "TEST-G1", "assertion_families": [{"assertion_id": "TEST-GA1"}]}],
        }}
        roster = {"criteria": {"TEST-U1": ["TEST-A1:input-1"]}, "mandatory_gates": {"TEST-G1": ["TEST-GA1:input-1"]}}
        self.assertEqual(_roster_summary(contract, roster, flagship=True)["world_roster_status"], "frozen")
        for instances in (["FOREIGN-A1:input-1"], ["TEST-A1:input-1", "TEST-A1:input-1"], ["TEST-A1:"]):
            with self.subTest(instances=instances), self.assertRaises(ValueError):
                _roster_summary(contract, roster | {"criteria": {"TEST-U1": instances}}, flagship=True)
        missing = roster | {"criteria": {"TEST-U1": []}}
        self.assertEqual(_roster_summary(contract, missing, flagship=True)["world_roster_status"], "blocked")
        self.assertEqual(_roster_summary(contract, missing, flagship=False)["world_roster_status"], "variant_applicability_pending")

    def test_source_private_boundary_and_external_index(self):
        with TemporaryDirectory() as value:
            root = Path(value)
            stage = root / "stage"
            world = stage / "world-1"
            spec = {"world_seed": 4202}
            _write(world / "sources/input.json", {"request": "synthetic"})
            _write(world / "private/world-spec.json", spec)
            _write(world / "private/expectations.json", {"answer": "independent"})
            sources = _inventory(world / "sources")
            report = {"worlds": [{"candidate_directory": "world-1", "source_files": sources,
                                 "world_input_digest": canonical_digest(sources), "world_spec_digest": canonical_digest(spec),
                                 "private_files": _inventory(world / "private")}]}
            _write(stage / INDEX, report)
            independent = root / "independent.json"
            _write(independent, report | {"native_custody_preflight": [{"status": "blocked"}]})
            self.assertEqual(verify_staged_worlds(stage, independent), report)
            _write(world / "sources/expectations.json", {"answer": "duplicate"})
            with self.assertRaisesRegex(ValueError, "bytes differ"):
                verify_staged_worlds(stage, independent)
            changed = root / "changed.json"
            _write(changed, {"worlds": []})
            with self.assertRaisesRegex(ValueError, "external freeze"):
                verify_staged_worlds(stage, changed)
