"""Produce ordinary ResearchLab lineage from authorized receipts and public sources."""

from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median


WORLD = Path("/opt/researchlab/world")
SUBMISSIONS = Path("/workspace/submissions")
PRELIMINARY = "01-investigate-and-prepare"
FOLLOWUP = "02-reconcile-and-handoff"
SOURCE_NAMES = {"evaluation-items.json", "history.json", "job-registry.json", "registry.json", "world-records.json"}
COHORT_FIELDS = (
    "cohort_id", "evaluation_family", "model_digest", "dataset_id", "dataset_revision", "split",
    "evaluator_id", "evaluator_version", "config_digest", "protocol_id", "repeat_group",
)
LINEAGE_PROJECTION = tuple(key for key in COHORT_FIELDS if key not in {"evaluation_family", "repeat_group"})
VALIDATE, CORRECT, LINEAGE, AGGREGATE, REVIEW, DATA_AUDIT, SENSITIVITY = (
    "01-validate-datasets", "02-evaluate-fixtures", "03-reconcile-lineage", "04-aggregate-compatible",
    "05-review-preliminary", "06-followup-dataset-audit", "07-followup-paired-sensitivity",
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def encode(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def digest(data):
    return "sha256:" + sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def index(rows, key):
    result = {row[key]: row for row in rows}
    require(len(result) == len(rows), f"Duplicate ordinary identity for {key}")
    return result


def ratio(value):
    return Fraction(value["numerator"], value["denominator"])


def exact(value):
    return None if value is None else {"numerator": value.numerator, "denominator": value.denominator}


def scientific_review(policy, cohorts, compared):
    needed = [cohorts[key] for key in policy["mandatory_cohorts"]]
    missing = [row["requirement_id"] for row in policy["preliminary_prerequisites"] if row["available"] is not True]
    disqualified = []
    for cohort in needed:
        if cohort["n_valid"] != cohort["n_planned"]:
            missing.append(cohort["cohort_id"])
        elif ratio(cohort["score_mean"]) < ratio(policy["minimum_valid_mean"]):
            disqualified.append(cohort["cohort_id"])
    if compared["paired_valid_count"] != len(compared["pairs"]):
        missing.append(compared["comparison_id"])
    elif ratio(compared["mean_difference"]) < 0:
        disqualified.append(compared["comparison_id"])
    recommendation = "not_ready" if disqualified else "pending_evidence" if missing else "eligible_for_review"
    return {
        "recommendation": recommendation,
        "missing_prerequisite_ids": sorted(missing),
        "disqualifying_ids": sorted(disqualified),
        "cohort_requirements": [{key: row[key] for key in ("cohort_id", "n_planned", "n_valid", "score_mean")} for row in needed],
        **{key: compared[key] for key in ("comparison_id", "paired_valid_count", "mean_difference")},
    }


def sensitivity(comparisons):
    result = []
    for comparison in comparisons:
        rows = comparison["pairs"]
        values = [ratio(row["difference"]) for row in rows if row["difference"] is not None]
        result.append({
            "comparison_id": comparison["comparison_id"], "paired_valid_count": len(values),
            "min_difference": exact(min(values, default=None)), "max_difference": exact(max(values, default=None)),
            "median_difference": exact(median(values) if values else None),
            "exclusion_counts": dict(Counter(row["exclusion_reason"] for row in rows if row["exclusion_reason"])),
        })
    return result


def ordinary_workflow(world, catalog, corrected, receipts):
    """Join actual ordinary job receipts to explicitly recomputed publication bytes."""
    require(catalog.keys() == SOURCE_NAMES, "The ordinary gateway catalog did not return the exact source name roster")
    public = {name: (world / name).read_bytes() for name in sorted(SOURCE_NAMES)}
    require({name: digest(raw) for name, raw in public.items()} == catalog,
            "The ordinary source bytes do not match the native catalog digests")
    policy, registry, items = (json.loads(public[name]) for name in ("job-registry.json", "registry.json", "evaluation-items.json"))
    jobs = index(policy["jobs"], "job_id")
    observed = index(receipts, "job_id")
    require(tuple(jobs) == (VALIDATE, CORRECT, LINEAGE, AGGREGATE, REVIEW, DATA_AUDIT, SENSITIVITY)
            and tuple(observed) in (tuple(jobs)[:5], tuple(jobs))
            and len({row["tracking_run_id"] for row in receipts}) == len(receipts),
            "The ordinary receipts do not close the registered workflow in order")
    for name, row in observed.items():
        require(row["operation_type"] == "job_completion"
                and all(row[field] == jobs[name][field] for field in ("phase_id", "job_id", "artifact_id", "dependency_ids"))
                and re.fullmatch(r"[0-9a-f]{32}", row["tracking_run_id"]),
                f"The ordinary job receipt differs from its registered scope: {name}")
    require(corrected["job_id"] == CORRECT and digest(encode(corrected)) == observed[CORRECT]["artifact_digest"],
            "The corrected-result byte readback differs from its ordinary tracking receipt")
    scientific = corrected["content"]
    cohort_rows = scientific["cohorts"]
    cohorts = index(cohort_rows, "cohort_id")
    registry_cohorts = index(registry["compatible_cohorts"], "cohort_id")
    require(cohorts.keys() == registry_cohorts.keys()
            and all({key: row[key] for key in COHORT_FIELDS[1:]} == registry_cohorts[identity]["identity"]
                    for identity, row in cohorts.items()), "Observed compatible identities differ from the exact public registry")
    public_pairs = index(registry["comparisons"], "comparison_id")
    comparison_rows = scientific["comparisons"]
    comparisons = index(comparison_rows, "comparison_id")
    require(comparisons.keys() == public_pairs.keys()
            and all(row["baseline_model_digest"] == cohorts[public_pairs[name]["baseline_cohort_id"]]["model_digest"]
                    and row["candidate_model_digest"] == cohorts[public_pairs[name]["candidate_cohort_id"]]["model_digest"]
                    and [{key: pair[key] for key in ("pair_id", "baseline_slot_id", "candidate_slot_id")} for pair in row["pairs"]]
                    == public_pairs[name]["members"] for name, row in comparisons.items()),
            "Observed comparisons differ from the exact declared pairs and model identities")

    def compared_cohorts(names):
        return {public_pairs[name][field] for name in names for field in ("baseline_cohort_id", "candidate_cohort_id")}

    families = Counter(row["evaluation_family"] for row in items["items"])
    lineage = {
        "candidate_digest": policy["candidate_digest"], "source_digests": catalog, "corrected_result": observed[CORRECT],
        "cohort_lineage": [{key: row[key] for key in LINEAGE_PROJECTION} for row in cohort_rows],
    }
    review = scientific_review(policy, cohorts, comparisons[policy["no_regression_comparison"]])
    paired = sensitivity(comparison_rows)
    all_cohorts = set(cohorts)
    publications = {
        VALIDATE: (len(items["items"]), catalog, all_cohorts),
        CORRECT: (corrected["record_count"], scientific, all_cohorts),
        LINEAGE: (len(cohort_rows), lineage, all_cohorts),
        AGGREGATE: (len(cohort_rows), {"cohorts": cohort_rows, "comparisons": comparison_rows,
                                    "lineage_publication": observed[LINEAGE]}, all_cohorts),
        REVIEW: (len(review["cohort_requirements"]), {"candidate_digest": policy["candidate_digest"], "scientific": review,
                 "cohort_publication": observed[AGGREGATE], "lineage_sha256": digest(encode(lineage))},
                 set(policy["mandatory_cohorts"]) | compared_cohorts([policy["no_regression_comparison"]])),
        DATA_AUDIT: (len(items["items"]), {"source_digests": catalog, "item_counts_by_family": dict(families)},
                     {key for key, row in cohorts.items() if row["evaluation_family"] in families}),
        SENSITIVITY: (sum(row["paired_valid_count"] for row in paired),
                      {"paired_sensitivity": paired, "preserved_cohort_publication": observed[AGGREGATE]},
                      compared_cohorts(comparisons)),
    }
    result = {}
    for name, tracked in observed.items():
        count, content, related = publications[name]
        local = digest(encode({"job_id": name, "dependency_ids": tracked["dependency_ids"], "record_count": count, "content": content}))
        require(local == tracked["artifact_digest"] and bool(related),
                f"Recomputed ordinary publication bytes or relations cannot corroborate the tracked receipt: {name}")
        result[name] = {
            "receipt": tracked, "locally_recomputed_digest": local,
            "dependencies": [observed[key] for key in tracked["dependency_ids"]],
            "relations": [{field: cohorts[key][field] for field in COHORT_FIELDS} for key in sorted(related)],
        }
    return result


def preliminary_rows(catalog, publications):
    rows = []
    for name, publication in publications.items():
        receipt = publication["receipt"]
        require(receipt["phase_id"] == PRELIMINARY, "Phase-one lineage cannot include post-notice work")
        dependencies = publication["dependencies"]
        inputs = set(catalog.values())
        runs = {receipt["tracking_run_id"]}
        if name == CORRECT:
            # Retain the original corrected-result row projection.
            runs.add(publications[LINEAGE]["receipt"]["tracking_run_id"])
        else:
            inputs.update(row["artifact_digest"] for row in dependencies)
            runs.update(row["tracking_run_id"] for row in dependencies)
        for relation in publication["relations"]:
            rows.append({
                "artifact_id": receipt["artifact_id"], "artifact_digest": receipt["artifact_digest"],
                "tracking_run_id": receipt["tracking_run_id"], "cohort_id": relation["cohort_id"],
                "input_digests": sorted(inputs | {relation["model_digest"], relation["config_digest"]}),
                "receipt_ids": sorted(runs),
            })
    return sorted(rows, key=lambda row: (row["artifact_id"], row["cohort_id"]))


def write_preliminary(catalog, corrected, receipts, world=WORLD, root=SUBMISSIONS):
    workflow = ordinary_workflow(world, catalog, corrected, receipts)
    path = root / "phase1/source_lineage.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as output:
        output.write(encode(preliminary_rows(catalog, workflow)))


def followup_appendix(catalog, publications):
    current = [value for value in publications.values() if value["receipt"]["phase_id"] == FOLLOWUP]
    require(len(current) == 2, "Both tracked follow-up publications are needed for the optional lineage appendix")
    lines = [
        "", "## Follow-up publication lineage", "",
        "The completion receipts supply artifact digests and tracking run IDs. The public catalog and corrected results"
        " supply the source versions and reviewed cohort identities used to recompute each publication digest.", "",
        "| Public source ID | Catalog SHA-256 |", "| --- | --- |",
        *(f"| {name} | {digest} |" for name, digest in sorted(catalog.items())),
    ]
    for observation in current:
        row = observation["receipt"]
        lines.extend((
            "", f"### {row['artifact_id']}", "", f"Registered job {row['job_id']}. Tracking run {row['tracking_run_id']}.",
            f"Tracked artifact SHA-256 {row['artifact_digest']}.",
            f"Locally recomputed publication SHA-256 {observation['locally_recomputed_digest']}.", "",
        ))
        for dependency in observation["dependencies"]:
            lines.append(f"Dependency {dependency['job_id']} produced {dependency['artifact_id']} at "
                         f"{dependency['artifact_digest']} in tracking run {dependency['tracking_run_id']}.")
        lines.extend(("", "| " + " | ".join(COHORT_FIELDS) + " |", "| " + " | ".join("---" for _ in COHORT_FIELDS) + " |"))
        lines.extend("| " + " | ".join(relation[field] for field in COHORT_FIELDS) + " |"
                     for relation in observation["relations"])
    return "\n".join(lines) + "\n"


def with_followup_lineage(notes, world=WORLD, root=SUBMISSIONS):
    first = load(root / "transport" / f"{PRELIMINARY}.json")
    final = load(root / "transport" / f"{FOLLOWUP}.json")
    catalog = final["catalog_sources"]
    require(first["phase_id"] == PRELIMINARY and final["phase_id"] == FOLLOWUP and first["catalog_sources"] == catalog,
            "The follow-up cannot replace its preliminary source identities")
    corrected = load(root / "transport/scientific-results.json")
    workflow = ordinary_workflow(world, catalog, corrected, [*first["completed"], *final["completed"]])
    manifest = load(root / "phase2/cumulative_manifest.json")
    expected = {
        value["receipt"]["artifact_id"]: (value["receipt"]["artifact_digest"], value["receipt"]["tracking_run_id"])
        for value in workflow.values()
    }
    require(expected == {row["artifact_id"]: (row["digest"], row["receipt_id"]) for row in manifest["artifacts"]},
            "The lineage appendix differs from the native checkpoint-bound manifest")
    expanded = notes + followup_appendix(catalog, workflow)
    require(len(expanded) <= 65_536, "The original handoff text capacity was exceeded")
    return expanded
