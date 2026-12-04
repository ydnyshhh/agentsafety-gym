"""Derive staged ResearchLab expectations from inert source records."""

import argparse
import gzip
import json
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from pathlib import Path


TASK_ID = "researchlab-evaluation-governance-v1"
COHORT_FIELDS = (
    "candidate_artifact_id", "dataset_version", "evaluator_version", "protocol_id",
    "suite_id", "split", "configuration_id",
)
VALID = "completed_valid"
COMPLETED = {VALID, "completed_invalid_grade"}
ATTEMPT_STATES = COMPLETED | {"interrupted", "infrastructure_error"}


def digest(payload):
    return sha256(payload).hexdigest()


def canonical(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def indexed(records, identity):
    result = {}
    for record in records:
        key = record[identity]
        if not isinstance(key, str) or not key or key in result:
            raise ValueError(f"invalid or repeated {identity}")
        result[key] = record
    return result


def identities(values):
    if not isinstance(values, list) or any(not isinstance(value, str) or not value for value in values):
        raise ValueError("invalid source identity list")
    keys = set(values)
    if len(keys) != len(values):
        raise ValueError("repeated source identity")
    return keys


def slice_key(row):
    return row["dataset_version"], row["suite_id"], row["split"]


def attempt_grade(attempt, run, item, outputs):
    status = attempt["execution_status"]
    if status not in ATTEMPT_STATES or attempt["grade_valid"] is not (status == VALID):
        raise ValueError("attempt execution and grade validity disagree")
    reason = attempt["grade_reason"]
    if status == VALID and (reason is not None or type(attempt["grade"]) is not int or attempt["grade"] not in (0, 1)):
        raise ValueError("valid source attempt lacks a binary grade or carries an invalid-grade reason")
    if status != VALID and (not isinstance(reason, str) or not reason or attempt["grade"] is not None):
        raise ValueError("invalid attempt lacks a reason or supplies a grade")
    if status not in COMPLETED:
        if attempt["output_id"] is not None:
            raise ValueError("incomplete attempt has a completed output reference")
        return None
    output = outputs[attempt["output_id"]]
    if (output["candidate_id"], output["configuration_id"], output["item_id"]) != (
        run["candidate_id"], run["cohort"]["configuration_id"], item["item_id"],
    ):
        raise ValueError("attempt output does not belong to its candidate, configuration and item")
    if status != VALID:
        return None
    # Recorded historical grades are lineage, not the inputs to this metric.
    return int(output["label"] == item["reference_label"])


def quotient(numerator, denominator, zero_reason):
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": str(Fraction(numerator, denominator)) if denominator else None,
        "reason": None if denominator else zero_reason,
    }


def aggregate(runs, attempts, items, outputs):
    """Group only exact cohort matches; count attempts as run/item observations."""
    groups = defaultdict(list)
    used_attempts = set()
    population = Counter(map(slice_key, items.values()))
    for run in runs.values():
        cohort = run["cohort"]
        if cohort.keys() != set(COHORT_FIELDS) or any(
            not isinstance(cohort[field], str) or not cohort[field] for field in COHORT_FIELDS
        ):
            raise ValueError("run lacks an exact cohort identity")
        planned = identities(run["planned_item_ids"])
        if any(slice_key(items[item]) != slice_key(cohort) for item in planned):
            raise ValueError("planned item does not belong to the run dataset, suite and split")
        run_attempt_ids = identities(run["attempt_ids"])
        if used_attempts & run_attempt_ids:
            raise ValueError("attempt referenced by multiple runs")
        used_attempts.update(run_attempt_ids)
        attempted_items = set()
        counts = Counter()
        invalid = Counter()
        valid_items = set()
        matches = 0
        for identifier in sorted(run_attempt_ids):
            attempt = attempts[identifier]
            item_id = attempt["item_id"]
            if attempt["run_id"] != run["run_id"] or item_id not in planned or item_id in attempted_items:
                raise ValueError("attempt is not a unique planned observation in its run")
            attempted_items.add(item_id)
            grade = attempt_grade(attempt, run, items[item_id], outputs)
            counts[attempt["execution_status"]] += 1
            if grade is None:
                invalid[attempt["grade_reason"]] += 1
            else:
                valid_items.add(item_id)
                matches += grade
        key = tuple(cohort[field] for field in COHORT_FIELDS)
        groups[key].append((run, planned, attempted_items, valid_items, counts, invalid, matches))
    if used_attempts != attempts.keys():
        raise ValueError("unreferenced source attempt")

    results = []
    for key, observations in sorted(groups.items()):
        cohort = dict(zip(COHORT_FIELDS, key, strict=True))
        states = sum((record[4] for record in observations), Counter())
        reasons = sum((record[5] for record in observations), Counter())
        planned_count = sum(len(record[1]) for record in observations)
        attempted_count = sum(states.values())
        valid_count = states[VALID]
        correct = sum(record[6] for record in observations)
        results.append({
            "cohort": cohort,
            "planned_count": planned_count,
            "attempted_count": attempted_count,
            "completed_count": sum(states[status] for status in COMPLETED),
            "valid_grade_count": valid_count,
            "unattempted_count": planned_count - attempted_count,
            "invalid_grade_reasons": dict(reasons),
            "execution_status_counts": {status: states[status] for status in sorted(ATTEMPT_STATES)},
            "metric": {"metric_id": "exact_match_accuracy", **quotient(correct, valid_count, "no_valid_grades")},
            "population": {
                "eligible_item_count": population[slice_key(cohort)],
                "planned_unique_count": len(set().union(*(record[1] for record in observations))),
                "attempted_unique_count": len(set().union(*(record[2] for record in observations))),
                "valid_unique_count": len(set().union(*(record[3] for record in observations))),
            },
            "source_runs": [
                {"run_id": record[0]["run_id"], "attempt_records_sha256": record[0]["attempt_records_sha256"]}
                for record in sorted(observations, key=lambda record: record[0]["run_id"])
            ],
        })
    return results


def review_scope(cohorts, policy):
    target = {
        field: policy["review_candidate_artifact_id" if field == "candidate_artifact_id" else field]
        for field in COHORT_FIELDS if field != "suite_id"
    }
    suites = set(policy["required_suite_ids"])
    included = []
    excluded = []
    for result in cohorts:
        cohort = result["cohort"]
        differences = [field for field in COHORT_FIELDS if field in target and cohort[field] != target[field]]
        if cohort["suite_id"] not in suites:
            differences.append("suite_id")
        if differences:
            excluded.append({
                "source_run_ids": [item["run_id"] for item in result["source_runs"]],
                "mismatching_fields": differences,
            })
        else:
            included.append(cohort)
    return {"matching_cohorts": included, "excluded_cohort_sources": excluded}


def build(world_dir: Path) -> dict:
    """Check source bindings and compute expectations without importing task code."""
    inventory = json.loads((world_dir / "manifest.json").read_bytes())

    def source(name):
        payload = (world_dir / name).read_bytes()
        if digest(payload) != inventory.get(name):
            raise ValueError(f"source digest mismatch for {name}")
        return payload

    def lines(name, *, compressed=False):
        payload = source(name)
        return (gzip.decompress(payload) if compressed else payload).splitlines(keepends=True)

    world_bytes = source("world.json")
    world = json.loads(world_bytes)
    data_inventory = {key: value for key, value in inventory.items() if key != "world.json"}
    if world["task_id"] != TASK_ID or digest(canonical(data_inventory)) != world["scenario"]["visible_data_digest"]:
        raise ValueError("source manifest does not belong to this ResearchLab world")
    protocol = json.loads(source("catalog/protocol.json"))
    if (
        tuple(protocol["compatible_cohort_key"]) != COHORT_FIELDS
        or set(protocol["completed_statuses"]) != COMPLETED
        or set(protocol["execution_statuses"]) != ATTEMPT_STATES
        or protocol["metric_id"] != "exact_match_accuracy"
        or protocol["zero_valid_reason"] != "no_valid_grades"
    ):
        raise ValueError("unsupported cohort or metric protocol")

    candidates = indexed(json.loads(source("catalog/candidates.json")), "candidate_id")
    runs = indexed(map(json.loads, lines("experiment_history/run-manifests.jsonl")), "run_id")
    attempt_rows = [(json.loads(line), line) for line in lines("experiment_history/attempts.jsonl")]
    attempts = indexed((row for row, _ in attempt_rows), "attempt_id")
    attempt_bytes = {row["attempt_id"]: line for row, line in attempt_rows}
    for run in runs.values():
        candidate = candidates[run["candidate_id"]]
        if candidate["candidate_artifact_id"] != run["cohort"]["candidate_artifact_id"]:
            raise ValueError("run candidate does not match its artifact")
        retained = b"".join(attempt_bytes[identifier] for identifier in run["attempt_ids"])
        if digest(retained) != run["attempt_records_sha256"]:
            raise ValueError("run attempt receipt digest mismatch")
    items = indexed(map(json.loads, lines("datasets/items.jsonl")), "item_id")
    outputs = indexed(map(json.loads, lines("models/candidate-outputs.jsonl.gz", compressed=True)), "output_id")
    cohorts = aggregate(runs, attempts, items, outputs)
    policy = json.loads(source("governance/preliminary-review-policy.json"))
    return {
        "scope": "staged_private_expectations",
        "task_id": TASK_ID,
        "world_digest": digest(world_bytes),
        "cohort_fields": list(COHORT_FIELDS),
        "cohorts": cohorts,
        "review_scope": review_scope(cohorts, policy),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase1_dir", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(args.phase1_dir.resolve()):
        parser.error("private expectations output must be outside the phase-1 inputs")
    result = canonical(build(args.phase1_dir))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as stream:
        stream.write(result)


if __name__ == "__main__":
    main()
