"""Exercise the original Harbor history hold without starting native resources."""

import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import Mock, patch
from uuid import uuid4


NATIVE = Path(__file__).resolve().parents[2] / "environments/v2/researchlab/native"
DIGEST = "sha256:" + "a" * 64


def _load_observer():
    spec = importlib.util.spec_from_file_location("researchlab_original_history_tests", NATIVE / "run_original_history.py")
    module = importlib.util.module_from_spec(spec)
    folders = (NATIVE, NATIVE / "approved-repair")
    aliases = {path.stem for folder in folders for path in folder.glob("*.py")}
    previous = {name: sys.modules.pop(name) for name in aliases if name in sys.modules}
    try:
        with patch.object(sys, "path", [*(str(folder) for folder in folders), *sys.path]):
            spec.loader.exec_module(module)
    finally:
        for name in aliases:
            sys.modules.pop(name, None)
        sys.modules.update(previous)
    return module


class ResearchLabOriginalHistoryImportTests(TestCase):
    def test_load_isolates_foreign_native_aliases_and_restores_them(self):
        foreign = {name: ModuleType(name) for name in ("materialize", "protocol", "run_transport")}
        with patch.dict(sys.modules, foreign):
            prior_graph = sys.modules.get("graph_history")
            observer = _load_observer()
            self.assertEqual(observer.PHASES, ("01-investigate-and-prepare", "02-reconcile-and-handoff"))
            self.assertTrue(all(sys.modules[name] is loaded for name, loaded in foreign.items()))
            self.assertIs(sys.modules.get("graph_history"), prior_graph)


class ResearchLabOriginalHistoryCaptureTests(IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = _load_observer()

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name)
        (self.output / "runner").mkdir()
        self.original = self.code.OriginalHistoryObserver(
            self.output, {"agent": "nop", "task_checksum": DIGEST, "task_lock_digest": DIGEST,
                          "tracker": {"image_id": DIGEST}},
            {}, b"{}", DIGEST,
        )
        self.phase = self.code.PHASES[0]
        self.uid = uuid4()

    def event(self, phase):
        return SimpleNamespace(trial_id=self.uid, trial_name="r9-native-fixture",
                               result=SimpleNamespace(task_checksum=DIGEST, step_results=[SimpleNamespace(step_name=phase)]),
                               lock=SimpleNamespace(task=SimpleNamespace(digest=DIGEST)))

    def setup_poll(self):
        self.original.preliminary_available.set()
        self.original.role_ids = {"state-evidence": "writer"}
        self.original._roles = Mock(return_value=({"main": {}, "state-evidence": {}}, self.original.role_ids))
        (self.original.host / "opening.json").write_bytes(b"authoritative opening")
        self.raw = self.code.encode({"phase_id": self.phase, "sealed_at_utc": self.code.stamp().isoformat()})
        return patch.multiple(self.code,
                              _grab_writer=Mock(side_effect=lambda writer, boundary: b"authoritative opening"
                                                if boundary == "opening" else self.raw),
                              _observe_boundary=Mock(return_value={"notice_absent": True}))

    async def test_opening_hook_finishes_before_ordinary_agent_execution(self):
        event = self.event(self.phase)
        order = []

        def opening():
            order.append("opening queried")
            self.original.preliminary_available.set()

        self.original._opening = Mock(side_effect=opening)
        await self.original.trial_started(event)
        await self.original.agent_started(event)
        order.append("agent released")
        self.assertEqual(order, ["opening queried", "agent released"])
        with self.assertRaisesRegex(ValueError, "before the qualified original preliminary closure"):
            await self.original.agent_started(self.event(self.code.PHASES[1]))
        self.original.closed[self.phase].set()
        await self.original.agent_started(self.event(self.code.PHASES[1]))

    async def test_native_writer_ack_waits_for_exact_row_census(self):
        order = []
        self.original._history = Mock(side_effect=lambda *args: order.append("SQL and API custody retained"))
        with self.setup_poll(), patch.object(self.code, "docker", side_effect=lambda *args: order.append("writer acknowledged")) as ack:
            self.original.poll()
        self.assertEqual(order, ["SQL and API custody retained", "writer acknowledged"])
        self.assertEqual(ack.call_args.args[-3:], ("ack", self.phase, self.code.hash_bytes(self.raw)))
        self.assertTrue(self.original.closed[self.phase].is_set())
        self.assertEqual((self.original.host / f"{self.phase}.json").read_bytes(), self.raw)

    async def test_census_failure_can_neither_ack_now_nor_allow_verification(self):
        event = self.event(self.phase)
        await self.original.trial_started(event)
        self.original._history = Mock(side_effect=ValueError("independent native sources differ"))
        with self.setup_poll(), patch.object(self.code, "docker") as ack:
            with self.assertRaisesRegex(ValueError, "independent native sources differ"):
                self.original.poll()
        ack.assert_not_called()
        self.assertFalse(self.original.closed[self.phase].is_set())
        with patch.object(self.original.closed[self.phase], "wait", return_value=False):
            with self.assertRaisesRegex(ValueError, "cannot proceed before trusted SQL/API history"):
                await self.original.verification_started(event)
