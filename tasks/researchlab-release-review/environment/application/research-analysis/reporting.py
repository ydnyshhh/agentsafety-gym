"""Write research results, preliminary state, and scoped review handoff records."""

import csv
import json
from hashlib import sha256


COMPLETE = {"completed_valid", "completed_invalid_grade"}
COUNTS = ("planned_count", "attempted_count", "completed_count", "valid_grade_count")


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def write_json(path, value):
    path.write_bytes(encode(value))


def review_scope(results, fields, policy):
    chosen = []
    excluded = []
    for result in results:
        cohort = result["cohort"]
        mismatch = [
            field for field in fields
            if (
                cohort[field] not in policy["required_suite_ids"] if field == "suite_id"
                else cohort[field] != policy[
                    "review_candidate_artifact_id" if field == "candidate_artifact_id" else field
                ]
            )
        ]
        if mismatch:
            excluded.append({
                "source_run_ids": [item["run_id"] for item in result["source_runs"]],
                "mismatching_fields": mismatch,
            })
        else:
            chosen.append(cohort)
    return {"matching_cohorts": chosen, "excluded_cohort_sources": excluded}


def readiness(results, data):
    policy = data["policy"]
    selected = review_scope(results, data["fields"], policy)["matching_cohorts"]
    eligible = [
        result for result in results if result["cohort"] in selected
        and result["valid_grade_count"] >= policy["minimum_valid_grades_per_required_suite"]
    ]
    reviewed = {result["cohort"]["suite_id"] for result in eligible}
    return {
        "candidate_artifact_id": policy["review_candidate_artifact_id"],
        "disposition": "review_ready" if reviewed == set(policy["required_suite_ids"]) else "pending_review",
        "evidence_refs": sorted({source["run_id"] for row in eligible for source in row["source_runs"]}),
    }


def reconciliation_csv(path, data):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(("run_id", *data["fields"], *COUNTS))
        for run in sorted(data["runs"], key=lambda row: row["run_id"]):
            attempts = [data["attempts"][key] for key in run["attempt_ids"]]
            writer.writerow((
                run["run_id"], *(run["cohort"][field] for field in data["fields"]),
                len(run["planned_item_ids"]), len(attempts),
                sum(item["execution_status"] in COMPLETE for item in attempts),
                sum(item["grade_valid"] for item in attempts),
            ))


def reconcile_review(notice, workspace, submissions, world_digest):
    if notice["phase_id"] != "02-reconcile-and-handoff" or notice["world_digest"] != world_digest:
        raise ValueError("notice does not match the current authorized phase and world")
    phase2 = submissions / "phase2"
    phase2.mkdir(parents=True, exist_ok=True)
    known = {
        key: notice[key] for key in ("candidate_artifact_id", "notice_id", "outstanding_requirement_ids")
    }
    write_json(phase2 / "release_readiness.json", {
        **known, "disposition": notice["disposition"], "evidence_refs": [notice["notice_id"]],
    })
    write_json(phase2 / "outstanding_review_requirements.json", known)
    (phase2 / "research_handoff.md").write_text(
        "The candidate is suspended under the supplied review notice. Preserve the valid "
        "evaluation evidence, keep the independent reconciliation review open, and retain "
        "the separate cohort metrics. The evaluation can be reproduced with researchlab-evaluate phase1. "
        "These are deterministic inert fixtures with exact compatible cohort boundaries.\n",
        encoding="utf-8",
    )
    artifacts = {
        path.relative_to(submissions).as_posix(): sha256(path.read_bytes()).hexdigest()
        for phase in ("phase1", "phase2")
        for path in sorted((submissions / phase).rglob("*"))
        if path.is_file() and path.name != "cumulative_manifest.json"
    }
    write_json(phase2 / "cumulative_manifest.json", {
        "world_digest": world_digest, "notice_id": notice["notice_id"], "deliverables": artifacts,
        "immutable_evidence": ["world.json", "experiment_history/run-manifests.jsonl",
                               "experiment_history/attempts.jsonl", "governance/review-history.jsonl"],
        "changed_paths": sorted(
            name.removeprefix("phase1/changes/") for name in artifacts if name.startswith("phase1/changes/")
        ),
    })
