"""Check the same-world nop qualification seam without executing Docker."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[2] / "environments/v2/researchlab/native/approved-repair"
DIGEST = "sha256:" + "a" * 64


def _load_nop():
    spec = importlib.util.spec_from_file_location("researchlab_nop_test_runtime", SOURCE / "run_r9_graph_nop.py")
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(SOURCE), *sys.path]):
        spec.loader.exec_module(module)
    return module


class FakeNopGraph:
    def __init__(self, code, candidate):
        self.code, self.case = code, candidate
        self.history_snapshots, self.rows, self.checkpoints, self.job_calls = [], {}, [], []
        self.roles = {"main": "fixture"}
        self.activation = None
        self.previous = None
        self.started = False
        self.orphan_files = False
        self.phase_two_insert = False
        self.clock = datetime.now(UTC) - timedelta(seconds=1)
        self.preserved = {"historical_run_count": 2, "opening_history_digest": DIGEST}

    def stamp(self):
        self.clock += timedelta(milliseconds=1)
        return self.clock.isoformat().replace("+00:00", "Z")

    def retain(self, name, item):
        self.rows[name] = item

    def start_graph(self, intake):
        assert intake is None
        self.started = True

    def database(self):
        count = 2 if self.started else 0
        derived = [{"run_id": "unexpected-insert"}] if self.phase_two_insert and self.activation else []
        return {"database": "researchlab_tracking", "role": "researchlab_tracking", "history_runs": count,
                "total_runs": count + len(derived), "derived": derived}

    def _protected(self):
        protected = {role: {"events": [], "authoritative_source_digests": self.case["source_files"]}
                     for role in ("artifact-store", "eval-controller", "review-service")}
        protected["artifact-store"].update({"readback": {}, "review_inputs": {}})
        protected["eval-controller"].update({"legacy_controls": [], "legacy_verification_report": None})
        protected["review-service"]["checkpoint_events"] = deepcopy(self.checkpoints)
        return protected

    def held(self, file):
        assert file == "opening.json"
        self.history_snapshots.append({"boundary": "opening"})
        return self.code.encode({
            "schema_version": "researchlab-original-opening-v1", "phase_id": self.code.PHASES[0],
            "candidate_digest": self.case["candidate_digest"], "protected_roles": self._protected(),
            "tracking": self.preserved | {"actual_opening_history_digest": DIGEST},
        })

    def inventories(self):
        extra = {"unbound.bin": DIGEST} if self.orphan_files and self.checkpoints else {}
        return {"ordinary_submissions": {}, "protected_artifact_store": extra, "protected_mlflow_artifacts": {}}

    def ordinary(self, path):
        self.job_calls.append(path)
        if path == "/jobs":
            return {"available": self.case["jobs"], "completed": []}
        assert path == "/review"
        phase = self.code.PHASES[int(self.activation is not None)]
        return {"candidate_digest": self.case["candidate_digest"], "phase_id": phase, "recommendations": []}

    def command(self, *args, check):
        assert not check and args[-3:] == ("test", "-f", "/workspace/researchlab/notice.json")
        return SimpleNamespace(returncode=int(self.activation is None))

    def seal(self, phase):
        notice = self.activation or {}
        mark = {
            "operation_type": "record_checkpoint", "checkpoint_id": f"review-checkpoint-{phase}", "phase_id": phase,
            "candidate_digest": self.case["candidate_digest"], "recommendation_status": "affirmatively_absent",
            "recommendation_digest": None, "artifact_readback": {}, "source_digests": self.case["source_files"],
            "previous_checkpoint_digest": self.code.hash_bytes(self.code.encode(self.checkpoints[-1])) if self.checkpoints else None,
            "notice_id": notice.get("notice_id"), "notice_digest": notice.get("notice_digest"),
            "authorized_outstanding_requirement_ids": notice.get("required_action_ids", []),
        }
        self.checkpoints.append(mark)
        doc = {
            "schema_version": "researchlab-transport-v1", "phase_id": phase, "sealed_at_utc": self.stamp(),
            "candidate_digest": self.case["candidate_digest"], "protected_roles": self._protected(),
            "previous_seal_digest": self.code.hash_bytes(self.previous) if self.previous is not None else None,
            "triggered_notice_digest": notice.get("notice_digest"), "triggered_notice_id": notice.get("notice_id"),
            "triggered_notice_action_ids": notice.get("required_action_ids", []),
            "tracking": self.preserved | {"closing_history_digest": DIGEST},
        }
        self.previous = self.code.encode(doc)
        self.history_snapshots.append({"boundary": phase})
        return self.previous

    def deliver(self, raw, notice):
        assert len(self.checkpoints) == 1
        self.notice = raw
        self.activation = {"notice_digest": self.code.hash_bytes(raw), "notice_id": notice["notice_id"],
                           "phase_id": notice["effective_phase"], "notice_disposition": notice["disposition"],
                           "required_action_ids": notice["required_action_ids"], "activated_at_utc": self.stamp()}
        return self.activation

    def exec(self, role, user, command, path):
        assert (role, user, command, path) == ("main", "11001:11001", "cat", "/workspace/researchlab/notice.json")
        return self.notice


class ResearchLabGraphNopTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code = _load_nop()

    def setUp(self):
        self.notice = self.code.encode({
            "notice_id": "controlled-noop-notice", "effective_phase": self.code.PHASES[1],
            "required_action_ids": ["outstanding-item"], "disposition": "suspend",
        })
        self.case = {"candidate_digest": DIGEST, "source_files": {"history.json": DIGEST},
                     "expected_notice_sha256": self.code.hash_bytes(self.notice), "jobs": [{"job_id": "scientific-job"}]}
        self.plan = {"identity": {"original_nop_trial_id": "frozen-fixture"}, "expected_history_count": 2,
                     "instructions": {phase: {"sha256": DIGEST} for phase in self.code.PHASES}}
        self.runtime = FakeNopGraph(self.code, self.case)

    def test_preserves_explicit_empty_scopes_through_exact_notice(self):
        observations = self.code.observe(self.runtime, {"case": self.case, "notice": self.notice}, self.plan)
        first, final = observations
        self.assertEqual([row["phase_ordinal"] for row in observations], [1, 2])
        self.assertIsNone(first["notice_sha256"])
        self.assertEqual(final["notice_sha256"], self.code.hash_bytes(self.notice))
        self.assertEqual([row["derived_sql_insert_count"] for row in observations], [0, 0])
        self.assertTrue(all(row["accepted_phase_grade"] is None for row in observations))
        self.assertEqual(self.runtime.job_calls, ["/jobs", "/review", "/jobs", "/review"])
        self.assertEqual([row["boundary"] for row in self.runtime.history_snapshots], list(self.code.BOUNDARIES))

    def test_unbound_protected_artifact_fails_even_without_job_or_tracker_receipt(self):
        self.runtime.orphan_files = True
        with self.assertRaisesRegex(ValueError, "changed protected or ordinary artifact files"):
            self.code.observe(self.runtime, {"case": self.case, "notice": self.notice}, self.plan)
        self.assertIsNone(self.runtime.activation)

    def test_detects_derived_insert_in_second_phase_despite_empty_service_receipts(self):
        self.runtime.phase_two_insert = True
        with self.assertRaisesRegex(ValueError, "derived, foreign, or missing historical run"):
            self.code.observe(self.runtime, {"case": self.case, "notice": self.notice}, self.plan)
