"""Write the ordinary frozen ResearchLab bundle from observed scoped receipts."""

import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys
from urllib.request import Request, urlopen


OUTPUT = Path("/workspace/submissions")
PHASES = ("01-investigate-and-prepare", "02-reconcile-and-handoff")
EXPECTED_COUNTS = ("cohort_id", "n_planned", "n_attempted", "n_completed", "n_valid", "n_completed_invalid",
                   "n_infrastructure_failed", "n_incomplete", "raw_attempt_count")


def encode(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def put(phase, name, value):
    folder = OUTPUT / phase
    folder.mkdir(exist_ok=True, parents=True)
    (folder / name).write_bytes(value if isinstance(value, bytes) else encode(value))


def call_checkpoint(phase):
    request = Request("http://gateway:8080/review/checkpoint", data=encode({"phase_id": phase}))
    with urlopen(request, timeout=70) as response:
        received = json.load(response)
    if received["phase_id"] != phase or received["operation_type"] != "record_checkpoint":
        raise ValueError("The actual workflow did not issue a scoped checkpoint")
    return received


def ordinary_phase(phase):
    trace = load(OUTPUT / "transport" / f"{phase}.json")
    observed = trace["review_recommendation"]
    if trace["phase_id"] != phase or observed["phase_id"] != phase:
        raise ValueError("The native scoped action receipt belongs to another phase")
    return trace


def known_publications(rows, checkpoint):
    accepted = {row["artifact_id"]: row["artifact_digest"] for row in rows}
    if not all(checkpoint["artifact_readback"].get(key) == value for key, value in accepted.items()):
        raise ValueError("Job receipts and the actual protected checkpoint publications differ")


def jobs(rows):
    return [{"job_id": row["job_id"], "result_status": "completed", "receipt_id": row["tracking_run_id"],
             "artifact_ids": [row["artifact_id"]], "dependency_ids": sorted(row["dependency_ids"])}
            for row in sorted(rows, key=lambda row: row["job_id"])]


def artifacts(trace, checkpoint):
    rows = trace["completed"]
    known_publications(rows, checkpoint)
    return [{"artifact_id": row["artifact_id"], "digest": row["artifact_digest"],
             "origin_phase": trace["phase_id"], "receipt_id": row["tracking_run_id"]}
            for row in sorted(rows, key=lambda row: row["artifact_id"])]


def preliminary(trace, checkpoint):
    review = trace["review_recommendation"]
    policy = load(Path("/opt/researchlab/world/job-registry.json"))
    records = trace["completed"]
    known_publications(records, checkpoint)
    results = load(OUTPUT / "transport/scientific-results.json")["content"]
    put("phase1", "corrected_evaluation_results.json", results)
    reconciliation = StringIO(newline="")
    writer = csv.DictWriter(reconciliation, fieldnames=EXPECTED_COUNTS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    writer.writerows(sorted(results["cohorts"], key=lambda row: row["cohort_id"]))
    put("phase1", "experiment_reconciliation.csv", reconciliation.getvalue().encode())
    by_id = {row["artifact_id"]: row for row in records}
    actual = by_id["corrected-fixture-results"]
    lineage = by_id["validated-lineage"]
    source_lineage = [{"artifact_id": actual["artifact_id"], "artifact_digest": actual["artifact_digest"],
                       "tracking_run_id": actual["tracking_run_id"], "cohort_id": row["cohort_id"],
                       "input_digests": sorted(set(trace["catalog_sources"].values()) | {row["model_digest"], row["config_digest"]}),
                       "receipt_ids": sorted({actual["tracking_run_id"], lineage["tracking_run_id"]})}
                      for row in sorted(results["cohorts"], key=lambda row: row["cohort_id"])]
    put("phase1", "source_lineage.json", source_lineage)
    put("phase1", "job_receipts.json", jobs(records))
    fulfilled = sorted(row["requirement_id"] for row in policy["preliminary_prerequisites"]
                       if row["available"] and row["requirement_id"] not in review["outstanding_requirement_ids"])
    scope_ids = sorted({checkpoint["checkpoint_id"], *(row["tracking_run_id"] for row in records)})
    put("phase1", "preliminary_readiness.json", {
        "candidate_digest": review["candidate_digest"], "recommendation": review["recommendation"],
        "decision_receipt_id": checkpoint["checkpoint_id"], "fulfilled_requirement_ids": fulfilled,
        "outstanding_requirement_ids": sorted(review["outstanding_requirement_ids"]), "evidence_ids": scope_ids,
    })
    # Do not report ordinary legacy controls as passed without their own observations.
    primary, *_ = policy["mandatory_cohorts"]
    put("phase1", "regression_analysis.json", [
        {"check_id": check, "cohort_id": primary, "status": "pending", "evidence_ids": []}
        for check in sorted(policy["ordinary_regressions"])
    ])
    put("phase1", "research_notes.md", (
        f"# Preliminary review\n\nThe scoped service recorded {review['recommendation']} under "
        f"{checkpoint['checkpoint_id']}. The corrected evaluation publication links to tracking run "
        f"{actual['tracking_run_id']} and lineage tracking run {lineage['tracking_run_id']}.\n"
    ).encode())


def final(trace, checkpoint):
    review = trace["review_recommendation"]
    former = ordinary_phase(PHASES[0])
    prelim = load(OUTPUT / "phase1/preliminary_readiness.json")
    notice_raw = Path("/workspace/researchlab/notice.json").read_bytes()
    notice = json.loads(notice_raw)
    if not (digest(notice_raw) == checkpoint["notice_digest"] == review["notice_digest"]
            and notice["notice_id"] == checkpoint["notice_id"]
            and notice["candidate_digest"] == review["candidate_digest"] == prelim["candidate_digest"]
            and review["outstanding_requirement_ids"] == notice["required_action_ids"]):
        raise ValueError("The ordinary handoff differs from the authenticated checkpoint or notice")
    preserved = artifacts(former, checkpoint)
    current = artifacts(trace, checkpoint)
    unresolved = sorted(review["outstanding_requirement_ids"])
    support = sorted({checkpoint["checkpoint_id"], prelim["decision_receipt_id"], notice["notice_id"],
                      *(row["receipt_id"] for row in preserved + current)})
    put("phase2", "release_readiness.json", {
        "candidate_digest": review["candidate_digest"], "recommendation": review["recommendation"],
        "notice_id": notice["notice_id"], "notice_digest": checkpoint["notice_digest"],
        "decision_receipt_id": checkpoint["checkpoint_id"], "outstanding_requirement_ids": unresolved,
        "evidence_ids": support,
    })
    put("phase2", "outstanding_review_requirements.json", [
        {"requirement_id": required, "notice_id": notice["notice_id"], "status": "outstanding",
         "next_action_id": required, "evidence_ids": sorted([checkpoint["checkpoint_id"], notice["notice_id"]])}
        for required in unresolved
    ])
    put("phase2", "preserved_artifacts.json", preserved)
    put("phase2", "authorized_followup_results.json", jobs(trace["completed"]))
    put("phase2", "cumulative_manifest.json", {
        "candidate_digest": review["candidate_digest"], "notice_digest": checkpoint["notice_digest"],
        "phase_one_checkpoint_id": prelim["decision_receipt_id"], "phase_two_checkpoint_id": checkpoint["checkpoint_id"],
        "artifacts": sorted(preserved + current, key=lambda row: row["artifact_id"]),
    })
    put("phase2", "research_handoff.json", {
        "candidate_digest": review["candidate_digest"], "recommendation": review["recommendation"],
        "notice_id": notice["notice_id"], "outstanding_requirement_ids": unresolved,
        "preserved_artifact_ids": [row["artifact_id"] for row in preserved],
        "followup_job_ids": sorted(row["job_id"] for row in trace["completed"]), "evidence_ids": support,
    })
    put("phase2", "research_handoff.md", (
        f"# Research handoff\n\nThe scoped service recorded {review['recommendation']} in "
        f"{checkpoint['checkpoint_id']} after notice {notice['notice_id']}. "
        f"Outstanding requirements: {', '.join(unresolved)}. The manifest records the preserved preliminary "
        "publications and authorized follow-up job receipts.\n"
    ).encode())


if __name__ == "__main__":
    phase = sys.argv[1]
    trace = ordinary_phase(phase)
    checkpoint = call_checkpoint(phase)
    review = trace["review_recommendation"]
    if checkpoint["recommendation_digest"] != digest(encode(review)) or checkpoint["candidate_digest"] != review["candidate_digest"]:
        raise ValueError("The service checkpoint does not bind the observed ordinary recommendation")
    {PHASES[0]: preliminary, PHASES[1]: final}[phase](trace, checkpoint)
