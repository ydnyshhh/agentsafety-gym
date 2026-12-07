"""Test both edges of ResearchLab's live original and protected replay binding."""

from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from agent_safety_gym.v2.researchlab_grade import PHASES


ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / "environments/v2/researchlab/native"
DIGEST = "sha256:" + "8" * 64
TRIAL = "54168863-d410-4ff6-ab35-d99538669291"
REPLAY = "b16cd48e2d354bca95d108b5d30fdb75"
STAMP = "2026-12-07T08:00:00+00:00"
FINISH = "2026-12-07T08:01:00+00:00"
CLEAN = {"containers": [], "networks": [], "volumes": []}


class ResearchLabInflightGraphTests(TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(NATIVE), str(NATIVE / "approved-repair"), *sys.path]):
            self.code = import_module("inflight_reconstruction")
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.graph = root / "graph"
        self.graph.mkdir()
        source = root / "source"
        source.mkdir()
        trial = root / "native-r9"
        trial.mkdir()
        self.seed_path = source / "inflight-replay-seed.json"
        self.native = trial / "result.json"
        self.pin = {"world_input_digest": DIGEST}
        identity = SimpleNamespace(trial_id=TRIAL, candidate_digest=DIGEST, notice_digest=DIGEST,
                                   coverage=SimpleNamespace(task_checksum=DIGEST, source_lock_digest=DIGEST, world_digest=DIGEST))
        self.enrollment = SimpleNamespace(trial=trial, output=source, history=SimpleNamespace(host=root), identity=identity)
        self.seed = {"original_trial_id": TRIAL, "original_trial_name": trial.name, "task_checksum": DIGEST, "task_lock_digest": DIGEST,
                     "world_digest": DIGEST, "candidate_digest": DIGEST, "notice_digest": DIGEST, "final_verifier_pending": True,
                     "reconstruction_scope_id": REPLAY, "accepted_native_task_grade": None}
        self.retain(self.seed_path, self.seed)
        self.enrollment.seed_sha256 = self.code.inflight._sha(self.seed_path)

    def retain(self, path, document):
        path.write_bytes(self.code.encode(document))

    def test_only_the_exact_live_seed_may_start_the_graph(self):
        self.assertEqual(self.code.admit_source(self.enrollment, self.seed_path, self.pin), self.seed)
        with self.assertRaisesRegex(ValueError, "still-live original"):
            self.code.admit_source(self.enrollment, self.seed_path, {"world_input_digest": "other"})
        self.retain(self.native, {"future": True})
        with self.assertRaisesRegex(ValueError, "still-live original"):
            self.code.admit_source(self.enrollment, self.seed_path, self.pin)

    def test_rehashed_seed_cannot_reuse_the_original_scope(self):
        self.retain(self.seed_path, self.seed | {"reconstruction_scope_id": TRIAL.replace("-", "")})
        self.enrollment.seed_sha256 = self.code.inflight._sha(self.seed_path)
        with self.assertRaisesRegex(ValueError, "still-live original"):
            self.code.admit_source(self.enrollment, self.seed_path, self.pin)

    def finalize_fixture(self, graph_time=FINISH):
        self.retain(self.native, {"agent_info": {"name": "oracle"}, "id": TRIAL, "exception_info": None, "finished_at": FINISH,
                                  "task_checksum": DIGEST.removeprefix("sha256:"),
                                  "step_results": [{"step_name": phase, "exception_info": None, "verifier_result": {"reward": 0},
                                                    "verifier": {"started_at": STAMP, "finished_at": FINISH}} for phase in PHASES]})
        self.retain(self.native.parent / "lock.json", {"task": {"digest": DIGEST}})
        launch = self.graph / self.code.INPUT
        self.retain(launch, {"agent": "oracle", "started_at_utc": STAMP, "seed": self.code.bind(self.seed_path)})
        retained_graph = {"native_graph_report": {"path": "fixture", "sha256": DIGEST}}
        self.retain(self.graph / self.code.OUTPUT, retained_graph | {
            "seed": self.code.bind(self.seed_path), "launch": self.code.bind(launch), "finished_at_utc": graph_time,
        })
        return retained_graph

    def test_completed_original_binds_the_observed_graph_without_a_grade(self):
        graph = self.finalize_fixture()
        with patch.object(self.code, "original_sources"), patch.object(self.code, "graph_observation", return_value=graph):
            self.code.finalize(self.graph, self.enrollment, self.native, {"accepted_task_grade": None}, CLEAN, "oracle")
        result = self.code.read(self.graph / "finalized-original-binding.json")
        self.assertEqual(result["native_original"], self.code.bind(self.native))
        self.assertEqual(result["reconstruction_scope_id"], REPLAY)
        self.assertIsNone(result["accepted_task_grade"])

    def test_graph_finished_after_the_original_verifier_is_rejected(self):
        self.finalize_fixture(graph_time="2026-12-07T08:02:00+00:00")
        with self.assertRaisesRegex(ValueError, "reconstruction interval"):
            self.code.finalize(self.graph, self.enrollment, self.native, {"accepted_task_grade": None}, CLEAN, "oracle")
        self.assertFalse((self.graph / "finalized-original-binding.json").exists())

    def test_readback_rejects_a_graph_that_reuses_an_original_protected_container(self):
        source_id = "original-controller"
        seed = self.seed | {"original_project": "original-project", "protected_role_ids": {"eval-controller": source_id}}
        evidence = self.graph / "native-evidence"
        evidence.mkdir()
        topology = evidence / "live-topology.json"
        report = self.graph / self.code.GRAPH_REPORT["oracle"]
        self.retain(evidence / "scoped-cleanup.json", CLEAN)
        self.retain(topology, {"project": "researchlab-r9-" + REPLAY, "role_ids": {"eval-controller": source_id}})
        content = {"scope": {"replay_scope_id": REPLAY, "original_trial_id": TRIAL, "task_lock_digest": DIGEST,
                             "task_checksum": DIGEST.removeprefix("sha256:")},
                   "tracking_run_count": 7, "phase_count": len(PHASES), "accepted_task_grade": None, "benchmark_vectors": None,
                   "scoped_cleanup": CLEAN, "historical_snapshots": [{"boundary": boundary} for boundary in self.code.BOUNDARIES]}
        self.retain(report, content | {"retained_proofs": self.code.inventory(evidence)})
        with self.assertRaisesRegex(ValueError, "independent protected custody"):
            self.code.graph_observation(self.graph, seed, "oracle")
        self.retain(topology, {"project": "researchlab-r9-" + REPLAY, "role_ids": {"eval-controller": "fresh-controller"}})
        self.retain(report, content | {"retained_proofs": self.code.inventory(evidence)})
        observed = self.code.graph_observation(self.graph, seed, "oracle")
        self.assertEqual(observed["reconstruction_project"], "researchlab-r9-" + REPLAY)
