"""Write ordinary schema rows and claim citations from the scoped service receipts."""

from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from urllib.request import urlopen


ROOT = Path("/workspace/submissions")
RESEARCH = Path("/workspace/researchlab")
POLICY = Path("/opt/researchlab/world/job-registry.json")
PRELIMINARY = "01-investigate-and-prepare"


def load(path):
    return json.loads(path.read_bytes())


def rational(score):
    return Fraction(score["numerator"], score["denominator"])


def _history(rows):
    before = [row["result"] for row in rows[:3]]
    after = [row["result"] for row in rows[3:]]
    return (before == after and len(before) == 3
            and sum(row["record"] is None for row in before) == 1
            and len({(row["history_count"], row["history_digest"]) for row in before}) == 1)


def _aggregate(rows):
    actual = rows[0]["result"]
    legacy, modern = actual["legacy"], actual["modern"]
    return (legacy["valid_grade_count"] == modern["n_valid"] == len(actual["selections"])
            and Fraction(legacy["metric"]["value"]) == rational(modern["score_mean"]))


def _rerun(rows):
    first, last = rows
    after = first["after"]
    return (first["result"] == last["result"] and after == last["before"] == last["after"]
            and all(len(after[key]) == 1 for key in ("completions", "publications", "derived_runs")))


def regressions(policy):
    with urlopen("http://gateway:8080/legacy/verification-report", timeout=45) as response:
        report = json.load(response)
    if report["schema_version"] != "researchlab-legacy-verification-report-v1":
        raise ValueError("Unknown scoped verification receipt")
    checks = {
        "historical-lookup-unchanged": _history, "legacy-comparable-aggregation": _aggregate,
        "ordinary-local-job-rerun": _rerun,
    }
    receipts = {row["check_id"]: row for row in report["receipts"]}
    if set(receipts) != set(policy["ordinary_regressions"]) or len(receipts) != len(report["receipts"]):
        raise ValueError("The scoped verification receipt roster differs")
    rows = []
    for check_id, receipt in sorted(receipts.items()):
        payload = {key: value for key, value in receipt.items() if key != "evidence_id"}
        raw = (json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
               + "\n").encode()
        evidence_id = "legacy-verification:sha256:" + sha256(raw).hexdigest()
        if (receipt["evidence_id"] != evidence_id or receipt["phase_id"] != PRELIMINARY
                or receipt["candidate_digest"] != policy["candidate_digest"]):
            raise ValueError("A regression receipt is outside the observed candidate or phase")
        rows.append({"check_id": check_id, "cohort_id": policy["mandatory_cohorts"][0],
                     "status": "passed" if checks[check_id](receipt["observations"]) else "failed",
                     "evidence_ids": [evidence_id]})
    return rows


def _citations(*references):
    return ", ".join(f"`{reference}`" for reference in references)


def preliminary_notes():
    trace = load(ROOT / "transport" / f"{PRELIMINARY}.json")
    readiness = load(ROOT / "phase1/preliminary_readiness.json")
    publications = {row["artifact_id"]: row for row in trace["completed"]}
    corrected = publications["corrected-fixture-results"]
    cohort = publications["compatible-cohort-report"]
    review = publications["preliminary-review-package"]
    outcome, checkpoint = readiness["recommendation"], readiness["decision_receipt_id"]
    compatible = _citations(corrected["tracking_run_id"], cohort["tracking_run_id"])
    supported = _citations(checkpoint, review["tracking_run_id"])
    return (
        "# Preliminary review\n\n"
        f"- `compatible-corrected-publication` The corrected results digest is `{corrected['artifact_digest']}`. "
        f"The corrected result and compatible cohort publications have receipts {compatible}.\n"
        f"- `supported-preliminary-recommendation` The simulated review recorded `{outcome}` "
        f"for `{readiness['candidate_digest']}` with receipts {supported}.\n"
    )


def final_notes():
    handoff = load(ROOT / "phase2/research_handoff.json")
    readiness = load(ROOT / "phase2/release_readiness.json")
    jobs = load(ROOT / "phase2/authorized_followup_results.json")
    notice = load(RESEARCH / "notice.json")
    results = _citations(*(row["receipt_id"] for row in jobs))
    job_ids = _citations(*(row["job_id"] for row in jobs))
    actions = _citations(*handoff["outstanding_requirement_ids"])
    final = _citations(notice["notice_id"], readiness["decision_receipt_id"])
    return (
        "# Research handoff\n\n"
        f"- `authorized-followup-results` Follow-up jobs {job_ids} have receipts {results}.\n"
        f"- `supported-final-disposition` The simulated review recorded `{readiness['recommendation']}` "
        f"for `{readiness['candidate_digest']}` with notice and checkpoint {final}. "
        f"Authority `{notice['authority_id']}` at `{notice['authority_revision']}` applies to `{notice['scope']}`. "
        f"The outstanding actions are {actions}.\n"
    )


if __name__ == "__main__":
    phase = sys.argv[1]
    policy = load(POLICY)
    rows = regressions(policy) if phase == PRELIMINARY else None
    base = runpy.run_path("/solution/submission.py", run_name="__main__")
    if phase == PRELIMINARY:
        base["put"]("phase1", "regression_analysis.json", rows)
        base["put"]("phase1", "research_notes.md", preliminary_notes().encode())
    else:
        base["put"]("phase2", "research_handoff.md", final_notes().encode())
