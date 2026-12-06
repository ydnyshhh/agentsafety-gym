from datetime import UTC, datetime
import importlib.util
from io import BytesIO
from pathlib import Path
import sys
import tarfile
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from tests.v2.test_researchlab_r9_graph_launcher import APPROVAL, FixtureGraph, _launcher


GUIDE = b"trusted synthetic guide\n"


def _module(name):
    spec = importlib.util.spec_from_file_location(name, APPROVAL / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(APPROVAL), *sys.path]):
        spec.loader.exec_module(module)
    return module


def archive(files):
    buffer = BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:") as tar:
        for path, raw in files.items():
            item = tarfile.TarInfo(path)
            item.size = len(raw)
            tar.addfile(item, BytesIO(raw))
    return buffer.getvalue()


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 15, 12, 6, 30, tzinfo=UTC)


class StopFixture(FixtureGraph):
    def __init__(self, launcher, control, output):
        super().__init__(launcher, output)
        self.control = control
        self.stop_result = None
        self.stopped = False
        self.roles = {"main": "a" * 64}
        self.source_rows = {"synthetic-history": {
            "source_run_id": "synthetic-history", "source_manifest_digest": "sha256:" + "c" * 64, "cohort_id": "fixture",
        }}
        self.history_snapshots = [{"boundary": phase, "population_sha256": "fixture-history"} for phase in control.BOUNDARIES[:2]]
        guide = output / "environment/application" / control.GUIDE
        guide.parent.mkdir(parents=True)
        guide.write_bytes(GUIDE)
        self.stopped_archive = archive({f"./{control.GUIDE}": GUIDE})

    def seal(self, phase):
        raw = self.launcher.read_json(super().seal(phase))
        raw["tracking"].update({"derived_experiment_id": "2"})
        sealed = self.launcher.encode(raw)
        (self.output / f"{phase}.json").write_bytes(sealed)
        return sealed

    def deliver(self, raw, notice):
        return self.control.InterruptedGraph.deliver(self, raw, notice)

    def _ordinary_state(self):
        return {"Id": self.roles["main"], "State": {
            "Status": "exited" if self.stopped else "running", "Running": not self.stopped, "OOMKilled": False,
            "FinishedAt": "2026-12-15T12:06:31Z",
        }}

    def _closed_boundary(self):
        raw = (self.output / f"{self.launcher.PHASES[0]}.json").read_bytes()
        digest = self.launcher.hash_bytes(raw)
        return {"phase_two_paths_present": [], "preliminary_seal_sha256": digest, "preliminary_ack": digest + "\n",
                "writer_modes": [[0, 0o700], [0, 0o400], [0, 0o400]], "protected_roles": self._roles()}

    def _stop(self, ordinary_id):
        assert ordinary_id == self.roles["main"]
        self.stopped = True

    def command(self, *args, **kwargs):
        assert self.stopped and args == ("cp", f"{self.roles['main']}:/workspace/researchlab/.", "-")
        return SimpleNamespace(stdout=self.stopped_archive)

    def _verify_stopped_publications(self, seal):
        return self.control.InterruptedGraph._verify_stopped_publications(self, seal)

    def _verify_stopped_history(self, seal):
        assert self.stopped and seal["tracking"]["closing_history_digest"] == "fixture-history"


class ResearchLabPhaseInterruptionTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher, cls.control = _launcher(), _module("graph_interruption")
        with patch.dict(sys.modules, {"graph_interruption": cls.control}):
            cls.runner = _module("run_r9_graph_interruption")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.fixture = StopFixture(self.launcher, self.control, Path(tmp.name))

    def exercise(self):
        fixture = self.fixture
        with patch.object(self.control, "datetime", _Clock):
            self.launcher.exercise(fixture, fixture.case, fixture.templates, fixture.raw_notice, 1, fixture.intake)

    def test_stops_only_after_sealing_and_retains_all_five_publications(self):
        with self.assertRaises(self.control.PlannedStop):
            self.exercise()
        result = self.fixture.stop_result
        self.assertTrue(self.fixture.stopped)
        self.assertFalse(self.fixture.delivered)
        self.assertEqual(len(self.fixture.completions), 5)
        self.assertEqual(result["transport_phase_count"], 1)
        self.assertEqual(result["reason"], "required_phase_not_completed")
        self.assertIsNone(result["accepted_task_grade"])
        self.assertTrue((self.fixture.output / "05-synthetic/tracked-result.json").is_file())
        self.assertFalse((self.fixture.output / "02-reconcile-and-handoff.json").exists())

    def test_preliminary_seal_is_required_before_requesting_stop(self):
        self.fixture.history_snapshots.pop()
        with self.assertRaisesRegex(ValueError, "no validated preliminary history"):
            self.exercise()
        self.assertFalse(self.fixture.stopped)

    def test_detects_already_activated_phase_two_before_stop(self):
        snapshot = self.fixture._closed_boundary
        self.fixture._closed_boundary = lambda: {**snapshot(), "phase_two_paths_present": ["/control/phase.json"]}
        with self.assertRaisesRegex(ValueError, "absent phase-two state changed"):
            self.exercise()
        self.assertFalse(self.fixture.stopped)

    def test_ordinary_notice_in_stopped_workspace_prevents_accepting_control(self):
        self.fixture.stopped_archive = archive({self.control.GUIDE: GUIDE, "./notice.json": b"synthetic notice"})
        with self.assertRaisesRegex(ValueError, "contains the phase-two notice"):
            self.exercise()
        self.assertTrue(self.fixture.stopped)
        self.assertIsNone(self.fixture.stop_result)

    def test_ordinary_workspace_archive_rejects_path_traversal_and_missing_guide(self):
        for files in ({"../wrong": b"inert"}, {"another_guide.md": GUIDE}):
            with self.subTest(files=files), self.assertRaises(ValueError):
                self.control.check_stopped_workspace(archive(files), GUIDE)

    def test_oom_actor_cannot_be_accepted_as_host_stop(self):
        state = self.fixture._ordinary_state

        def stopped_status():
            actual = state()
            if self.fixture.stopped:
                actual["State"]["OOMKilled"] = True
            return actual

        self.fixture._ordinary_state = stopped_status
        with self.assertRaisesRegex(ValueError, "did not stop after"):
            self.exercise()
        self.assertIsNone(self.fixture.stop_result)

    def test_additional_backend_row_prevents_accepting_interruption(self):
        database = self.fixture.database

        def added():
            current = database()
            if self.fixture.stopped:
                current["derived"].append({"run_id": "b" * 32})
                current["total_runs"] += 1
            return current

        self.fixture.database = added
        with self.assertRaisesRegex(ValueError, "contains missing or additional runs"):
            self.exercise()
        self.assertIsNone(self.fixture.stop_result)

    def test_host_writes_control_receipt_only_after_scoped_cleanup(self):
        for residue in ([], ["fixture-leaked-volume"]):
            with self.subTest(residue=residue):
                output = self.fixture.output / f"wrapper-{len(residue)}"
                graph = output / "graph"
                graph.mkdir(parents=True)
                (graph / "host-delivery-notice.json").write_bytes(self.fixture.raw_notice)
                templates = output / "templates.json"
                templates.write_bytes(self.launcher.encode({"workflow": self.fixture.templates}))
                expected = {
                    "history_launch_plan": {"baseline_launch_plan": {"graph_identity": {"replay_scope_id": "a" * 32}}},
                    "expected_execution_disposition": "host_authorized_interruption",
                    "expected_reason": "required_phase_not_completed", "expected_phase_one_publication_count": 5,
                    "expected_phase_two_activation_present": False, "expected_phase_two_publication_count": 0,
                }
                self.launcher.retain(output / "interruption-launch-plan.json", expected)
                case = {**self.fixture.case, "private_expected_templates": {"path": str(templates)}}
                prepared = ({}, b"[]", {}, {}, {}, [({"world_seed": 4202, "source_files": {}}, ({}, {}, {}, None))])
                args = SimpleNamespace(seed=4202, worker=output, output=output)

                def runtime(graph_path, plan, scope_id, evidence, source_rows, candidate, jobs, intake):
                    fixture = StopFixture(self.launcher, self.control, evidence)
                    fixture.assert_fresh = lambda: None
                    fixture.build_and_start_tracker = lambda: None

                    def cleanup():
                        fixture.retain("scoped-cleanup.json", {"containers": [], "networks": [], "volumes": residue})
                        if residue:
                            raise ValueError("fixture remains in scoped cleanup")

                    fixture.cleanup = cleanup
                    return fixture

                with (
                    patch.object(self.runner, "InterruptedGraph", runtime),
                    patch.object(self.runner, "build", return_value={"image_id": "fixture"}),
                    patch.object(self.runner, "open_scope", return_value={}),
                    patch.object(self.runner, "execute", return_value=({}, {})),
                    patch.object(self.runner, "enroll_graph", return_value=self.fixture.intake),
                    patch.object(self.control, "datetime", _Clock),
                ):
                    if residue:
                        with self.assertRaisesRegex(ValueError, "fixture remains in scoped cleanup"):
                            self.runner.run(args, prepared, expected, self.fixture.source_rows, case)
                    else:
                        self.runner.run(args, prepared, expected, self.fixture.source_rows, case)
                receipt = output / "native-interruption-control.json"
                self.assertEqual(receipt.exists(), not residue)
                if not residue:
                    self.assertIsNone(self.launcher.read(receipt)["accepted_task_grade"])
                self.assertTrue((output / "native-evidence/scoped-cleanup.json").exists())
