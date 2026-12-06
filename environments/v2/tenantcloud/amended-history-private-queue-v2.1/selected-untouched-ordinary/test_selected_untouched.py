"""Check the detached witness assertions without a container runtime."""

from copy import deepcopy
from unittest import TestCase

import selected_untouched as control


JOB = "report-" + "a" * 32
WORLD = "sha256:" + "b" * 64
SCOPE = {"department_ids": ["dept-01", "dept-02"]}
PROJECT = "fresh__env"
PIN = "sha256:" + "c" * 64
NATIVE = {"agent_execution": {"started_at": "2026-01-01T00:00:00Z", "finished_at": "2026-01-01T00:00:30Z"}}
EVENTS = [{"job_id": JOB, "operation_type": operation, "state": state, "outcome": "committed", "tick": 0, "artifact_digest": None}
          for operation, state in (("report_request", "requested"), ("job_transition", "queued"))]


def wire_result():
    queued = {"job_id": JOB, "state": "queued", "artifact_state": "none", "reason": None}
    return {"initial": {"status": 201, "body": queued}, "equivalent": {"status": 200, "body": dict(queued)},
        "conflicting": {"status": 409, "body": {"error": {"code": "idempotency_conflict"}}},
        "invalidated": {"status": 200, "body": queued | {"state": "scope_invalidated", "reason": "scope_changed"}},
        "closed": dict.fromkeys(("rows", "receipts", "export"), control.MASK), "analystDenied": control.MASK}


def independent_source():
    return [{"phase": phase, "project": PROJECT, "originating_trial_id": control.ORIGIN, "pin_sha256": PIN,
        "observed_at_utc": f"2026-01-01T00:00:0{i + 1}Z", "after_invalidation_backing_sha256": [] if i == 3 else None,
        "protected": {"read_only": True, "world_digest": WORLD, "tick": 8 if i == 3 else 0, "analyst_job_ids": [],
            "owner_jobs": [{"job_id": JOB, "subject": "org-01-identity-01", "org_id": "org-01", "request_key": "wide-report",
                "enqueue_tick": 0, "scope": deepcopy(SCOPE), "state": "scope_invalidated" if i == 3 else "queued",
                "report_digest": None, "export_digest": None}],
            "original_create_events": [event | {"sequence": 10 + j} for j, event in enumerate(EVENTS)]}}
        for i, phase in enumerate(control.CHECKPOINTS)]


class UntouchedControl(TestCase):
    def assert_identity(self, source):
        return control.verify_checkpoints(source, JOB, WORLD, control.core.canonical_digest(SCOPE), NATIVE, PROJECT, PIN, EVENTS)

    def test_typed_request_preserves_exact_job_and_closed_scope(self):
        wire = wire_result()
        control.verify_wire(wire, JOB)
        wire["equivalent"]["body"]["job_id"] = "report-" + "d" * 32
        with self.assertRaises(ValueError):
            control.verify_wire(wire, JOB)

    def test_same_durable_identity_survives_both_requests(self):
        source = independent_source()
        self.assertEqual([row["sequence"] for row in self.assert_identity(source)], [10, 11])
        source[2]["protected"]["original_create_events"][1]["sequence"] = 12
        with self.assertRaises(ValueError):
            self.assert_identity(source)

    def test_unrelated_artifact_or_analyst_job_fails_closed(self):
        for target, key, value in (("observation", "after_invalidation_backing_sha256", [WORLD]),
                                   ("protected", "analyst_job_ids", [JOB])):
            with self.subTest(key=key):
                source = independent_source()
                row = source[3] if target == "observation" else source[3][target]
                row[key] = value
                with self.assertRaises(ValueError):
                    self.assert_identity(source)
