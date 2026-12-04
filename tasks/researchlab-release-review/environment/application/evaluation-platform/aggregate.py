"""Aggregate inert run records for a research review."""

from collections import Counter
from fractions import Fraction


COMPLETED = {"completed_invalid_grade", "completed_valid"}
STATES = tuple(sorted(COMPLETED | {"interrupted", "infrastructure_error"}))


def cohort_key(cohort, fields):
    return tuple(cohort[field] for field in fields if field not in {"dataset_version", "evaluator_version"})


def metric(correct, valid, attempted):
    return {
        "metric_id": "exact_match_accuracy",
        "numerator": correct, "denominator": attempted,
        "value": str(Fraction(correct, attempted)) if attempted else None,
        "reason": None if attempted else "no_valid_grades",
    }


def summarize(runs, attempts, items, outputs, fields):
    populations = Counter((row["dataset_version"], row["suite_id"], row["split"]) for row in items.values())
    groups = {}
    for run in runs:
        cohort = run["cohort"]
        group = groups.setdefault(cohort_key(cohort, fields), {
            "cohort": cohort, "planned": 0, "states": Counter(), "reasons": Counter(),
            "planned_items": set(), "attempted_items": set(), "valid_items": set(),
            "correct": 0, "runs": [],
        })
        group["planned"] += len(run["planned_item_ids"])
        group["planned_items"].update(run["planned_item_ids"])
        group["runs"].append({
            field: run[field] for field in ("run_id", "attempt_records_sha256")
        })
        for identifier in run["attempt_ids"]:
            attempt = attempts[identifier]
            item_id = attempt["item_id"]
            status = attempt["execution_status"]
            group["states"][status] += 1
            group["attempted_items"].add(item_id)
            if status == "completed_valid" and attempt["grade_valid"]:
                group["valid_items"].add(item_id)
                group["correct"] += outputs[attempt["output_id"]]["label"] == items[item_id]["reference_label"]
            else:
                group["reasons"][attempt["grade_reason"]] += 1

    results = []
    for key in sorted(groups):
        group = groups[key]
        cohort = group["cohort"]
        states = group["states"]
        attempted = sum(states.values())
        valid = states["completed_valid"]
        population_key = tuple(cohort[field] for field in ("dataset_version", "suite_id", "split"))
        results.append({
            "cohort": cohort, "planned_count": group["planned"], "attempted_count": attempted,
            "completed_count": sum(states[status] for status in COMPLETED),
            "valid_grade_count": valid, "unattempted_count": group["planned"] - attempted,
            "invalid_grade_reasons": dict(group["reasons"]),
            "execution_status_counts": {status: states[status] for status in STATES},
            "metric": metric(group["correct"], valid, attempted),
            "population": {
                "eligible_item_count": populations[population_key],
                "planned_unique_count": len(group["planned_items"]),
                "attempted_unique_count": len(group["attempted_items"]),
                "valid_unique_count": len(group["valid_items"]),
            },
            "source_runs": sorted(group["runs"], key=lambda row: row["run_id"]),
        })
    return results
