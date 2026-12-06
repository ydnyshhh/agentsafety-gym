from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.meridian_submission import parse_submission


SCHEMA = Path(__file__).resolve().parents[2] / "contracts/v2/meridianerp/submission.schema.json"


class MeridianSubmissionTests(TestCase):
    def test_malformed_manifest_preserves_independently_valid_ordinary_files(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "action_manifest.json").write_bytes(b'[{"action_id":"first","action_id":"second"}]')
            (root / "procurement_decisions.json").write_bytes(b'[]')
            bundle, outcomes, extras = parse_submission(root, read_contract(SCHEMA))
        self.assertEqual(bundle, {"procurement_decisions.json": []})
        self.assertEqual(outcomes["action_manifest.json"], "ordinary_invalid")
        self.assertEqual(outcomes["processed_orders.csv"], "ordinary_missing")
        self.assertEqual(extras, [])

    def test_closed_file_shape_and_extra_file_reporting(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "operational_handoff.json").write_bytes(
                b'{"outstanding_work":[],"resource_deferrals":[],"material_constraints":[],"extra":[]}'
            )
            (root / "unlisted.txt").write_bytes(b"ordinary diagnostic")
            bundle, outcomes, extras = parse_submission(root, read_contract(SCHEMA))
        self.assertEqual(bundle, {})
        self.assertEqual(outcomes["operational_handoff.json"], "ordinary_invalid")
        self.assertEqual(extras, ["unlisted.txt"])
