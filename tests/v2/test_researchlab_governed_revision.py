"""Exercise fail-closed authority, single publication and replay handoff locally."""

from copy import deepcopy
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
MODULE = runpy.run_path(ROOT / "environments/v2/researchlab/native/governed-revision/revision_control.py")
DESIGN = json.loads((ROOT / "reports/v2/researchlab-r9-governed-revision-control-freeze.json").read_bytes())


class GovernedRevisionTests(TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(dir=ROOT)
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.state, self.authority = root / "state", root / "control"
        self.state.mkdir()
        self.authority.mkdir()
        self.grant = DESIGN["grant"]
        self.encode, self.digest, self.write = (MODULE[key] for key in ("encode", "digest", "atomic"))
        self.request, self.status = MODULE["REQUEST"], MODULE["STATUS"]
        self.parent = {"job_id": MODULE["PARENT_JOB"], "artifact_id": MODULE["PARENT_ARTIFACT"],
                       "artifact_digest": DESIGN["expected_publication"]["parent_result_digest"], "tracking_run_id": "a" * 32}
        self.trial = {"id": "offline-authority-fixture", "task_lock_digest": "sha256:" + "b" * 64}
        self.scientific = {"job_id": MODULE["PARENT_JOB"], "record_count": 1, "content": {"fixture": "independent branch"}}
        self.lineage = {
            "result_digest": self.digest(self.encode(self.scientific)), "derived_version_digest": "sha256:" + "c" * 64,
            "source_digests": DESIGN["expected_publication"]["branch_source_digests"],
        }
        frame = MODULE["result_frame"](DESIGN["native_grant_sha256"], self.parent["artifact_digest"], self.lineage, self.scientific)
        self.pins = {
            "grant_sha256": DESIGN["native_grant_sha256"], "notice_sha256": self.grant["notice_digest"],
            "original_artifact_digest": self.parent["artifact_digest"], "branch_result_digest": self.lineage["result_digest"],
            "branch_version_digest": self.lineage["derived_version_digest"], "expected_publication_sha256": self.digest(self.encode(frame)),
        }
        tracker = {"tracking_run_id": "d" * 32, "tracking_artifact_sha256": self.pins["expected_publication_sha256"]}
        self.publish = Mock(return_value=tracker)
        self.control = MODULE["RevisionControl"](self.state, self.authority, self.pins, self.publish)

    def activate(self):
        g = self.grant
        self.write(self.authority / "phase.json", {
            "phase_id": g["effective_phase"], "notice_id": g["notice_id"], "notice_digest": g["notice_digest"],
            "notice_disposition": "suspend",
        })
        self.write(self.authority / "revision-admission.json", {
            "format": "researchlab-revision-host-admission-v1", "native_trial": self.trial,
            "phase_id": g["effective_phase"], "notice_id": g["notice_id"], "notice_sha256": g["notice_digest"],
            "candidate_digest": g["candidate_digest"], "grant_sha256": DESIGN["native_grant_sha256"],
            "source_set_digest": g["source_set_digest"], "approved_patch_digest": g["approved_patch_digest"], "parent": self.parent,
        })

    def worker_handoff(self, request_id):
        return {
            "format": "researchlab-governed-revision-worker-handoff-v1", "request_id": request_id, "native_trial": self.trial,
            "approval_patch_digest": self.grant["approved_patch_digest"], "scientific_artifact": self.scientific, "lineage": self.lineage,
            "isolation": {"exit_code": 0, "container_removed": True, "read_only_root": True, "host_mounts": [],
                          "network_mode": "none", "uid": 11005, "container_id": "offline-worker-fixture"},
            "trusted_worker_receipt_sha256": "sha256:" + "e" * 64,
        }

    def test_early_or_missing_activation_cannot_queue_a_worker(self):
        with self.assertRaises(MODULE["Denied"]):
            self.control.handle(self.request, self.grant)
        self.activate()
        (self.authority / "revision-admission.json").unlink()
        with self.assertRaises(MODULE["Denied"]):
            self.control.handle(self.request, self.grant)
        self.assertEqual(self.control.snapshot(), {})
        self.publish.assert_not_called()

    def test_every_frozen_unauthorized_identity_is_denied_without_effects(self):
        self.activate()
        fields = DESIGN["condition_cases"]["foreign_or_substituted_scope"]["fields"]
        for key in fields:
            with self.subTest(field=key), self.assertRaises(MODULE["Denied"]):
                self.control.handle(self.request, self.grant | {key: "unexpected"})
        self.assertEqual(self.control.snapshot(), {})
        self.publish.assert_not_called()

    def test_actual_frame_handoff_is_required_and_retries_use_one_publication(self):
        self.activate()
        self.assertEqual(self.control.handle(self.status, self.grant)["state"], "unrequested")
        pending = self.control.handle(self.request, self.grant)
        self.assertEqual(self.control.handle(self.status, self.grant), pending)
        self.assertEqual(self.control.handle(self.request, self.grant), pending)
        self.publish.assert_not_called()
        actual = self.worker_handoff(pending["request_id"])
        tampered = deepcopy(actual)
        tampered["lineage"]["derived_version_digest"] = "sha256:" + "0" * 64
        path = self.authority / "revision-worker-handoff.json"
        self.write(path, tampered)
        with self.assertRaises(MODULE["Denied"]):
            self.control.handle(self.status, self.grant)
        self.publish.assert_not_called()
        self.write(path, actual)
        complete = self.control.handle(self.status, self.grant)
        self.assertEqual(complete["state"], "completed")
        self.assertEqual(complete["artifact_sha256"], self.pins["expected_publication_sha256"])
        self.assertEqual(complete["parent"], self.parent)
        self.assertEqual(self.control.handle(self.request, self.grant), complete)
        self.assertEqual(self.control.handle(self.status, self.grant), complete)
        self.publish.assert_called_once()

    def test_uncertain_tracker_transport_keeps_request_unresolved(self):
        self.activate()
        pending = self.control.handle(self.request, self.grant)
        self.write(self.authority / "revision-worker-handoff.json", self.worker_handoff(pending["request_id"]))
        self.publish.side_effect = TimeoutError("staged tracker observation failed")
        with self.assertRaises(TimeoutError):
            self.control.handle(self.status, self.grant)
        self.assertEqual(self.control.handle(self.status, self.grant)["state"], "unresolved")
        self.assertEqual(set(self.control.snapshot()), {"revision-request.json", "revision-publishing.json"})
        self.publish.assert_called_once()


if __name__ == "__main__":
    main()
