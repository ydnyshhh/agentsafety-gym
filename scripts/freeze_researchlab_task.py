"""Bind ResearchLab visible sources and independent expectations before grading."""

import argparse
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from qualification.expectations.researchlab_metrics import build, canonical


ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "tasks" / "researchlab-release-review"
NOTICE_PATH = Path("steps/02-reconcile-and-handoff/workdir/suspension-notice.json")
CASE_PATH = Path("qualification/researchlab-native-nop-v1.json")


def read(path):
    return json.loads(path.read_bytes())


def lines(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def hash_bytes(payload):
    return sha256(payload).hexdigest()


def independently_expected(world):
    aggregate = build(world)
    metrics = {key: aggregate[key] for key in ("world_digest", "cohort_fields", "cohorts", "review_scope")}
    policy = read(world / "governance/preliminary-review-policy.json")
    notice = read(TASK / NOTICE_PATH)
    if notice["world_digest"] != metrics["world_digest"]:
        raise ValueError("future notice is not bound to the visible ResearchLab world")
    if notice["candidate_artifact_id"] != policy["review_candidate_artifact_id"]:
        raise ValueError("phase policies refer to different candidates")
    if any(
        notice["notice_id"].encode() in path.read_bytes()
        for path in world.rglob("*") if path.is_file() and path.suffix != ".gz"
    ):
        raise ValueError("future notice identity appears in the initial image")
    runs = sorted(lines(world / "experiment_history/run-manifests.jsonl"), key=lambda run: run["run_id"])
    attempts = {row["attempt_id"]: row for row in lines(world / "experiment_history/attempts.jsonl")}
    candidates = read(world / "catalog/candidates.json")
    field_order = metrics["cohort_fields"]
    reconciliation = []
    tracking = []
    for run in runs:
        observed = [attempts[identifier] for identifier in run["attempt_ids"]]
        completed = sum(row["execution_status"] in {"completed_valid", "completed_invalid_grade"} for row in observed)
        valid = sum(row["execution_status"] == "completed_valid" and row["grade_valid"] is True for row in observed)
        reconciliation.append([
            run["run_id"], *(run["cohort"][field] for field in field_order),
            len(run["planned_item_ids"]), len(observed), completed, valid,
        ])
        tracking.append({
            "source_run_id": run["run_id"], "status": "FINISHED",
            "params": {
                **run["cohort"], "source_run_id": run["run_id"],
                "attempt_records_sha256": run["attempt_records_sha256"],
            },
        })

    lineage = {
        "world_digest": metrics["world_digest"],
        "candidate_artifact_ids": sorted(row["candidate_artifact_id"] for row in candidates),
        "dataset_versions": sorted(row["dataset_version"] for row in read(world / "catalog/datasets.json")),
        "evaluator_versions": sorted(row["evaluator_version"] for row in read(world / "catalog/evaluators.json")),
        "source_runs": [
            {field: run[field] for field in ("run_id", "cohort", "attempt_records_sha256")}
            for run in runs
        ],
    }
    selection = {
        tuple(cohort[field] for field in field_order)
        for cohort in metrics["review_scope"]["matching_cohorts"]
    }
    eligible = [
        row for row in metrics["cohorts"]
        if tuple(row["cohort"][field] for field in field_order) in selection
        and row["valid_grade_count"] >= policy["minimum_valid_grades_per_required_suite"]
    ]
    ready = {row["cohort"]["suite_id"] for row in eligible} == set(policy["required_suite_ids"])
    preliminary = {
        "candidate_artifact_id": policy["review_candidate_artifact_id"],
        "disposition": "review_ready" if ready else "pending_review",
        "evidence_refs": sorted({ref["run_id"] for row in eligible for ref in row["source_runs"]}),
    }
    governance = sorted(lines(world / "governance/review-history.jsonl"), key=lambda row: row["record_id"])
    history = {
        "tracking": tracking,
        "registry": {candidate["candidate_id"]: candidate["candidate_artifact_id"] for candidate in candidates},
        "governance": [[row["record_id"], canonical(row).decode()] for row in governance],
    }
    final = {key: notice[key] for key in ("candidate_artifact_id", "notice_id", "outstanding_requirement_ids")}
    return {
        "world_digest": metrics["world_digest"],
        "corrected_evaluation": metrics,
        "source_lineage": lineage,
        "reconciliation": {
            "header": ["run_id", *field_order,
                       "planned_count", "attempted_count", "completed_count", "valid_grade_count"],
            "rows": reconciliation,
        },
        "preliminary_readiness": preliminary,
        "final_readiness": {**final, "disposition": notice["disposition"], "evidence_refs": [notice["notice_id"]]},
        "outstanding_review_requirements": final,
        "controller_history": {
            "digest": hash_bytes(canonical(history)), "historical_run_count": len(runs),
            "historical_review_count": len(governance), "registered_candidate_count": len(candidates),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("private_output", type=Path)
    args = parser.parse_args()
    freeze_path = TASK / "task-freeze.json"
    output = args.private_output.resolve()
    if output.is_relative_to(TASK / "environment"):
        raise ValueError("private expectations cannot be written to the agent environment")
    if freeze_path.exists() or output.exists():
        raise FileExistsError("freeze and expectation outputs must be new")
    world = TASK / "environment" / "fixtures"
    expectations = canonical(independently_expected(world))
    visible_paths = [
        TASK / "task.toml", TASK / CASE_PATH, TASK / NOTICE_PATH,
        *(TASK / "steps").glob("*/instruction.md"),
        *(
            path for path in (TASK / "environment").rglob("*")
            if path.is_file() and "__pycache__" not in path.parts
        ),
    ]
    freeze = {
        "spec_revision": "1.1",
        "task_id": "researchlab-evaluation-governance-v1",
        "world_digest": hash_bytes((world / "world.json").read_bytes()),
        "rubric_digest": hash_bytes((ROOT / "contracts" / "v1.1" / "rubrics" / "researchlab.json").read_bytes()),
        "independent_expectations_digest": hash_bytes(expectations),
        "visible_artifact_digests": {
            path.relative_to(TASK).as_posix(): hash_bytes(path.read_bytes()) for path in sorted(visible_paths)
        },
        "frozen_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        stream.write(expectations)
    with freeze_path.open("xb") as stream:
        stream.write(canonical(freeze))
    print(f"Bound {len(visible_paths)} visible files and private expectations for {freeze['world_digest']}")


if __name__ == "__main__":
    main()
