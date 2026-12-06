"""Check the new-original binding without creating native resources."""

import importlib.util
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch


APPROVAL = Path(__file__).resolve().parents[2] / "environments/v2/researchlab/native/approved-repair"


def _load():
    spec = importlib.util.spec_from_file_location("researchlab_fresh_origin_tests", APPROVAL / "run_r9_fresh_origin.py")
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


class FreshResearchLabOriginTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = _load()

    def test_rebinds_only_the_new_original_and_replay_scope(self):
        previous = dict.fromkeys(self.code.SOURCE_FIELDS, "frozen")
        previous["original_trial_id"] = "previous-original"
        previous["replay_scope_id"] = "a" * 32
        fresh = self.code.graph_identity(previous, "fresh-original", "b" * 32)
        self.assertEqual({key: value for key, value in fresh.items() if value != previous[key]},
                         {"original_trial_id": "fresh-original", "replay_scope_id": "b" * 32})
        self.assertEqual(previous["original_trial_id"], "previous-original")
        with self.assertRaisesRegex(ValueError, "new reconstruction scope"):
            self.code.graph_identity(previous, "fresh-original", "a" * 32)
        with self.assertRaisesRegex(ValueError, "newly bound original"):
            self.code.graph_identity(previous, "previous-original", "b" * 32)

    def test_worker_plan_references_only_fresh_originals_for_execution(self):
        planned = [{"seed": 4202, "source": "flagship"}, {"seed": 4203, "source": "alternate"}]
        old = {"applied_files": {"allowed.py": "frozen"}, "planned_cases": planned, "original_trial_id": "previous",
               "bundle_digest": "approved"}
        oracle = {"trial_id": "fresh-oracle", "native_result": "fresh-oracle-result", "report": "fresh-oracle-report",
                  "phase_sources": {phase: {"archived_patch": phase + "-patch", "manifest": phase + "-oracle"}
                                    for phase in self.code.PHASES}}
        nop = {"trial_id": "fresh-nop", "native_result": "fresh-nop-result",
               "phase_sources": {phase: {"manifest": phase + "-nop"} for phase in self.code.PHASES}}
        actual = {"02-evaluate-fixtures": {"artifact_digest": "real-corrected-artifact", "tracking_run_id": "fresh-run"}}
        refreshed = self.code.worker_plan(old, oracle, nop, actual)
        self.assertEqual(refreshed["bundle_digest"], old["bundle_digest"])
        self.assertEqual(refreshed["applied_files"], old["applied_files"])
        self.assertEqual(refreshed["original_trial_id"], oracle["trial_id"])
        self.assertEqual(refreshed["nop_trial_id"], nop["trial_id"])
        self.assertEqual(refreshed["original_tracking_run_id"], "fresh-run")
        self.assertEqual(refreshed["planned_cases"], planned[:1])

    def test_manifest_role_and_transfer_are_required_for_archive(self):
        source = "/vault/phase.json"
        entry = {"source": source, "service": "state-evidence", "status": "ok"}
        self.code._entry([entry], source, "state-evidence", "ok")
        with self.assertRaisesRegex(ValueError, "required scope"):
            self.code._entry([entry | {"status": "failed"}], source, "state-evidence", "ok")
        with self.assertRaisesRegex(ValueError, "required scope"):
            self.code._entry([entry | {"service": None}], source, "state-evidence", "ok")
