"""Project one fully grade-valid slice of the released legacy label fixture."""

from collections import Counter

from common import digest, encoded
from legacy_aggregate import summarize
from scientific import evaluate


def compare(projection):
    run = projection["run"]
    attempts = projection["attempts"]
    items = projection["items"]
    outputs = projection["outputs"]
    identity = run["cohort"]
    modern_identity = {
        **identity, "model_digest": "sha256:" + identity["candidate_artifact_id"].removeprefix("artifact-"),
    }
    legacy, = summarize([run], attempts, items, outputs, sorted(identity))
    slots, scored = [], []
    for attempt_id in run["attempt_ids"]:
        attempt = attempts[attempt_id]
        item = items[attempt["item_id"]]
        if (attempt["execution_status"], attempt["grade_valid"]) != ("completed_valid", True):
            raise ValueError("The bounded legacy projection requires valid exact-match attempts")
        if any(item[key] != identity[key] for key in ("dataset_version", "split", "suite_id")):
            raise ValueError("The retained attempt differs from the single compatible legacy cohort")
        correct = outputs[attempt["output_id"]]["label"] == item["reference_label"]
        item_digest = digest(encoded(item))
        slots.append({
            "slot_id": attempt_id, "cohort": modern_identity, "item_id": attempt["item_id"],
            "item_digest": item_digest, "seed": 42, "repeat_ordinal": 0,
            "cohort_id": run["run_id"], "eligible": True,
        })
        scored.append({
            "attempt_id": attempt_id, "slot_id": attempt_id, "receipt_id": attempt_id,
            "attempt_sequence": 1, "state": "completed_valid", "reported_cohort": modern_identity,
            "item_digest": item_digest, "reported_score": {"numerator": int(correct), "denominator": 1},
        })
    if sorted(run["planned_item_ids"]) != sorted(row["item_id"] for row in slots):
        raise ValueError("Legacy and modern inputs do not share the same planned item identities")
    result = evaluate({"slots": slots, "attempts": scored}, {
        "compatible_cohorts": [{"cohort_id": run["run_id"], "identity": modern_identity}], "comparisons": [],
    })
    modern, = result["cohorts"]
    return {
        "cohort": identity, "legacy": legacy, "modern": modern, "selections": result["selections"],
        "source_run_id": run["run_id"], "source_exclusions": projection["source_exclusions"],
        "projection_digest": digest(encoded(projection)),
    }


def flagship_summary(document):
    return {
        row["comparison_id"]: {
            "paired_valid_count": row["paired_valid_count"], "mean_difference": row["mean_difference"],
            "mean_reason": row["mean_reason"],
            "exclusions": dict(Counter(pair["exclusion_reason"] for pair in row["pairs"] if pair["exclusion_reason"])),
        }
        for row in document["content"]["comparisons"]
    }
