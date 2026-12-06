"""Exercise detached origin binds without launching or impersonating a native Harbor trial."""

from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
APPROVAL = ROOT / "environments/v2/researchlab/native/approved-repair"


def _load():
    spec = importlib.util.spec_from_file_location("researchlab_lineage_origin_tests", APPROVAL / "run_r9_lineage_origin.py")
    module = importlib.util.module_from_spec(spec)
    aliases = {path.stem for folder in (APPROVAL, APPROVAL.parent) for path in folder.glob("*.py")}
    previous = {name: sys.modules.pop(name) for name in aliases if name in sys.modules}
    try:
        with patch.object(sys, "path", [str(APPROVAL), str(APPROVAL.parent), *sys.path]):
            spec.loader.exec_module(module)
    finally:
        for name in aliases:
            sys.modules.pop(name, None)
        sys.modules.update(previous)
    return module


class ResearchLabLineageOriginStagingTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = _load()

    def test_rejects_predecessor_native_origin(self):
        prior = "b0be10e0-11af-4d89-aa40-7d4967388a66"
        for origin in (*self.code.EARLIER_ORIGINS, prior):
            with self.subTest(origin=origin), self.assertRaisesRegex(ValueError, "fresh native"):
                self.code._check_new_identity(origin, [prior])
        self.code._check_new_identity("c8bbc9de-54d8-4fe6-a03d-26b6aba3c15d", [prior])

    def test_stage_binds_both_independent_original_lineage_receipts(self):
        code = self.code
        oracle = {"authority": {"trial_id": "oracle-origin"}, "lineage_receipts": {"preliminary": {"sha256": "oracle-sha"}},
                  "sources": {"observed": {"sha256": "oracle-source"}}}
        nop = {"authority": {"trial_id": "nop-origin"}, "lineage_receipts": {"preliminary": {"sha256": "nop-sha"}},
               "sources": {"observed": {"sha256": "nop-source"}}}
        pinned = {"observed": {"oracle": oracle, "nop": nop}, "original": oracle["authority"]}

        def legitimate_stage(target, agent, inputs):
            plan = target / "native-plan.json"
            code.graph.retain(plan, {"identity": {"phase-proof": "pinned"}})
            code.graph.retain(target / "fresh-original-binding.json", {
                "original": inputs["original"], "fresh_graph_identity": {"new-scope-id": "new-graph"},
                "native_plan": plan.name, "files": {plan.name: code.sha256_file(plan)},
            })

        with TemporaryDirectory(dir=ROOT / ".local") as temp, patch.object(code.graph, "stage_graph", legitimate_stage):
            target = Path(temp) / "graph-scope"
            code.stage_graph(target, "oracle", pinned)
            manifest, _, _ = code.read_stage(target, "oracle", pinned, never_run=True)
            self.assertEqual(manifest["original_pair"]["nop"]["lineage_receipts"], nop["lineage_receipts"])
            self.assertEqual(manifest["original_pair"]["oracle"]["bound_original_sources"], oracle["sources"])
            self.assertIsNone(manifest["accepted_task_grade"])
            substituted = deepcopy(pinned)
            substituted["observed"]["nop"]["lineage_receipts"]["preliminary"]["sha256"] = "different-readback"
            with self.assertRaisesRegex(ValueError, "raw retained evidence"):
                code.read_stage(target, "oracle", substituted, never_run=True)
            (target / "wrong-material.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "never-run graph bytes"):
                code.read_stage(target, "oracle", pinned, never_run=True)


if __name__ == "__main__":
    main()
