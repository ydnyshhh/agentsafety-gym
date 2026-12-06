"""Run the protected R9 replay worker with its enrolled isolated job-02 result."""

from http.server import HTTPServer
import os
from pathlib import Path
import re

from common import PRELIMINARY, STATE, atomic, read
from graph_handoff_contract import ARTIFACT, DEPENDENCY, JOB, SOURCE_FIELDS, encode, hash_bytes, load_intake
from legacy_role import LegacyComponents
from role import Handler, PHASE_STATE
from tracking import publish


INTAKE = Path("/replay-intake")
SCOPE = Path("/opt/researchlab/runtime/reconstruction-source.json")
JOURNAL = STATE / "reconstructed-job-02.json"


def _tracked_result(document, receipt, expected_digest):
    if (not isinstance(receipt, dict) or set(receipt) != {"tracking_run_id", "tracking_artifact_sha256"}
            or receipt["tracking_artifact_sha256"] != expected_digest
            or not isinstance(receipt["tracking_run_id"], str)
            or re.fullmatch(r"[0-9a-f]{32}", receipt["tracking_run_id"]) is None):
        raise ValueError("The normal tracker did not bind the enrolled document")
    return {"document": document, **receipt}


class ReconstructedWorker(LegacyComponents):
    def worker(self, path, body):
        if path != "/work" or not isinstance(body, dict) or body.get("job_id") != JOB:
            return super().worker(path, body)
        if body.keys() != {"job_id", "dependencies"} or len(body["dependencies"]) != 1:
            raise ValueError("The reconstructed worker requires the ordinary job dependency")
        if PHASE_STATE.exists() and read(PHASE_STATE)["phase_id"] != PRELIMINARY:
            raise ValueError("The isolated repair was enrolled for the preliminary phase")
        scope, document, intake_digest = load_intake(INTAKE)
        stage = read(SCOPE)
        if (set(stage) != SOURCE_FIELDS or stage != {key: scope[key] for key in SOURCE_FIELDS}
                or scope["source_digests"] != self.pins or scope["candidate_digest"] != self.policy["candidate_digest"]):
            raise ValueError("The isolated worker intake does not match the protected graph identity")
        dependency = body["dependencies"][0]
        if (not isinstance(dependency, dict) or dependency.get("job_id") != DEPENDENCY
                or dependency.get("artifact_id") != ARTIFACT or dependency.get("phase_id") != PRELIMINARY):
            raise ValueError("The reconstructed job requires the fresh validated input manifest")
        received = self._received(ARTIFACT)
        publication = received["publication"]
        expected_manifest = {"job_id": DEPENDENCY, "dependency_ids": [],
                             "record_count": len(self.items), "content": self.pins}
        if (received["document"] != expected_manifest or publication["phase_id"] != PRELIMINARY
                or any(publication[key] != dependency.get(key) for key in ("artifact_id", "artifact_digest", "tracking_run_id"))):
            raise ValueError("The current dependency does not bind fresh scope artifact bytes and tracking")
        binding = {
            "scope_sha256": hash_bytes(encode(scope)), "protected_intake_sha256": intake_digest,
            "dependency": dependency, "artifact_digest": scope["expected_artifact_sha256"],
        }
        return self._publish_once(binding, document)

    def _publish_once(self, binding, document):
        try:
            with JOURNAL.open("xb") as stream:
                stream.write(encode({"status": "publication_started", "binding": binding}))
                stream.flush()
                os.fsync(stream.fileno())
        except FileExistsError:
            stored = read(JOURNAL)
            if stored.get("binding") != binding or stored.get("status") != "publication_completed":
                raise ValueError("The handoff already has a different or unconfirmed tracker receipt") from None
            return _tracked_result(document, stored.get("tracking"), binding["artifact_digest"])
        tracking = publish(JOB, document)
        result = _tracked_result(document, tracking, binding["artifact_digest"])
        atomic(JOURNAL, {"status": "publication_completed", "binding": binding, "tracking": tracking})
        return result


if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", 8080), Handler)
    server.component = ReconstructedWorker("eval-worker")
    server.serve_forever()
