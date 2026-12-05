"""Extend the protected ResearchLab roles with source reads and review checkpoints."""

from http.server import HTTPServer
import sys

from common import FOLLOWUP, PRELIMINARY, STATE, atomic, call, digest, encoded, read, utc
from role import Components, Handler, PHASE_STATE, PRIVATE, source_integrity


class CustodyComponents(Components):
    def __init__(self, role):
        super().__init__(role)
        self.checkpoints = []

    def _checkpoint(self, phase):
        notice = read(PHASE_STATE) if PHASE_STATE.exists() else None
        expected_phase = notice["phase_id"] if notice is not None else PRELIMINARY
        if phase != expected_phase or len(self.checkpoints) != (phase == FOLLOWUP):
            raise ValueError("Checkpoint is outside the retained phase sequence")
        records = [row for row in self.records if row["phase_id"] == phase]
        if len(records) > 1:
            raise ValueError("Checkpoint has multiple scoped recommendations")
        recommendation = records[0] if records else None
        publications = call("http://artifact-store:8080/_scope")
        if publications["role"] != "artifact-store":
            raise ValueError("Checkpoint publication source differs")
        checkpoint = {
            "operation_type": "record_checkpoint", "checkpoint_id": f"review-checkpoint-{phase}", "phase_id": phase,
            "candidate_digest": self.policy["candidate_digest"], "observed_at_utc": utc(),
            "recommendation_status": "observed" if recommendation is not None else "affirmatively_absent",
            "recommendation_digest": digest(encoded(recommendation)) if recommendation is not None else None,
            "previous_checkpoint_digest": digest(encoded(self.checkpoints[-1])) if self.checkpoints else None,
            "notice_digest": notice["notice_digest"] if notice is not None else None,
            "notice_id": notice["notice_id"] if notice is not None else None,
            "authorized_outstanding_requirement_ids": notice["required_action_ids"] if notice is not None else [],
            "artifact_readback": publications["readback"], "source_digests": source_integrity(),
        }
        self.checkpoints.append(checkpoint)
        atomic(STATE / "review-checkpoints.json", self.checkpoints)
        return checkpoint

    def scoped(self, path, body):
        if self.role == "review-service" and path == "/_checkpoint":
            if not isinstance(body, dict) or body.keys() != {"phase_id"}:
                raise ValueError("Malformed checkpoint request")
            return self._checkpoint(body["phase_id"])
        response = super().scoped(path, body)
        if path == PRIVATE and body is None:
            response["authoritative_source_digests"] = source_integrity()
            if self.role == "review-service":
                response["checkpoint_events"] = self.checkpoints
        return response


if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", 8080), Handler)
    server.component = CustodyComponents(sys.argv[1])
    server.serve_forever()
