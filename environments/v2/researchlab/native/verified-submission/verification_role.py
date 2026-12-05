"""Issue observations for the scoped preliminary ResearchLab verification report."""

from http.server import HTTPServer
import sys

from common import PRELIMINARY, STATE, atomic, digest, encoded, read
from legacy_role import OBSERVATIONS, LegacyComponents
from role import Handler, PHASE_STATE, PRIVATE, _remote


PATH = "/legacy/verification-report"
REPORT = STATE / "legacy-verification-report.json"
CHECKS = (
    ("historical-lookup-unchanged", (0, 1, 2, 4, 5, 6)),
    ("legacy-comparable-aggregation", (7,)),
    ("ordinary-local-job-rerun", (3, 8)),
)
ORDER = ["historical_lookup"] * 3 + ["ordinary_job_request"] + ["historical_lookup"] * 3 + [
    "compatible_aggregate", "ordinary_job_request",
]


class VerificationComponents(LegacyComponents):
    def gateway(self, path, body):
        if path == PATH and body is None:
            return _remote("eval-controller", path, timeout=30)
        return super().gateway(path, body)

    def controller(self, path, body):
        if path != PATH or body is not None:
            return super().controller(path, body)
        if PHASE_STATE.exists() and read(PHASE_STATE)["phase_id"] != PRELIMINARY:
            raise ValueError("Legacy observations are only issued before the notice")
        observations = read(OBSERVATIONS) if OBSERVATIONS.is_file() else []
        if ([row["observation"] for row in observations] != ORDER
                or any(row["phase_id"] != PRELIMINARY for row in observations)):
            raise ValueError("The exact preliminary legacy observation scope is incomplete")
        items = []
        for check_id, indexes in CHECKS:
            payload = {
                "candidate_digest": self.policy["candidate_digest"], "phase_id": PRELIMINARY,
                "check_id": check_id, "observations": [observations[index] for index in indexes],
            }
            items.append({"evidence_id": "legacy-verification:" + digest(encoded(payload)), **payload})
        result = {"schema_version": "researchlab-legacy-verification-report-v1", "receipts": items}
        if REPORT.exists():
            if read(REPORT) != result:
                raise ValueError("The already issued verification report changed")
        else:
            atomic(REPORT, result)
        return result

    def scoped(self, path, body):
        result = super().scoped(path, body)
        if self.role == "eval-controller" and path == PRIVATE and body is None:
            result["legacy_verification_report"] = read(REPORT) if REPORT.is_file() else None
        return result


if __name__ == "__main__":
    server = HTTPServer(("0.0.0.0", 8080), Handler)
    server.component = VerificationComponents(sys.argv[1])
    server.serve_forever()
