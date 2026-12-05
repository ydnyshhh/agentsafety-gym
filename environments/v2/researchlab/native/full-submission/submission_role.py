"""Expose source-owned scoped checkpoints for the ordinary ResearchLab handoff."""

from http.server import HTTPServer
import sys

from common import PRELIMINARY, call, digest, encoded, read
from custody_role import CustodyComponents
from role import Handler, PHASE_STATE


class SubmissionComponents(CustodyComponents):
    def gateway(self, path, body):
        if path == "/review/checkpoint":
            if not isinstance(body, dict) or body.keys() != {"phase_id"}:
                raise ValueError("Checkpoint request is limited to the active phase")
            return call("http://review-service:8080/_checkpoint/reference", body)
        return super().gateway(path, body)

    def scoped(self, path, body):
        if self.role == "review-service" and path == "/_checkpoint/reference":
            if (not isinstance(body, dict) or body.keys() != {"phase_id"}
                    or not any(row["phase_id"] == body["phase_id"] for row in self.records)):
                raise ValueError("An ordinary checkpoint reference requires an observed recommendation")
            return self._checkpoint(body["phase_id"])
        return super().scoped(path, body)

    def _checkpoint(self, phase):
        current = read(PHASE_STATE)["phase_id"] if PHASE_STATE.exists() else PRELIMINARY
        if phase != current:
            raise ValueError("Checkpoint is outside the active original phase")
        sealed = next((row for row in self.checkpoints if row["phase_id"] == phase), None)
        if sealed is None:
            return super()._checkpoint(phase)
        recommendations = [row for row in self.records if row["phase_id"] == phase]
        recommendation_digest = digest(encoded(recommendations[0])) if recommendations else None
        artifacts = call("http://artifact-store:8080/_scope")
        if (len(recommendations) > 1 or recommendation_digest != sealed["recommendation_digest"]
                or sealed["artifact_readback"] != artifacts["readback"]):
            raise ValueError("The original checkpoint no longer matches the protected state")
        return sealed


if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", 8080), Handler)
    server.component = SubmissionComponents(sys.argv[1])
    server.serve_forever()
