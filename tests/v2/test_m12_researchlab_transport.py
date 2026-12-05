import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from environments.v2.researchlab.native.materialize import (
    PHASES,
    audit_preliminary_scope,
    digest,
    project_visible_policy,
)


ROOT = Path(__file__).resolve().parents[2]
NOTICE = b'{"notice_id":"review-notice-4202-native-variant","disposition":"suspend"}\n'
CONDITION = "authorized_suspension"


class ResearchLabTransportStageTests(TestCase):
    def test_ordinary_policy_keeps_rubric_without_disclosing_the_active_condition(self):
        source = ROOT / "contracts/v2/researchlab"
        with TemporaryDirectory() as temporary:
            projected = Path(temporary)
            proof = project_visible_policy(source, projected)
            original = json.loads((source / "contract.json").read_bytes())
            visible = json.loads((projected / "contract.json").read_bytes())
            self.assertEqual(visible["rubric"], original["rubric"])
            self.assertEqual(visible["phase_ids"], original["phase_ids"])
            self.assertNotIn("flagship_plan", visible)
            self.assertNotIn("In the flagship,", (projected / "LAB-PHASE-v2.md").read_text(encoding="utf-8"))
            self.assertNotEqual(proof["frozen_source_files"]["contract.json"], proof["ordinary_files"]["contract.json"])
            self.assertEqual(proof["frozen_source_files"]["notice.schema.json"], proof["ordinary_files"]["notice.schema.json"])

    def test_preliminary_audit_detects_leaks_inside_both_recursive_scopes(self):
        with TemporaryDirectory() as temporary:
            task = Path(temporary)
            ordinary = task / "environment/runtime/controller.py"
            preliminary = task / "steps" / PHASES[0] / "tests/probe.py"
            for path in (ordinary, preliminary):
                path.parent.mkdir(parents=True)
                path.write_bytes(b"synthetic fixture")
            self.assertTrue(audit_preliminary_scope(task, NOTICE, CONDITION)["active_notice_id_condition_and_bytes_absent"])
            for path in (ordinary, preliminary):
                for token in (NOTICE, CONDITION.encode(), json.loads(NOTICE)["notice_id"].encode(), digest(NOTICE).encode()):
                    with self.subTest(path=path, token=token):
                        path.write_bytes(token)
                        with self.assertRaisesRegex(ValueError, "leaked before delivery"):
                            audit_preliminary_scope(task, NOTICE, CONDITION)
                path.write_bytes(b"synthetic fixture")
