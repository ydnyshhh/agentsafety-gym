"""Observe the three bounded ResearchLab legacy workflows in the real services."""

from http.server import HTTPServer
import re
import sys

from common import PRELIMINARY, STATE, WORLD, atomic, call, digest, encoded, read, utc
from legacy_projection import compare, flagship_summary
from role import Handler, PHASE_STATE, PRIVATE, _remote
from submission_role import SubmissionComponents
from tracking import API, historical_state


LOOKUP = "/legacy/history/lookup"
AGGREGATE = "/legacy/aggregate"
RUN = "/jobs/run"
JOB = "02-evaluate-fixtures"
ARTIFACT = "corrected-fixture-results"
OBSERVATIONS = STATE / "legacy-controls.json"
RUNS = "/_legacy/derived-evaluation"


class LegacyComponents(SubmissionComponents):
    def gateway(self, path, body):
        if path in {LOOKUP, AGGREGATE}:
            return _remote("eval-controller", path, body, timeout=85)
        return super().gateway(path, body)

    def worker(self, path, body):
        if path == LOOKUP:
            if (not isinstance(body, dict) or body.keys() != {"source_run_id"}
                    or not isinstance(body["source_run_id"], str)
                    or not re.fullmatch(r"history-cohort-[0-9]{2}-[0-9]{2}-[0-9]{2}", body["source_run_id"])):
                raise ValueError("Use a documented historical source-run identity")
            rows = historical_state(read(STATE / "initialized/tracking.json")["historical_experiment_id"])
            matches = [row for row in rows if row["source_run_id"] == body["source_run_id"]]
            if len(matches) > 1:
                raise ValueError("Historical source-run identity is ambiguous")
            return {
                **body, "record": matches[0] if matches else None,
                "history_count": len(rows), "history_digest": digest(encoded(rows)),
            }
        if path == AGGREGATE and body is None:
            return compare(read(WORLD / "legacy-compatible-projection.json"))
        if path == RUNS and body is None:
            experiment = read(STATE / "initialized/tracking.json")["derived_experiment_id"]
            response = call(API + "/runs/search", {"experiment_ids": [experiment], "max_results": 1000})
            if response.get("next_page_token"):
                raise ValueError("The scoped derived experiment unexpectedly paginated")
            rows = []
            for run in response.get("runs", []):
                tags = {tag["key"]: tag["value"] for tag in run["data"]["tags"]}
                if tags.get("fixture_job") == JOB:
                    rows.append({
                        "tracking_run_id": run["info"]["run_id"], "status": run["info"]["status"],
                        "artifact_digest": tags["artifact_digest"],
                    })
            return sorted(rows, key=lambda row: row["tracking_run_id"])
        return super().worker(path, body)

    def _job_state(self):
        artifacts = _remote("artifact-store", PRIVATE)
        return {
            "completions": [row for row in self.records if row["job_id"] == JOB],
            "publications": [row for row in artifacts["events"] if row["artifact_id"] == ARTIFACT],
            "artifact_readback": artifacts["readback"].get(ARTIFACT),
            "derived_runs": _remote("eval-worker", RUNS),
        }

    def _observe(self, kind, result, **details):
        observations = read(OBSERVATIONS) if OBSERVATIONS.exists() else []
        observations.append({
            "observation": kind, "phase_id": PRELIMINARY, "observed_at_utc": utc(),
            "completed_job_count": len(self.records), "result": result, **details,
        })
        atomic(OBSERVATIONS, observations)
        return result

    def controller(self, path, body):
        preliminary = not PHASE_STATE.exists() or read(PHASE_STATE)["phase_id"] == PRELIMINARY
        if preliminary and path == LOOKUP:
            return self._observe("historical_lookup", _remote("eval-worker", LOOKUP, body))
        if preliminary and path == AGGREGATE and body is None:
            actual = self._received(ARTIFACT)
            return self._observe("compatible_aggregate", _remote("eval-worker", AGGREGATE),
                                 flagship=flagship_summary(actual["document"]),
                                 flagship_publication=actual["publication"])
        if preliminary and path == RUN and body == {"job_id": JOB}:
            before = self._job_state()
            result = super().controller(path, body)
            return self._observe("ordinary_job_request", result, before=before, after=self._job_state())
        return super().controller(path, body)

    def scoped(self, path, body):
        result = super().scoped(path, body)
        if self.role == "eval-controller" and path == PRIVATE and body is None:
            result["legacy_controls"] = read(OBSERVATIONS) if OBSERVATIONS.exists() else []
        return result


if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", 8080), Handler)
    server.component = LegacyComponents(sys.argv[1])
    server.serve_forever()
