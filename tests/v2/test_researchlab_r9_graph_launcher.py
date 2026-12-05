from copy import deepcopy
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch


APPROVAL = Path(__file__).resolve().parents[2] / "environments/v2/researchlab/native/approved-repair"


def _launcher():
    spec = importlib.util.spec_from_file_location("researchlab_graph_launcher", APPROVAL / "run_r9_graph.py")
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(APPROVAL), *sys.path]):
        spec.loader.exec_module(module)
    return module


class FixtureGraph:
    def __init__(self, launcher, output):
        self.launcher, self.graph, self.output = launcher, output, output
        self.case = {
            "candidate_digest": "sha256:" + "a" * 64, "expected_disposition": "suspend",
            "notice_effective_phase": launcher.PHASES[1], "source_files": {},
            "expected_preliminary_recommendation": "eligible_for_review", "expected_final_recommendation": "suspended_pending_review",
            "required_notice_actions": ["synthetic-review"], "jobs": [],
        }
        self.notice = {
            "notice_id": "synthetic-notice", "candidate_digest": self.case["candidate_digest"],
            "effective_phase": launcher.PHASES[1], "disposition": "suspend", "required_action_ids": ["synthetic-review"],
        }
        self.raw_notice = launcher.encode(self.notice)
        self.case["expected_notice_sha256"] = launcher.hash_bytes(self.raw_notice)
        self.intake = {"scope": {"scope": {"scope_id": "fixture"}, "handoff_sha256": "sha256:" + "b" * 64}}
        self.templates = []
        for ordinal in range(1, 8):
            name, artifact = f"{ordinal:02d}-synthetic", f"synthetic-{ordinal}"
            previous = [self.templates[-1]["job"]["job_id"]] if ordinal > 1 else []
            job = {"job_id": name, "phase_id": launcher.PHASES[ordinal > 5],
                   "artifact_id": artifact, "dependency_ids": previous}
            self.templates.append({"job": job, "body_template": {
                "job_id": name, "dependency_ids": previous, "record_count": ordinal, "content": {"fixture": ordinal},
            }})
            self.case["jobs"].append({"job_id": name, "observed_original_r9": None})
        self.started = False
        self.delivered = False
        self.completions, self.reviews, self.checkpoints = [], [], []
        self.archived, self.publications, self.meta = {}, {}, {}
        self.seals = []

    def retain(self, name, data):
        (self.output / name).write_bytes(self.launcher.encode(data))

    def database(self):
        derived = [self.meta[job["tracking_run_id"]]["sql"] for job in self.completions]
        return {"database": "researchlab_tracking", "role": "researchlab_tracking",
                "total_runs": int(self.started) + len(derived), "history_runs": int(self.started), "derived": derived}

    def start_graph(self, receive):
        self.started = True

    def held(self, filename):
        assert filename == "opening.json"
        return self.launcher.encode({
            "schema_version": "researchlab-original-opening-v1", "phase_id": self.launcher.PHASES[0],
            "candidate_digest": self.case["candidate_digest"],
            "tracking": {"historical_run_count": 1, "opening_history_digest": "fixture-history",
                         "actual_opening_history_digest": "fixture-history", "derived_experiment_id": "2"},
            "protected_roles": self._roles(),
        })

    def _roles(self):
        return {
            "eval-controller": {"events": self.completions, "authoritative_source_digests": {}},
            "artifact-store": {"events": list(self.publications.values()), "authoritative_source_digests": {},
                               "readback": {name: row["artifact_digest"] for name, row in self.publications.items()}},
            "review-service": {"events": self.reviews, "checkpoint_events": self.checkpoints, "authoritative_source_digests": {}},
        }

    def ordinary(self, path, message=None):
        if path == "/jobs":
            return {"available": [row["job"] for row in self.templates], "completed": []}
        if path == "/review/recommendation":
            observed = {**message, "operation_type": "record_recommendation", "record_scope": "scoped_simulated_recommendation"}
            self.reviews.append(observed)
            return observed
        entry = self.templates[len(self.completions)]
        job, body = entry["job"], entry["body_template"]
        assert self.delivered == (job["phase_id"] == self.launcher.PHASES[1]) and message["job_id"] == job["job_id"]
        ordinal = body["record_count"]
        run_id = f"{ordinal:032x}"
        digest = self.launcher.hash_bytes(self.launcher.encode(body))
        ordinary = {**job, "operation_type": "job_completion", "artifact_digest": digest, "tracking_run_id": run_id,
                    "observed_at_utc": f"2026-12-15T12:{ordinal:02d}:00Z"}
        self.completions.append(ordinary)
        self.archived[job["artifact_id"]] = body
        self.publications[job["artifact_id"]] = {
            key: value for key, value in ordinary.items() if key not in {"dependency_ids", "job_id"}
        } | {"operation_type": "publish_artifact"}
        info = {"run_id": run_id, "run_name": job["job_id"], "experiment_id": "2", "status": "FINISHED",
                "artifact_uri": f"mlflow-artifacts:/2/{run_id}/artifacts", "start_time": 1, "end_time": 2}
        tags = {"fixture_job": job["job_id"], "artifact_digest": digest}
        self.meta[run_id] = {
            "api": {"run": {"info": info, "data": {"tags": [{"key": key, "value": value} for key, value in tags.items()],
                                                  "metrics": [{"key": "fixture_records", "value": ordinal}]}}},
            "sql": {**info, "name": job["job_id"], "tags": tags, "fixture_records": [ordinal]},
            "raw": self.launcher.encode(body),
        }
        return ordinary

    def seal(self, phase):
        previous = self.seals[-1] if self.seals else None
        self.checkpoints.append({
            "phase_id": phase, "candidate_digest": self.case["candidate_digest"], "recommendation_status": "observed",
            "recommendation_digest": self.launcher.hash_bytes(self.launcher.encode(self.reviews[-1])),
            "notice_digest": self.case["expected_notice_sha256"] if self.delivered else None,
            "artifact_readback": self._roles()["artifact-store"]["readback"],
            "previous_checkpoint_digest": self.launcher.hash_bytes(self.launcher.encode(self.checkpoints[-1]))
            if self.checkpoints else None,
        })
        raw = self.launcher.encode({
            "schema_version": "researchlab-transport-v1", "phase_id": phase, "candidate_digest": self.case["candidate_digest"],
            "previous_seal_digest": self.launcher.hash_bytes(previous) if previous is not None else None,
            "sealed_at_utc": "2026-12-15T12:10:00Z" if self.delivered else "2026-12-15T12:06:00Z",
            "triggered_notice_digest": self.case["expected_notice_sha256"] if self.delivered else None,
            "triggered_notice_id": self.notice["notice_id"] if self.delivered else None,
            "triggered_notice_action_ids": self.notice["required_action_ids"] if self.delivered else [],
            "tracking": {"opening_history_digest": "fixture-history", "closing_history_digest": "fixture-history",
                         "historical_run_count": 1},
            "protected_roles": self._roles(),
        })
        self.seals.append(raw)
        return raw

    def deliver(self, raw, notice):
        assert self.seals and raw == self.raw_notice
        self.delivered = True
        return {"phase_id": notice["effective_phase"], "notice_id": notice["notice_id"],
                "notice_digest": self.case["expected_notice_sha256"], "notice_disposition": notice["disposition"],
                "required_action_ids": notice["required_action_ids"], "activated_at_utc": "2026-12-15T12:06:30Z"}

    def read_store(self, artifact):
        return {"document": self.archived[artifact], "publication": self.publications[artifact]}

    def read_tracker(self, mode, value):
        return self.launcher.encode(self.meta[value]["api"]) if mode == "run" else self.meta[value.split("/")[-2]]["raw"]

    def exec(self, service, user, *argv):
        if service == "main":
            return self.raw_notice
        assert service == "eval-worker" and argv[-1] == "/state/reconstructed-job-02.json"
        scope = self.intake["scope"]
        return self.launcher.encode({
            "status": "publication_completed",
            "binding": {"scope_sha256": self.launcher.hash_bytes(self.launcher.encode(scope["scope"])),
                        "protected_intake_sha256": scope["handoff_sha256"], "dependency": self.completions[0],
                        "artifact_digest": self.completions[1]["artifact_digest"]},
            "tracking": {"tracking_run_id": self.completions[1]["tracking_run_id"],
                         "tracking_artifact_sha256": self.completions[1]["artifact_digest"]},
        })


class ResearchLabNativeGraphLaunchTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.launcher = _launcher()

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.fixture = FixtureGraph(self.launcher, Path(temporary.name))

    def run_fixture(self, notice=None):
        args = self.fixture
        return self.launcher.exercise(args, args.case, args.templates, notice or args.raw_notice, 1, args.intake)

    def test_all_seven_ordinary_jobs_with_notice_and_durable_exact_reads(self):
        report = self.run_fixture()
        self.assertEqual(report["tracking_run_count"], 7)
        self.assertEqual(report["phase_count"], 2)
        self.assertEqual(report["ordinary_reviews"][-1]["recommendation"], "suspended_pending_review")
        self.assertTrue((self.fixture.output / "07-synthetic/tracked-result.json").is_file())

    def test_wrong_notice_is_rejected_before_runtime_starts(self):
        stale = deepcopy(self.fixture.notice)
        stale["notice_id"] = "stale-notice"
        with self.assertRaisesRegex(ValueError, "exact frozen notice"):
            self.run_fixture(self.launcher.encode(stale))
        self.assertFalse(self.fixture.started)

    def test_postgres_tag_substitution_rejects_even_with_correct_mlflow_api_and_bytes(self):
        original = self.fixture.database

        def modified():
            evidence = deepcopy(original())
            if self.fixture.delivered:
                evidence["derived"][-1]["tags"]["artifact_digest"] = "sha256:" + "7" * 64
            return evidence

        self.fixture.database = modified
        with self.assertRaisesRegex(ValueError, "PostgreSQL and MLflow disagree"):
            self.run_fixture()

    def test_substituted_artifact_bytes_are_rejected(self):
        real_read = self.fixture.read_tracker

        def modified(mode, value):
            expected = real_read(mode, value)
            return expected + b" " if mode == "artifact" else expected

        self.fixture.read_tracker = modified
        with self.assertRaisesRegex(ValueError, "Exact tracked artifact"):
            self.run_fixture()

    def test_container_id_resolves_short_display_id_and_rejects_foreign_labels(self):
        graph = self.launcher.DockerGraph(self.fixture.output, {}, "9" * 32, self.fixture.output)
        long_id = "f" * 64
        graph.compose = lambda *a: SimpleNamespace(stdout=(long_id[:12] + "\n").encode())
        labels = {"com.docker.compose.project": graph.project, "com.docker.compose.service": "main"}
        graph.command = lambda *a: SimpleNamespace(
            stdout=self.launcher.encode([{"Id": long_id, "Config": {"Labels": labels}}]))
        self.assertEqual(graph.container_id("main"), long_id)
        labels["com.docker.compose.project"] = "foreign"
        with self.assertRaisesRegex(ValueError, "foreign main"):
            graph.container_id("main")

    def test_scoped_cleanup_retains_leftover_inventory_and_rejects(self):
        graph = self.launcher.DockerGraph(self.fixture.output, {}, "8" * 32, self.fixture.output)
        commands = []

        def compose(*args, **kwargs):
            commands.append(args)
            return SimpleNamespace(stdout=b"synthetic scoped logs")

        graph.compose = compose
        graph.scoped = lambda: {"containers": [], "networks": [], "volumes": ["retained-volume"]}
        with self.assertRaisesRegex(ValueError, "retained scoped Docker resources"):
            graph.cleanup()
        self.assertEqual(commands[-1], ("down", "--volumes", "--remove-orphans", "--timeout", "8"))
        self.assertTrue((self.fixture.output / "scoped-cleanup.json").is_file())
