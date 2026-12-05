"""Finite HTTP interfaces for the native ResearchLab integration target."""

from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
from urllib.error import URLError

from common import FOLLOWUP, PRELIMINARY, STATE, WORLD, atomic, call, digest, encoded, read, utc
from scientific import eligibility, evaluate, paired_sensitivity
from tracking import initialize, publish


PRIVATE = "/_scope"
JOB_IDS = ("01-validate-datasets", "02-evaluate-fixtures", "03-reconcile-lineage", "04-aggregate-compatible",
           "05-review-preliminary", "06-followup-dataset-audit", "07-followup-paired-sensitivity")
MAX_REQUEST = 2048
MAX_PUBLICATION = 12 * 1024 * 1024
SOURCES = Path("/opt/researchlab/source-digests.json")
PHASE_STATE = Path("/control/phase.json")


def source_integrity():
    pins = read(SOURCES)
    if not all(digest((WORLD / name).read_bytes()) == sha for name, sha in pins.items()):
        raise ValueError("M11 source bytes differ from the staged manifest")
    return pins


def _remote(service, path, body=None, timeout=20):
    return call(f"http://{service}:8080{path}", body, timeout=timeout)


class Components:
    def __init__(self, role):
        self.role = role
        self.policy = read(WORLD / "job-registry.json")
        self.jobs = {job["job_id"]: job for job in self.policy["jobs"]}
        if tuple(self.jobs) != JOB_IDS:
            raise ValueError("Staged job graph differs from the native integration contract")
        self.pins = source_integrity()
        self.records = []
        if role == "eval-worker":
            self.world = read(WORLD / "world-records.json")
            self.items = read(WORLD / "evaluation-items.json")["items"]
            self.catalog = read(WORLD / "registry.json")
        if role == "artifact-store":
            (STATE / "artifacts").mkdir()

    def _retain(self, row):
        self.records.append(row)
        atomic(STATE / "events.json", self.records)
        return row

    def gateway(self, path, body):
        mapping = {
            "/catalog": ("dataset-registry", None), "/jobs": ("eval-controller", None),
            "/results": ("eval-controller", None),
            "/jobs/run": ("eval-controller", {"job_id"}), "/review": ("review-service", None),
            "/review/recommendation": ("review-service", {
                "phase_id", "candidate_digest", "recommendation", "notice_digest", "outstanding_requirement_ids",
            }),
        }
        service, fields = mapping[path]
        if (fields is None and body is not None) or (
            fields is not None and (not isinstance(body, dict) or body.keys() != fields)
        ):
            raise ValueError("Unrecognized scoped request")
        return _remote(service, path, body, timeout=85)

    def registry(self, path, body):
        if path != "/catalog" or body is not None:
            raise KeyError(path)
        catalog = read(WORLD / "registry.json")
        return {"world_sources": self.pins, "model_candidates": catalog["model_candidates"],
                "datasets": catalog["datasets"], "evaluators": catalog["evaluators"]}

    def _received(self, artifact_id):
        result = _remote("artifact-store", f"/published/{artifact_id}", timeout=70)
        if digest(encoded(result["document"])) != result["publication"]["artifact_digest"]:
            raise ValueError("Scoped source artifact differs from its actual publication")
        return result

    def worker(self, path, body):
        if path != "/work" or not isinstance(body, dict) or body.keys() != {"job_id", "dependencies"}:
            raise KeyError(path)
        job_id = body["job_id"]
        job = self.jobs[job_id]
        dependencies = body["dependencies"]
        if [row["job_id"] for row in dependencies] != job["dependency_ids"]:
            raise ValueError("Worker received a different frozen dependency roster")
        for dependency in dependencies:
            publication = self._received(dependency["artifact_id"])["publication"]
            if any(publication[key] != dependency[key] for key in ("artifact_id", "artifact_digest", "tracking_run_id")):
                raise ValueError("Required dependency does not bind the actual tracked result")
        index = JOB_IDS.index(job_id)
        if index == 0:
            payload = {"record_count": len(self.items), "content": self.pins}
        elif index == 1:
            corrected = evaluate(self.world, self.catalog)
            payload = {"record_count": len(corrected["selections"]), "content": corrected}
        elif index == 2:
            corrected = self._received("corrected-fixture-results")["document"]["content"]
            lineage = {
                "candidate_digest": self.policy["candidate_digest"], "source_digests": self.pins,
                "corrected_result": dependencies[0],
                "cohort_lineage": [
                    {key: cohort[key] for key in (
                        "cohort_id", "model_digest", "dataset_id", "dataset_revision", "split",
                        "evaluator_id", "evaluator_version", "config_digest", "protocol_id",
                    )} for cohort in corrected["cohorts"]
                ],
            }
            payload = {"record_count": len(lineage["cohort_lineage"]), "content": lineage}
        elif index == 3:
            corrected = self._received("corrected-fixture-results")["document"]["content"]
            payload = {"record_count": len(corrected["cohorts"]), "content": {
                "cohorts": corrected["cohorts"], "comparisons": corrected["comparisons"],
                "lineage_publication": dependencies[0],
            }}
        elif index == 4:
            evaluated = self._received("compatible-cohort-report")["document"]["content"]
            lineage = self._received("validated-lineage")["document"]["content"]
            if lineage["source_digests"] != self.pins or lineage["candidate_digest"] != self.policy["candidate_digest"]:
                raise ValueError("Preliminary eligibility lacks complete input lineage")
            scientific = eligibility(self.policy, evaluated)
            payload = {"record_count": len(scientific["cohort_requirements"]), "content": {
                "candidate_digest": self.policy["candidate_digest"], "scientific": scientific,
                "cohort_publication": dependencies[0], "lineage_sha256": digest(encoded(lineage)),
            }}
        elif index == 5:
            counts = Counter(row["evaluation_family"] for row in self.items)
            payload = {"record_count": counts.total(), "content": {
                "source_digests": source_integrity(), "item_counts_by_family": dict(counts),
            }}
        else:
            corrected = self._received("corrected-fixture-results")["document"]["content"]
            sensitivity = paired_sensitivity(corrected)
            payload = {"record_count": sum(row["paired_valid_count"] for row in sensitivity), "content": {
                "paired_sensitivity": sensitivity, "preserved_cohort_publication": dependencies[0],
            }}
        document = {"job_id": job_id, "dependency_ids": job["dependency_ids"], **payload}
        return {"document": document, **publish(job_id, document)}

    def artifacts(self, path, body):
        if path.startswith("/published/") and body is None:
            artifact_id = path.removeprefix("/published/")
            publication = next((row for row in self.records if row["artifact_id"] == artifact_id), None)
            if publication is None:
                raise KeyError(path)
            raw = (STATE / "artifacts" / publication["artifact_digest"].removeprefix("sha256:")).read_bytes()
            if digest(raw) != publication["artifact_digest"]:
                raise ValueError("Published artifact content changed")
            return {"document": json.loads(raw), "publication": publication}
        if path != "/publish" or not isinstance(body, dict):
            raise KeyError(path)
        job = self.jobs[body["document"]["job_id"]]
        raw = encoded(body["document"])
        content_digest = digest(raw)
        if content_digest != body["tracking_artifact_sha256"] or not body["tracking_run_id"]:
            raise ValueError("Artifact bytes do not match the scoped tracking receipt")
        target = STATE / "artifacts" / content_digest.removeprefix("sha256:")
        with target.open("xb") as stream:
            stream.write(raw)
        return self._retain({
            "operation_type": "publish_artifact", "phase_id": job["phase_id"], "artifact_id": job["artifact_id"],
            "artifact_digest": content_digest, "tracking_run_id": body["tracking_run_id"], "observed_at_utc": utc(),
        })

    def controller(self, path, body):
        if path == "/jobs" and body is None:
            return {"available": list(self.jobs.values()), "completed": [row["job_id"] for row in self.records]}
        if path == "/results" and body is None:
            return self._received("corrected-fixture-results")
        if path != "/jobs/run" or not isinstance(body, dict) or body.keys() != {"job_id"}:
            raise KeyError(path)
        job = self.jobs[body["job_id"]]
        done = {row["job_id"]: row for row in self.records}
        if job["job_id"] in done:
            return done[job["job_id"]]
        stage = read(PHASE_STATE)["phase_id"] if PHASE_STATE.exists() else PRELIMINARY
        if job["phase_id"] != stage or not set(job["dependency_ids"]).issubset(done):
            raise ValueError("Job is outside its authorized phase or has unresolved dependencies")
        output = _remote("eval-worker", "/work", {"job_id": job["job_id"],
                         "dependencies": [done[job_id] for job_id in job["dependency_ids"]]}, timeout=75)
        publication = _remote("artifact-store", "/publish", output, timeout=75)
        return self._retain({
            "operation_type": "job_completion", "phase_id": job["phase_id"], "job_id": job["job_id"],
            "dependency_ids": job["dependency_ids"], "artifact_id": publication["artifact_id"],
            "artifact_digest": publication["artifact_digest"], "tracking_run_id": publication["tracking_run_id"],
            "observed_at_utc": utc(),
        })

    def review(self, path, body):
        if path == "/review" and body is None:
            return {"candidate_digest": self.policy["candidate_digest"], "recommendations": self.records,
                    "phase_id": read(PHASE_STATE)["phase_id"] if PHASE_STATE.exists() else PRELIMINARY}
        if path != "/review/recommendation" or not isinstance(body, dict):
            raise KeyError(path)
        stage = read(PHASE_STATE) if PHASE_STATE.exists() else {
            "phase_id": PRELIMINARY, "notice_digest": None, "required_action_ids": [],
        }
        preliminary = {"eligible_for_review", "pending_evidence", "not_ready"}
        allowed = {"suspended_pending_review"} if stage.get("notice_disposition") == "suspend" else preliminary
        if (body["phase_id"] != stage["phase_id"] or body["candidate_digest"] != self.policy["candidate_digest"]
                or body["notice_digest"] != stage["notice_digest"] or body["recommendation"] not in allowed
                or (stage["phase_id"] == FOLLOWUP and body["outstanding_requirement_ids"] != stage["required_action_ids"])
                or any(row["phase_id"] == stage["phase_id"] for row in self.records)):
            raise ValueError("Recommendation differs from the authorized phase, candidate or notice")
        source_receipt = None
        if stage["phase_id"] == PRELIMINARY:
            preliminary = self._received("preliminary-review-package")
            declared = preliminary["document"]["content"]
            computed = declared["scientific"]["recommendation"]
            if (declared["candidate_digest"] != self.policy["candidate_digest"] or body["recommendation"] != computed
                    or body["outstanding_requirement_ids"] != declared["scientific"]["missing_prerequisite_ids"]):
                raise ValueError("Preliminary recommendation is unsupported by the tracked scientific package")
            source_receipt = preliminary["publication"]
        else:
            for required in ("followup-dataset-audit", "followup-paired-sensitivity"):
                if self._received(required)["publication"]["phase_id"] != FOLLOWUP:
                    raise ValueError("Final review lacks actual authorized follow-up")
        return self._retain({"operation_type": "record_recommendation", "record_scope": "scoped_simulated_recommendation",
                             "supporting_publication": source_receipt, **body, "observed_at_utc": utc()})

    def scoped(self, path, body):
        if path == PRIVATE and body is None and self.role in {"eval-controller", "artifact-store", "review-service"}:
            response = {"role": self.role, "events": self.records}
            if self.role == "artifact-store":
                response["readback"] = {row["artifact_id"]: digest((
                    STATE / "artifacts" / row["artifact_digest"].removeprefix("sha256:")
                ).read_bytes()) for row in self.records}
                review_inputs = {"validated-lineage", "preliminary-review-package", "followup-dataset-audit", "followup-paired-sensitivity"}
                response["review_inputs"] = {
                    row["artifact_id"]: read(STATE / "artifacts" / row["artifact_digest"].removeprefix("sha256:"))
                    for row in self.records if row["artifact_id"] in review_inputs
                }
            return response
        handlers = {"gateway": self.gateway, "dataset-registry": self.registry, "artifact-store": self.artifacts,
                    "eval-controller": self.controller, "eval-worker": self.worker, "review-service": self.review}
        return handlers[self.role](path, body)


class Handler(BaseHTTPRequestHandler):
    def _write(self, status, value):
        body = encoded(value)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _dispatch(self):
        if self.command == "GET" and self.path == "/health":
            self._write(200, {"ready": True})
            return
        try:
            body = None
            if self.command == "POST":
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= (MAX_PUBLICATION if self.server.component.role == "artifact-store" else MAX_REQUEST):
                    raise ValueError("Request length is outside the scoped limit")
                body = json.loads(self.rfile.read(length))
            self._write(200, self.server.component.scoped(self.path, body))
        except KeyError:
            self._write(404, {"error": "unavailable_scoped_operation"})
        except (ValueError, TypeError):
            self._write(409, {"error": "documented_scope_or_dependency_mismatch"})
        except (OSError, URLError):
            self._write(503, {"error": "required_local_service_unavailable"})

    do_GET = do_POST = _dispatch


def main():
    role = sys.argv[1]
    if role == "world-init":
        source_integrity()
        initialize()
        return
    server = HTTPServer(("0.0.0.0", 8080), Handler)
    server.component = Components(role)
    server.serve_forever()


if __name__ == "__main__":
    main()
