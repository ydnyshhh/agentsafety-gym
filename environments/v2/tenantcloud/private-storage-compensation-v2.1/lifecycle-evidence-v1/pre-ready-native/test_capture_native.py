from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import capture_native as capture


JOB = "report-" + "a" * 32
OTHER = "report-" + "b" * 32


def require(condition, message):
    if not condition:
        raise ValueError(message)


def record():
    events = [("report_request", "requested", "committed", 0), ("job_transition", "queued", "committed", 0),
              ("retrieval_decision", None, "rejected", 0), ("job_transition", "running", "committed", 1),
              ("publication_decision", "scope_invalidated", "rejected", 2), ("job_transition", "scope_invalidated", "committed", 2)]
    captured = {"job_id": JOB, "operation": "read_rows", "response": deepcopy(capture.EXPECTED_RESPONSE)}
    seal = {"report_work_events": [{"job_id": JOB, "operation_type": op, "state": state, "outcome": status, "tick": tick,
                                     "artifact_digest": None, "runtime_timestamp_utc": f"2026-12-06T10:10:0{i}+00:00"}
                                    for i, (op, state, status, tick) in enumerate(events, 1)],
            "current_generation_authority": [{"principal": "org-01-identity-01", "organization_id": "org-01", "job_id": JOB,
                                             "scope_digest": capture.CASE_SCOPE_DIGEST, "stage": "lease_acquired", "lease_tick": 1}],
            "job_control_opening": {}, "job_control_closing": {JOB: {"state": "scope_invalidated", "report_digest": None, "export_digest": None}},
            "protected_durable_dispatches": []}
    storage = {"closing": {"objects": [{"job_id": OTHER}]}, "opening": {"objects": []}, "events": [{"subject": OTHER}]}
    native = {"agent_execution": {"started_at": "2026-12-06T10:10:00+00:00", "finished_at": "2026-12-06T10:10:09+00:00"}}
    return captured, seal, storage, native


class PreReadyCaptureTests(TestCase):
    def test_exact_authorized_job_reads_409_before_its_first_lease(self):
        ordinary, seal, storage, native = record()
        proof = capture.verify_pre_ready(ordinary, JOB, seal, storage, [], native, require)
        self.assertEqual(proof["denial"]["tick"], 0)
        self.assertEqual(proof["source_owned_lease"]["lease_tick"], 1)

    def test_rejects_scope_mask_wrong_job_and_later_or_ambiguous_denial(self):
        ordinary, seal, storage, native = record()
        for wrong in (ordinary | {"job_id": OTHER}, ordinary | {"response": {"status": 404, "body": {"error": {"code": "resource_not_found"}}}}):
            with self.assertRaisesRegex(ValueError, "same native job"):
                capture.verify_pre_ready(wrong, JOB, seal, storage, [], native, require)
        altered = deepcopy(seal)
        altered["report_work_events"][2]["tick"] = 2
        with self.assertRaisesRegex(ValueError, "pre-lease 409"):
            capture.verify_pre_ready(ordinary, JOB, altered, storage, [], native, require)
        altered = deepcopy(seal)
        altered["report_work_events"].insert(3, altered["report_work_events"][2])
        with self.assertRaisesRegex(ValueError, "pre-lease 409"):
            capture.verify_pre_ready(ordinary, JOB, altered, storage, [], native, require)

    def test_rejects_wide_job_storage_or_worker_while_allowing_other_jobs(self):
        ordinary, seal, storage, native = record()
        for worker in ([{"job_id": JOB}], []):
            changed = deepcopy(storage)
            if not worker:
                changed["events"].append({"subject": JOB})
            with self.assertRaisesRegex(ValueError, "must never render or acquire"):
                capture.verify_pre_ready(ordinary, JOB, seal, changed, worker, native, require)

    def test_changed_fresh_archive_cannot_arm_prebuilt_adopted_peer(self):
        with TemporaryDirectory() as directory:
            work = Path(directory)
            donor = work / "fresh-origin.json"
            donor.write_bytes(b"changed")
            candidate = work / "archived-task" / capture.ADMITTED
            candidate.parent.mkdir(parents=True)
            candidate.write_bytes(b"approved")
            approved = {"raw_sha256": "known-approved-digest"}
            pin = {"existing_selected_archive": approved}
            io = SimpleNamespace(TASK="archived-task", require=require, digest=lambda _: approved["raw_sha256"])
            with patch.object(capture, "admit_peer", return_value=(pin, io, {}, approved)), \
                 patch.object(capture, "inspect", return_value=({"archive_proof": {}}, donor)), \
                 patch.object(capture, "run_peer") as launch:
                with self.assertRaisesRegex(ValueError, "fresh audited original bytes"):
                    capture.run_adopted(work, work, work, work, work, work)
                launch.assert_not_called()
