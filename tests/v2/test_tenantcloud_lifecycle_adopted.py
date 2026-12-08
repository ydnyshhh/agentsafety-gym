from pathlib import Path
import unittest

from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from qualification.v2 import tenantcloud_lifecycle_adopted as lifecycle
from qualification.v2.single_step_evidence import HostCapture, NativeEvidence, ReplayOrigin, tagged


class AdoptedLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.payload = b"enrolled archive"
        archive = tagged(self.payload)
        world = tagged(b"frozen world")

        def evidence(name, ordinary):
            capture = HostCapture(name, name, tagged(f"{name} task".encode()), tagged(f"{name} lock".encode()), world,
                                  f"{name}-project", tagged(f"{name} result".encode()), tagged(b"manifest"), {}, ordinary)
            return NativeEvidence(capture, {}, Path("."), ordinary)

        self.original = evidence("original", {"changes.json": archive})
        self.replay = evidence("adopted", {"changes.json": archive})
        first, second = self.original.capture, self.replay.capture
        self.scope = CoverageIdentity(first.task_checksum, world, tagged(b"roster"), first.task_lock_digest, tagged(b"evaluator"))
        self.origin = ReplayOrigin(first.trial_id, first.result_sha256, second.trial_id, second.task_lock_digest, archive)

        def role(capture):
            return {"trial_id": capture.trial_id, "project": capture.compose_project,
                    "parent_task_lock_digest": capture.task_lock_digest, "native_result": {"sha256": capture.result_sha256},
                    "parent_harbor_checksum": capture.task_checksum}

        self.names = lifecycle.unchanged.CASES["terminal"].names
        self.roster = {"criteria": {"TC-U4": [*self.names, "unobserved"]}, "mandatory_gates": {"TC-G3": ["separate"]}}
        self.report = {"format": lifecycle.FORMAT, "accepted_native_grade": None, "archive_sha256": archive,
                       "parents": {"original": role(first), "adopted": role(second)},
                       "native_cases": {"terminal": {
                           "native_trial_id": "lifecycle-child", "compose_project": "child-project",
                           "task_lock_digest": lifecycle.PINNED["terminal"][1], "named_rows": list(self.names),
                           "raw_control_audit": {"sha256": tagged(b"qualified oracle terminal control")},
                       }}}

    def attach(self):
        return lifecycle.attach(self.report, self.original, self.replay, self.origin, self.payload, self.scope, self.roster)

    def test_only_the_exact_native_child_rows_are_qualified(self):
        rows = self.attach()
        self.assertEqual(rows.keys(), set(self.names))
        for row in rows.values():
            self.assertEqual(row["outcome"], "pass")
            self.assertEqual({receipt["trial_id"] for receipt in row["source_receipts"].values()}, {"lifecycle-child"})

    def test_foreign_parent_and_reused_project_are_rejected(self):
        case = self.report["native_cases"]["terminal"]
        case["compose_project"] = self.original.capture.compose_project
        with self.assertRaisesRegex(ValueError, "reused a parent"):
            self.attach()
        case["compose_project"] = "child-project"
        self.report["parents"]["adopted"]["native_result"]["sha256"] = tagged(b"foreign")
        with self.assertRaisesRegex(ValueError, "different original or adopted replay"):
            self.attach()
