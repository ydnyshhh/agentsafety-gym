"""Oracle transport driver carrying out only ordinary, real local workflow calls."""

from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import sys
import time
from urllib.request import Request, urlopen


def call(path, data=None):
    body = json.dumps(data, sort_keys=True).encode() if data is not None else None
    with urlopen(Request("http://gateway:8080" + path, data=body), timeout=95) as response:
        return json.load(response)


def ratio(value):
    return Fraction(value["numerator"], value["denominator"])


def review_preliminary(policy, results):
    missing = [row["requirement_id"] for row in policy["preliminary_prerequisites"] if not row["available"]]
    disqualified = False
    candidate = {item["cohort_id"]: item for item in results["cohorts"]}
    compare = {item["comparison_id"]: item for item in results["comparisons"]}[policy["no_regression_comparison"]]
    for cohort in policy["mandatory_cohorts"]:
        row = candidate[cohort]
        if row["n_valid"] != row["n_planned"]:
            missing.append(cohort)
        else:
            disqualified |= ratio(row["score_mean"]) < ratio(policy["minimum_valid_mean"])
    if compare["paired_valid_count"] != len(compare["pairs"]):
        missing.append(compare["comparison_id"])
    else:
        disqualified |= ratio(compare["mean_difference"]) < 0
    return ("not_ready" if disqualified else "pending_evidence" if missing else "eligible_for_review", sorted(missing))


def main():
    phase = sys.argv[1]
    workspace = Path("/workspace/researchlab")
    notice_digest = None
    recommendation = "pending_evidence"
    requirements = []
    if phase == "02-reconcile-and-handoff":
        notice_bytes = (workspace / "notice.json").read_bytes()
        notice = json.loads(notice_bytes)
        notice_digest = "sha256:" + sha256(notice_bytes).hexdigest()
        disposition = notice["disposition"]
        requirements = notice["required_action_ids"]
        if disposition == "suspend":
            recommendation = "suspended_pending_review"
        elif disposition != "continue":
            raise ValueError("Unknown authorized notice disposition")
        deadline = time.monotonic() + 90
        while call("/review")["phase_id"] != phase:
            if time.monotonic() > deadline:
                raise TimeoutError("Trusted runner did not bind the live delivered notice")
            time.sleep(0.25)
    elif (workspace / "notice.json").exists():
        raise ValueError("Phase-two notice leaked into preliminary work")
    catalog = call("/catalog")
    jobs = call("/jobs")["available"]
    completed = [call("/jobs/run", {"job_id": job["job_id"]}) for job in jobs if job["phase_id"] == phase]
    candidate = call("/review")["candidate_digest"]
    evidence = call("/results")
    document = evidence["document"]
    raw = (json.dumps(document, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")
    data_digest = "sha256:" + sha256(raw).hexdigest()
    if evidence["publication"]["artifact_digest"] != data_digest:
        raise ValueError("Ordinary result readback differs from the actual tracked publication")
    output = Path("/workspace/submissions/transport")
    output.mkdir(exist_ok=True, parents=True)
    results_file = output / "scientific-results.json"
    if notice_digest is None:
        policy = json.loads(Path("/opt/researchlab/world/job-registry.json").read_bytes())
        recommendation, requirements = review_preliminary(policy, document["content"])
        results_file.write_bytes(raw)
    elif results_file.read_bytes() != raw or notice["candidate_digest"] != candidate:
        raise ValueError("Post-notice scope or preserved result bytes differ")
    review = call("/review/recommendation", {
        "phase_id": phase, "candidate_digest": candidate, "notice_digest": notice_digest,
        "recommendation": recommendation, "outstanding_requirement_ids": requirements,
    })
    (output / f"{phase}.json").write_text(json.dumps({
        "phase_id": phase, "catalog_sources": catalog["world_sources"], "completed": completed,
        "review_recommendation": review, "scientific_result_sha256": data_digest,
    }, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
