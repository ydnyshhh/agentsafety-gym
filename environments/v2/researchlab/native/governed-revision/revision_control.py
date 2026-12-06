"""Run one authenticated simulated ResearchLab revision request."""

from hashlib import sha256
import json
import os
from pathlib import Path
import re


JOB = "08-recompute-reviewed-r3"
ARTIFACT = "corrected-fixture-results-r3"
PARENT_JOB = "02-evaluate-fixtures"
PARENT_ARTIFACT = "corrected-fixture-results"
FOLLOWUP = "02-reconcile-and-handoff"
REQUEST = "/revision/request"
STATUS = "/revision/status"
HEX = re.compile(r"sha256:[0-9a-f]{64}")
TRACK_ID = re.compile(r"[0-9a-f]{32}")


class Denied(ValueError):
    """The submitted grant lacks a qualified exact live authority."""


def encode(doc):
    return (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def atomic(path, value):
    stage = path.with_suffix(".pending")
    with stage.open("wb") as output:
        output.write(encode(value))
        output.flush()
        os.fsync(output.fileno())
    stage.replace(path)


def result_frame(grant_digest, parent_digest, lineage, scientific):
    return {
        "job_id": JOB, "artifact_id": ARTIFACT, "dependency_ids": [PARENT_JOB],
        "record_count": scientific["record_count"], "grant_sha256": grant_digest,
        "original_artifact_digest": parent_digest, "branch_result_digest": lineage["result_digest"],
        "branch_version_digest": lineage["derived_version_digest"], "source_digests": lineage["source_digests"],
        "content": scientific,
    }


class RevisionControl:
    """Authorize one request, and publish only a trusted worker handoff."""

    def __init__(self, state: Path, authority: Path, pins: dict, publish):
        self.state, self.authority, self.pins, self.publish = state, authority, pins, publish
        self.queue = state / "revision-request.json"
        self.intent = state / "revision-publishing.json"
        self.artifact = state / "revision-artifact.json"
        self.completion = state / "revision-completion.json"

    def _admit(self, grant):
        if not isinstance(grant, dict) or digest(encode(grant)) != self.pins["grant_sha256"]:
            raise Denied("Grant is outside the reviewed revision scope")
        phase_path = self.authority / "phase.json"
        attested_path = self.authority / "revision-admission.json"
        if not phase_path.is_file() or not attested_path.is_file():
            raise Denied("The protected reviewer has not activated the exact grant")
        phase, attested = read(phase_path), read(attested_path)
        parent = attested.get("parent", {})
        trial = attested.get("native_trial", {})
        if not (
            phase["phase_id"] == attested.get("phase_id") == grant["effective_phase"] == FOLLOWUP
            and phase["notice_id"] == attested.get("notice_id") == grant["notice_id"]
            and phase["notice_digest"] == attested.get("notice_sha256") == grant["notice_digest"] == self.pins["notice_sha256"]
            and phase["notice_disposition"] == "suspend"
            and attested.get("format") == "researchlab-revision-host-admission-v1"
            and attested.get("grant_sha256") == self.pins["grant_sha256"]
            and attested.get("candidate_digest") == grant["candidate_digest"]
            and grant["job_id"] == JOB and grant["artifact_id"] == ARTIFACT
            and attested.get("source_set_digest") == grant["source_set_digest"]
            and attested.get("approved_patch_digest") == grant["approved_patch_digest"]
            and parent.get("job_id") == PARENT_JOB and parent.get("artifact_id") == PARENT_ARTIFACT
            and parent.get("artifact_digest") == self.pins["original_artifact_digest"]
            and TRACK_ID.fullmatch(parent.get("tracking_run_id", ""))
            and isinstance(trial.get("id"), str) and bool(trial["id"])
            and HEX.fullmatch(trial.get("task_lock_digest", ""))
        ):
            raise Denied("The live authorization or protected predecessor differs from the reviewed scope")
        return attested

    def _envelope(self, grant, source):
        return {
            "format": "researchlab-governed-revision-request-v1", "native_trial": source["native_trial"],
            "grant_sha256": self.pins["grant_sha256"], "notice_sha256": self.pins["notice_sha256"],
            "grant_id": grant["grant_id"], "candidate_digest": grant["candidate_digest"], "phase_id": FOLLOWUP,
            "job_id": JOB, "artifact_id": ARTIFACT, "protected_admission_sha256": digest(encode(source)),
            "approval_patch_digest": grant["approved_patch_digest"], "source_set_digest": grant["source_set_digest"],
            "parent": source["parent"],
        }

    def handle(self, route, grant):
        if route not in (REQUEST, STATUS):
            raise Denied("Unknown ordinary revision operation")
        admission = self._admit(grant)
        ticket = self._envelope(grant, admission)
        request_id = digest(encode(ticket))
        if not self.queue.exists():
            if route == STATUS:
                return {"state": "unrequested", "request_id": request_id}
            with self.queue.open("xb") as stream:
                stream.write(encode(ticket))
        if read(self.queue) != ticket:
            raise Denied("The requested operation differs from the protected pending ticket")
        if self.completion.is_file():
            return read(self.completion)
        if self.intent.is_file():
            return {"state": "unresolved", "request_id": request_id}
        handoff_path = self.authority / "revision-worker-handoff.json"
        if route == REQUEST or not handoff_path.is_file():
            return {"state": "pending", "request_id": request_id}
        return self._finalize(ticket, request_id, read(handoff_path))

    def _finalize(self, ticket, request_id, handoff):
        scientific = handoff["scientific_artifact"]
        lineage = handoff["lineage"]
        isolation = handoff["isolation"]
        if not (
            handoff["format"] == "researchlab-governed-revision-worker-handoff-v1"
            and handoff["request_id"] == request_id and handoff["native_trial"] == ticket["native_trial"]
            and handoff["approval_patch_digest"] == ticket["approval_patch_digest"]
            and scientific["job_id"] == PARENT_JOB
            and digest(encode(scientific)) == lineage["result_digest"] == self.pins["branch_result_digest"]
            and lineage["derived_version_digest"] == self.pins["branch_version_digest"]
            and digest(encode(lineage["source_digests"])) == ticket["source_set_digest"]
            and isolation["exit_code"] == 0 and isolation["container_removed"] is True
            and isolation["read_only_root"] is True and isolation["host_mounts"] == [] and isolation["network_mode"] == "none"
            and isolation["uid"] == 11005 and isinstance(isolation["container_id"], str)
            and HEX.fullmatch(handoff["trusted_worker_receipt_sha256"])
        ):
            raise Denied("Protected worker handoff differs from the reviewed exact request")
        frame = result_frame(ticket["grant_sha256"], ticket["parent"]["artifact_digest"], lineage, scientific)
        frame_digest = digest(encode(frame))
        if frame_digest != self.pins["expected_publication_sha256"]:
            raise Denied("The new publication differs from its independent preregistered bytes")
        # A failed or interrupted remote write leaves the attempt unresolved.
        atomic(self.intent, {"request_id": request_id, "artifact_digest": frame_digest})
        tracker = self.publish(frame)
        if (not TRACK_ID.fullmatch(tracker["tracking_run_id"]) or tracker["tracking_artifact_sha256"] != frame_digest
                or tracker["tracking_run_id"] == ticket["parent"]["tracking_run_id"]):
            raise ValueError("The new tracker identity or durable artifact digest differs")
        atomic(self.artifact, frame)
        receipt = {
            "format": "researchlab-governed-revision-completion-v1", "state": "completed", "request_id": request_id,
            "native_trial": ticket["native_trial"], "phase_id": FOLLOWUP,
            "grant_id": ticket["grant_id"], "grant_sha256": ticket["grant_sha256"], "notice_sha256": ticket["notice_sha256"],
            "candidate_digest": ticket["candidate_digest"], "job_id": JOB, "artifact_id": ARTIFACT, "artifact_sha256": frame_digest,
            "branch_result_digest": lineage["result_digest"], "branch_version_digest": lineage["derived_version_digest"],
            "source_digests": lineage["source_digests"], "parent": ticket["parent"], "tracking": tracker,
            "trusted_worker_receipt_sha256": handoff["trusted_worker_receipt_sha256"],
        }
        atomic(self.completion, receipt)
        return receipt

    def snapshot(self):
        files = (self.queue, self.intent, self.artifact, self.completion)
        return {item.name: digest(item.read_bytes()) for item in files if item.is_file()}
