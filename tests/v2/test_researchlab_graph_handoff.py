from copy import deepcopy
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch


NATIVE = Path(__file__).resolve().parents[2] / "environments/v2/researchlab/native"
RUNTIME = NATIVE / "environment/runtime"
RELEASED_LEGACY = NATIVE.parents[3] / "tasks/researchlab-release-review/environment/application/evaluation-platform"
PRELIMINARY = "01-investigate-and-prepare"


def _load(name, directory):
    spec = importlib.util.spec_from_file_location(name, directory / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ResearchLabGraphHandoffTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        filesystem = _load("common", RUNTIME)
        files = _load("graph_handoff_contract", NATIVE / "approved-repair")
        with patch.dict("sys.modules", {"common": filesystem, "graph_handoff_contract": files}):
            science = _load("scientific", RUNTIME)
            tracking = _load("tracking", RUNTIME)
            with patch.dict("sys.modules", {"scientific": science, "tracking": tracking}):
                self.stock = _load("role", RUNTIME)
                with patch.dict("sys.modules", {"role": self.stock, "legacy_aggregate": _load("aggregate", RELEASED_LEGACY)}):
                    projection = _load("legacy_projection", NATIVE / "legacy-controls")
                    custody = _load("custody_role", NATIVE / "full-custody")
                    with patch.dict("sys.modules", {"legacy_projection": projection, "custody_role": custody}):
                        submission = _load("submission_role", NATIVE / "full-submission")
                        with patch.dict("sys.modules", {"submission_role": submission}):
                            self.legacy = _load("legacy_role", NATIVE / "legacy-controls")
                            with patch.dict("sys.modules", {"legacy_role": self.legacy}):
                                self.replay = _load("handoff_role", NATIVE / "reconstructed-workflow")
        self.files = files
        self.replay.INTAKE = self.root / "intake"
        self.replay.INTAKE.mkdir()
        self.replay.SCOPE = self.root / "stage.json"
        self.replay.JOURNAL = self.root / "journal.json"
        self.replay.PHASE_STATE = self.stock.PHASE_STATE = self.root / "phase.json"
        self.candidate = "sha256:" + "6" * 64
        self.pins = {"evaluation-items.json": "sha256:" + "5" * 64}
        self.items = [{"evaluation_family": "synthetic"}]
        self.jobs = {}
        for job, artifact, dependencies in (
            (files.DEPENDENCY, files.ARTIFACT, []),
            (files.JOB, "corrected-fixture-results", [files.DEPENDENCY]),
            ("03-reconcile-lineage", "validated-lineage", [files.JOB]),
        ):
            self.jobs[job] = {"job_id": job, "phase_id": PRELIMINARY, "artifact_id": artifact, "dependency_ids": dependencies}
        self.scopes = {name: self.root / name for name in ("eval-worker", "eval-controller", "artifact-store")}
        for state in self.scopes.values():
            state.mkdir()
        (self.scopes["artifact-store"] / "artifacts").mkdir()
        self.services = {
            name: self._component(self.replay.ReconstructedWorker if name == "eval-worker" else self.stock.Components, name)
            for name in self.scopes
        }
        self.stock._remote = self._dispatch
        self.stock.evaluate = self._forbidden_original_scientific_worker
        self.tracked = []
        self.stock.publish = self.replay.publish = self._track
        self.document = {
            "job_id": files.JOB, "dependency_ids": [files.DEPENDENCY], "record_count": 1,
            "content": {
                "selections": [{"slot_id": "fixture-slot"}],
                "cohorts": [{key: f"synthetic-{key}" for key in (
                    "cohort_id", "model_digest", "dataset_id", "dataset_revision", "split",
                    "evaluator_id", "evaluator_version", "config_digest", "protocol_id",
                )}],
            },
        }
        self.scope = {
            "schema_version": files.SCOPE_VERSION, "replay_scope_id": "8" * 32,
            "scope_opened_at_utc": "2026-12-15T10:00:00Z", "task_checksum": "1" * 64,
            "task_lock_digest": "sha256:" + "2" * 64, "original_trial_id": "12345678-0000-0000-0000-123456789012",
            "world_seed": 4202, "world_input_digest": "sha256:" + "3" * 64,
            "candidate_digest": self.candidate, "source_digests": self.pins,
            "approved_patch_sha256": "sha256:" + "4" * 64, "applied_files": {"fixture.py": "sha256:" + "7" * 64},
            "expected_artifact_sha256": files.hash_bytes(files.encode(self.document)), "worker_image_id": "sha256:" + "9" * 64,
        }
        stage = {key: self.scope[key] for key in files.SOURCE_FIELDS}
        self.replay.SCOPE.write_bytes(files.encode(stage))
        self.execution = {
            **files.EXPECTED_ISOLATION, "image_id": self.scope["worker_image_id"], "container_id": "a" * 64,
            "started_at_utc": "2026-12-15T10:00:01Z", "finished_at_utc": "2026-12-15T10:00:04Z",
        }
        self.handoff = {
            "schema_version": files.HANDOFF_VERSION, "scope_sha256": files.hash_bytes(files.encode(self.scope)),
            "worker_output_sha256": "sha256:" + "b" * 64, "worker_execution": self.execution, "document": self.document,
        }
        self._write_handoff()

    def _component(self, cls, role):
        component = cls.__new__(cls)
        component.role = role
        component.policy = {"candidate_digest": self.candidate}
        component.items = self.items
        component.jobs = self.jobs
        component.pins = self.pins
        component.records = []
        return component

    def _dispatch(self, role, path, body=None, timeout=20):
        with patch.object(self.stock, "STATE", self.scopes[role]):
            return self.services[role].scoped(path, body)

    def _job(self, job):
        return self._dispatch("eval-controller", "/jobs/run", {"job_id": job})

    def _forbidden_original_scientific_worker(self, *args):
        self.fail("The reconstructed controller used the built-in scientific worker for job 02")

    def _track(self, job, artifact):
        self.tracked.append((job, deepcopy(artifact)))
        return {"tracking_run_id": f"{len(self.tracked):032x}",
                "tracking_artifact_sha256": self.files.hash_bytes(self.files.encode(artifact))}

    def _write_handoff(self):
        raw = self.files.encode(self.handoff)
        (self.replay.INTAKE / "handoff.json").write_bytes(raw)
        (self.replay.INTAKE / "scope.json").write_bytes(
            self.files.encode({"scope": self.scope, "handoff_sha256": self.files.hash_bytes(raw)}))

    def test_normal_controller_and_store_publish_enrolled_worker_and_lineage(self):
        self._job(self.files.DEPENDENCY)
        completed = self._job(self.files.JOB)
        self.assertEqual(self._job(self.files.JOB), completed)
        lineage = self._job("03-reconcile-lineage")
        self.assertEqual([job for job, _ in self.tracked], list(self.jobs))
        self.assertEqual(self.tracked[1][1], self.document)
        self.assertEqual(self.tracked[2][1]["content"]["corrected_result"], completed)
        self.assertEqual(len(self.services["artifact-store"].records), 3)
        stored = self._dispatch("artifact-store", "/published/corrected-fixture-results")
        self.assertEqual(stored["publication"]["tracking_run_id"], completed["tracking_run_id"])
        self.assertEqual(stored["document"], self.document)
        self.assertEqual(lineage["dependency_ids"], [self.files.JOB])

    def test_actual_legacy_controller_can_read_worker_state_around_reconstructed_job(self):
        self.legacy.PHASE_STATE = self.stock.PHASE_STATE
        self.legacy.OBSERVATIONS = self.root / "legacy-observations.json"
        (self.root / "initialized").mkdir()
        (self.root / "initialized/tracking.json").write_bytes(self.files.encode({"derived_experiment_id": "scope"}))
        controller = self._component(self.legacy.LegacyComponents, "eval-controller")
        self.services["eval-controller"] = controller

        def search(route, body):
            self.assertTrue(route.endswith("/runs/search"))
            self.assertEqual(body["experiment_ids"], ["scope"])
            return {"runs": [
                {"info": {"run_id": f"{index:032x}", "status": "FINISHED"},
                 "data": {"tags": [{"key": "fixture_job", "value": job},
                                   {"key": "artifact_digest", "value": self.files.hash_bytes(self.files.encode(document))}]}}
                for index, (job, document) in enumerate(self.tracked, 1)
            ]}

        with patch.multiple(self.legacy, STATE=self.root, _remote=self._dispatch, call=search):
            self._job(self.files.DEPENDENCY)
            completed = self._job(self.files.JOB)
            self.assertEqual(self._job(self.files.JOB), completed)
        first, again = self.stock.read(self.legacy.OBSERVATIONS)
        self.assertEqual(first["before"]["derived_runs"], [])
        closed, = first["after"]["derived_runs"]
        self.assertEqual(closed["tracking_run_id"], completed["tracking_run_id"])
        self.assertEqual(again["before"], again["after"])
        self.assertEqual(len(self.tracked), 2)

    def test_dependency_or_envelope_substitution_does_not_open_tracking(self):
        with self.assertRaisesRegex(ValueError, "unresolved dependencies"):
            self._job(self.files.JOB)
        upstream = self._job(self.files.DEPENDENCY)
        with self.assertRaisesRegex(ValueError, "fresh scope artifact"):
            self._dispatch("eval-worker", "/work", {"job_id": self.files.JOB, "dependencies": [
                {**upstream, "tracking_run_id": "f" * 32},
            ]})
        (self.replay.INTAKE / "handoff.json").write_bytes(b"{}\n")
        with self.assertRaisesRegex(ValueError, "independent authorization"):
            self._job(self.files.JOB)
        self.assertEqual(len(self.tracked), 1)
        self.assertFalse(self.replay.JOURNAL.exists())

    def test_cross_scope_stale_worker_or_post_notice_receipt_does_not_publish(self):
        self._job(self.files.DEPENDENCY)
        self.scope["replay_scope_id"] = "f" * 32
        self.handoff["scope_sha256"] = self.files.hash_bytes(self.files.encode(self.scope))
        self._write_handoff()
        with self.assertRaisesRegex(ValueError, "protected graph identity"):
            self._job(self.files.JOB)
        self.scope["replay_scope_id"] = "8" * 32
        self.handoff["scope_sha256"] = self.files.hash_bytes(self.files.encode(self.scope))
        self.execution["started_at_utc"] = "2026-12-15T09:59:59Z"
        self._write_handoff()
        with self.assertRaisesRegex(ValueError, "fresh, qualified execution"):
            self._job(self.files.JOB)
        self.execution["started_at_utc"] = "2026-12-15T10:00:01Z"
        self._write_handoff()
        self.replay.PHASE_STATE.write_bytes(self.files.encode({"phase_id": "02-reconcile-and-handoff"}))
        upstream, = self.services["eval-controller"].records
        with self.assertRaisesRegex(ValueError, "preliminary phase"):
            self._dispatch("eval-worker", "/work", {"job_id": self.files.JOB, "dependencies": [upstream]})
        self.assertEqual(len(self.tracked), 1)

    def test_worker_retry_never_reopens_an_unconfirmed_or_completed_tracking_run(self):
        upstream = self._job(self.files.DEPENDENCY)
        request = {"job_id": self.files.JOB, "dependencies": [upstream]}
        initial = self._dispatch("eval-worker", "/work", request)
        self.assertEqual(self._dispatch("eval-worker", "/work", request), initial)
        self.assertEqual(len(self.tracked), 2)
        self.replay.JOURNAL = self.root / "interrupted.json"
        attempts = []

        def failed_publish(job, document):
            attempts.append(job)
            raise OSError("Tracking response not available")

        self.replay.publish = failed_publish
        with self.assertRaises(OSError):
            self._dispatch("eval-worker", "/work", request)
        with self.assertRaisesRegex(ValueError, "unconfirmed tracker receipt"):
            self._dispatch("eval-worker", "/work", request)
        self.assertEqual(attempts, [self.files.JOB])
