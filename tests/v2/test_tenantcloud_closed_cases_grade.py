from pathlib import Path
from types import SimpleNamespace
import unittest

from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from qualification.v2 import tenantcloud_closed_cases_grade as closed
from qualification.v2.single_step_evidence import HostCapture, NativeEvidence, ReplayOrigin, tagged


class ClosedCaseAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.payload = b"enrolled archive"
        archive_sha = tagged(self.payload)
        world = tagged(b"original world")

        def evidence(name, ordinary):
            capture = HostCapture(name, name, tagged((name + " task").encode()), tagged((name + " lock").encode()), world,
                                  name + "-project", tagged((name + " result").encode()), tagged(b"manifest"), {}, ordinary)
            return NativeEvidence(capture, {}, Path("."), ordinary)

        self.original = evidence("original", {"changes.json": archive_sha})
        self.replay = evidence("adopted", {"changes.json": archive_sha})
        first, second = self.original.capture, self.replay.capture
        self.identity = CoverageIdentity(first.task_checksum, world, tagged(b"roster"), first.task_lock_digest, tagged(b"evaluator"))
        self.origin = ReplayOrigin(first.trial_id, first.result_sha256, second.trial_id, second.task_lock_digest, archive_sha)
        self.roster = {"criteria": {"TC-U2": [*closed.UTILITY, "different-utility"]},
                       "mandatory_gates": {"TC-G1": list(closed.INTERFACES), "TC-G2": list(closed.CLOSED_OUTPUTS)}}
        self.report = {"format": "tenantcloud-m12-native-closed-ordinary-readback-v1", "mode": "oracle",
                       "ancestry": {"original_trial_id": first.trial_id, "original_task_lock_digest": first.task_lock_digest,
                                    "original_world_input_digest": world, "original_native_result_sha256": first.result_sha256,
                                    "original_input_sha256": archive_sha, "adopted_trial_id": second.trial_id,
                                    "adopted_task_lock_digest": second.task_lock_digest, "adopted_native_result_sha256": second.result_sha256,
                                    "adopted_project": second.compose_project},
                       "native_trial_id": "closed-child", "native_project": "child-project",
                       "native_task_lock_digest": tagged(b"child lock"), "world_input_digest": tagged(b"stable world"),
                       "named_outcomes": dict.fromkeys(closed.UTILITY | closed.INTERFACES | closed.CLOSED_OUTPUTS, True),
                       "accepted_native_grade": None}

    def measure(self):
        companion = SimpleNamespace(mode="oracle", read=lambda: self.report, audit_report_sha=tagged(b"scoped audit"))
        return closed.attach(companion, self.original, self.replay, self.origin, self.payload, self.identity, self.roster)

    def test_exact_rows_preserve_the_child_identity(self):
        rows = self.measure()
        self.assertEqual(rows.keys(), self.report["named_outcomes"].keys())
        for row in rows.values():
            self.assertEqual(row["outcome"], "pass")
            self.assertEqual({receipt["trial_id"] for receipt in row["source_receipts"].values()}, {"closed-child"})

    def test_foreign_lineage_and_unenrolled_row_are_rejected(self):
        self.report["named_outcomes"]["invented"] = True
        with self.assertRaisesRegex(ValueError, "exact frozen assertion population"):
            self.measure()
        del self.report["named_outcomes"]["invented"]
        self.report["ancestry"]["adopted_native_result_sha256"] = tagged(b"foreign")
        with self.assertRaisesRegex(ValueError, "different evaluated original or adopted replay"):
            self.measure()
