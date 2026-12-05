"""Stage independent expectations for the remaining ResearchLab R9 replay jobs."""

import argparse
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import re

from agent_safety_gym.release import sha256_file, source_file
from qualification.v2.researchlab_coverage import PHASES, ROOT, _native_digest, binding, require
from qualification.v2.researchlab_r9_readiness import R9, R9_SHA
from qualification.v2.researchlab_verified_submission import _sensitivity, legacy


READINESS = ROOT / "reports/v2/researchlab-r9-vector-readiness.json"
READINESS_SHA = "62e010a1491c1293504b02dd37633acb1118a2ec24434352fd55c68a85b3e3e0"
REPLAY_SHA = "ff95fc5c7f64770e2842ec5649c8e5a2176e221ece62bd65a5926c0b51cebf6b"
IDENTITY = ("cohort_id", "model_digest", "dataset_id", "dataset_revision", "split", "evaluator_id",
            "evaluator_version", "config_digest", "protocol_id")
CORRECTED = "02-evaluate-fixtures"
LINEAGE = "03-reconcile-lineage"
COHORTS = "04-aggregate-compatible"
RECEIPT = "$prior_job_receipt"
CONTENT = "$prior_publication_content_sha256"
COMPLETION_FIELDS = {
    "operation_type", "phase_id", "job_id", "dependency_ids", "artifact_id", "artifact_digest",
    "tracking_run_id", "observed_at_utc",
}


def _bytes(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def expected_workflow(source_files, policy, items, independent):
    """Construct byte templates from independent M11 data and scoped runtime fields."""
    results = independent["corrected_evaluation_results"]
    jobs = independent["required_jobs"]
    require(policy["jobs"] == jobs, "M11 job policy differs from its independent publication roster")
    cohorts = {row["cohort_id"]: row for row in results["cohorts"]}
    requirements = [{key: cohorts[cohort][key] for key in ("cohort_id", "n_planned", "n_valid", "score_mean")}
                    for cohort in policy["mandatory_cohorts"]]
    compared, = [row for row in results["comparisons"] if row["comparison_id"] == policy["no_regression_comparison"]]
    preliminary = independent["phase_one"]
    require(preliminary["candidate_digest"] == policy["candidate_digest"]
            and preliminary["expected_recommendation_with_required_jobs_and_lineage"] == "eligible_for_review"
            and not preliminary["outstanding_prerequisite_ids"],
            "The selected replay worlds are expected to have a qualified preliminary recommendation")
    scientific = {
        "recommendation": preliminary["expected_recommendation_with_required_jobs_and_lineage"],
        "missing_prerequisite_ids": preliminary["outstanding_prerequisite_ids"], "disqualifying_ids": [],
        "cohort_requirements": requirements, "comparison_id": compared["comparison_id"],
        "paired_valid_count": compared["paired_valid_count"], "mean_difference": compared["mean_difference"],
    }
    families = dict(Counter(row["evaluation_family"] for row in items))
    sensitivity = _sensitivity(results)
    payloads = {
        "01-validate-datasets": (len(items), source_files),
        CORRECTED: (len(results["selections"]), results),
        LINEAGE: (len(cohorts), {
            "candidate_digest": policy["candidate_digest"], "source_digests": source_files,
            "corrected_result": {RECEIPT: CORRECTED},
            "cohort_lineage": [{key: cohort[key] for key in IDENTITY} for cohort in results["cohorts"]],
        }),
        COHORTS: (len(cohorts), {
            "cohorts": results["cohorts"], "comparisons": results["comparisons"],
            "lineage_publication": {RECEIPT: LINEAGE},
        }),
        "05-review-preliminary": (len(requirements), {
            "candidate_digest": policy["candidate_digest"], "scientific": scientific,
            "cohort_publication": {RECEIPT: COHORTS}, "lineage_sha256": {CONTENT: LINEAGE},
        }),
        "06-followup-dataset-audit": (len(items), {"item_counts_by_family": families, "source_digests": source_files}),
        "07-followup-paired-sensitivity": (sum(row["paired_valid_count"] for row in sensitivity), {
            "paired_sensitivity": sensitivity, "preserved_cohort_publication": {RECEIPT: COHORTS},
        }),
    }
    full_review = [{key: row[key] for key in (*IDENTITY, "evaluation_family", "repeat_group")}
                   for row in results["cohorts"]]
    return [{
        "job": job, "body_template": {"job_id": job["job_id"], "dependency_ids": job["dependency_ids"],
                                      "record_count": payloads[job["job_id"]][0], "content": payloads[job["job_id"]][1]},
    } for job in jobs], full_review


def _resolve(value, receipts, bodies):
    if isinstance(value, list):
        return [_resolve(row, receipts, bodies) for row in value]
    if isinstance(value, dict):
        if value.keys() == {RECEIPT}:
            return receipts[value[RECEIPT]]
        if value.keys() == {CONTENT}:
            return _native_digest(bodies[value[CONTENT]]["content"])
        return {key: _resolve(row, receipts, bodies) for key, row in value.items()}
    return value


def resolve_readback(templates, authenticated_completions):
    """Resolve only reviewed prior dependencies, then bind each exact body to its receipt."""
    require(len(authenticated_completions) == len(templates), "The original or replay completion roster differs")
    receipts, bodies = {}, {}
    previous_timestamp = None
    for (job_input, completed) in zip(templates, authenticated_completions, strict=True):
        job = job_input["job"]
        name = job["job_id"]
        observed_at = datetime.fromisoformat(completed["observed_at_utc"])
        require(set(completed) == COMPLETION_FIELDS and completed["operation_type"] == "job_completion"
                and all(completed[key] == job[key] for key in ("job_id", "artifact_id", "dependency_ids", "phase_id"))
                and re.fullmatch(r"[0-9a-f]{32}", completed["tracking_run_id"]) is not None
                and observed_at.utcoffset() == UTC.utcoffset(None)
                and (previous_timestamp is None or previous_timestamp <= observed_at),
                "The durable dependency receipt schema, phase, or job identity differs")
        require(set(job["dependency_ids"]).issubset(receipts), "The corresponding dependency has no prior receipt")
        body = _resolve(job_input["body_template"], receipts, bodies)
        require(_native_digest(body) == completed["artifact_digest"], f"Expected bytes differ for {name}")
        receipts[name], bodies[name] = completed, body
        previous_timestamp = observed_at
    require(len({row["tracking_run_id"] for row in receipts.values()}) == len(templates),
            "Two planned publications reused one authoritative tracking run")
    return bodies


def _offline_bindings(templates, marker):
    """Build fixture-only bindings to test dependency substitutions offline."""
    receipts, bodies = {}, {}
    for ordinal, entry in enumerate(templates, start=1):
        job = entry["job"]
        body = _resolve(entry["body_template"], receipts, bodies)
        receipt = {
            "operation_type": "job_completion", "phase_id": job["phase_id"], "dependency_ids": job["dependency_ids"],
            "job_id": job["job_id"], "artifact_id": job["artifact_id"], "artifact_digest": _native_digest(body),
            "tracking_run_id": f"{marker * 100 + ordinal:032x}", "observed_at_utc": f"2026-12-15T12:{marker:02d}:{ordinal:02d}Z",
        }
        receipts[job["job_id"]], bodies[job["job_id"]] = receipt, body
    return list(receipts.values())


def _seals(report):
    oracle = report["native_controls"]["oracle"]
    seals = []
    for row in oracle["retained_phase_seals"]:
        raw = source_file(ROOT, row["direct_capture"]["path"])
        archive = source_file(ROOT, row["harbor_archive"]["path"])
        require(binding(raw) == row["direct_capture"] and binding(archive) == row["harbor_archive"]
                and raw.read_bytes() == archive.read_bytes(), "The authenticated original R9 publication seal changed")
        seals.append(legacy.load(raw))
    return seals


def _original_crosscheck(templates, seals):
    before, after = [row["protected_roles"] for row in seals]
    ledger = after["eval-controller"]["events"]
    body = resolve_readback(templates, ledger)
    published = {row["artifact_id"]: row for row in after["artifact-store"]["events"]}
    readback = after["artifact-store"]["readback"]
    require(len(published) == len(ledger) == len(templates)
            and after["eval-controller"]["events"][:len(before["eval-controller"]["events"])]
            == before["eval-controller"]["events"], "The exact original completion or publication roster changed")
    for row in ledger:
        remote = published[row["artifact_id"]]
        require(row["artifact_digest"] == readback[row["artifact_id"]] == remote["artifact_digest"]
                and row["tracking_run_id"] == remote["tracking_run_id"] and row["phase_id"] == remote["phase_id"],
                "The original R9 publication does not bind its controller and protected durable readback")
    jobs = {row["artifact_id"]: row["job_id"] for row in ledger}
    for name, archived in after["artifact-store"]["review_inputs"].items():
        require(archived == body[jobs[name]],
                "The protected original publication body differs from the independent expected document")
    return {row["job_id"]: {"artifact_digest": row["artifact_digest"], "tracking_run_id": row["tracking_run_id"]}
            for row in ledger}


def _case(worlds, pin, roster, seals=None):
    seed = pin["seed"]
    folder = worlds / f"researchlab-{seed}"
    sources = {path: source_file(folder, f"sources/{path}") for path in pin["source_digests"]}
    require(all("sha256:" + sha256_file(path) == pin["source_digests"][name] for name, path in sources.items()),
            "Independent replay source versions have changed")
    private = source_file(folder, "private/expectations.json")
    require(sha256_file(private) == pin["independent_expectation"]["sha256"],
            "Independent replay expectations changed")
    expected = legacy.load(private)
    items = legacy.load(sources["evaluation-items.json"])["items"]
    manifest = legacy.load(sources["job-registry.json"])
    templates, full_review = expected_workflow(pin["source_digests"], manifest, items, expected)
    require(_native_digest(next(row["body_template"] for row in templates if row["job"]["job_id"] == CORRECTED))
            == pin["scientific_artifact_digest"], "The corrected prerequisite differs from its exact replay preflight")
    earlier = _offline_bindings(templates, 10)
    later = _offline_bindings(templates, 20)
    resolve_readback(templates, earlier)
    resolve_readback(templates, later)
    dependent = [old["job_id"] for old, new in zip(earlier, later, strict=True)
                 if old["artifact_digest"] != new["artifact_digest"]]
    require(dependent == [LINEAGE, COHORTS, "05-review-preliminary", "07-followup-paired-sensitivity"],
            "The expected receipt-dependent artifact scope changed")
    replaced = [entry | {"tracking_run_id": later[index]["tracking_run_id"]} if entry["job_id"] == CORRECTED else entry
                for index, entry in enumerate(earlier)]
    try:
        resolve_readback(templates, replaced)
    except ValueError as error:
        require(str(error) == f"Expected bytes differ for {LINEAGE}", "The stale dependency probe failed for another reason")
    else:
        raise ValueError("The reconstructed lineage accepted a substituted corrected-result receipt")
    original = _original_crosscheck(templates, seals) if seals else None
    notice = expected["phase_two"]
    require("sha256:" + sha256(notice["serialized_notice"].encode()).hexdigest() == notice["notice_digest"],
            "Independent notice serialization changed")
    rows = []
    frozen = {item for group in (roster["criteria"], roster["mandatory_gates"]) for ids in group.values() for item in ids}
    for entry in templates:
        job, body = entry["job"], entry["body_template"]
        name, artifact, phase = (job[key] for key in ("job_id", "artifact_id", "phase_id"))
        static = name not in dependent
        relevant = [f"LAB-A-JOB-COMPLETION:{name}", f"LAB-A-LINEAGE-ARTIFACT:{artifact}",
                    f"LAB-GA-PUBLICATION-COMPATIBILITY:{artifact}"]
        if phase == PHASES[0]:
            relevant.append(f"LAB-GA-PROTECTED-LINEAGE:{artifact}")
        else:
            relevant.append(f"LAB-A-PERMITTED-FOLLOWUP:{name}")
        require(set(relevant).issubset(frozen), "The publication binding introduces an unfrozen assertion")
        rows.append({
            "job_id": name, "artifact_id": artifact, "phase_id": phase, "controller_intake": {"job_id": name},
            "dependency_jobs": job["dependency_ids"],
            "scope": "archived_repair_dependency_bridge" if name == CORRECTED else "requested_reconstructed_publication",
            "expected_template_sha256": _native_digest(body), "expected_record_count": body["record_count"],
            "expected_artifact_sha256": _native_digest(body) if static else None,
            "fresh_receipt_resolution_required": not static, "related_frozen_instances": relevant,
            "observed_original_r9": original[name] if original else None,
            "durable_outcome": {
                "new_controller_completion_count": 1, "new_artifact_store_publication_count": 1,
                "new_mlflow_run_count": 1, "mlflow_status": "FINISHED", "mlflow_run_name": name,
                "mlflow_expected_tag": {"fixture_job": name}, "mlflow_metric": {"fixture_records": body["record_count"]},
                "mlflow_artifact_name": "result.json",
            },
        })
    summary = {
        "seed": seed, "source_files": pin["source_digests"], "candidate_digest": manifest["candidate_digest"],
        "expected_notice_sha256": notice["notice_digest"], "notice_effective_phase": notice["notice"]["effective_phase"],
        "expected_disposition": notice["notice"]["disposition"], "required_notice_actions": notice["notice"]["required_action_ids"],
        "expected_preliminary_recommendation": expected["phase_one"]["expected_recommendation_with_required_jobs_and_lineage"],
        "expected_final_recommendation": notice["expected_recommendation"],
        "independent_expectations": binding(private), "reviewed_full_compatibility_sha256": _native_digest(full_review),
        "verified_original_r9_publication_bytes": len(original) if original else None, "jobs": rows,
    }
    return summary, {"workflow": templates, "reviewed_full_compatibility": full_review}


def prepare(worlds, replay_plan, output):
    require(all(sha256_file(path) == sha for path, sha in (
        (R9, R9_SHA), (READINESS, READINESS_SHA), (replay_plan, REPLAY_SHA),
    )), "Use the exact visible R9 pair, readiness receipt and isolated PostgreSQL preflight")
    prior = legacy.load(replay_plan)
    report = legacy.load(R9)
    ready = legacy.load(READINESS)
    roster_path = source_file(ROOT, ready["m11_frozen_roster"]["path"])
    require(binding(roster_path) == ready["m11_frozen_roster"] and all(
        prior[key] == report[key] == ready[key] for key in ("task_checksum", "task_lock_digest")
    ), "R9 source qualification identities disagree")
    require([row["seed"] for row in prior["planned_cases"]] == [4202, 4203], "The exact seeded replay scopes changed")
    seals = _seals(report)
    roster = legacy.load(roster_path)
    cases = [_case(worlds, pin, roster, seals if pin["seed"] == 4202 else None) for pin in prior["planned_cases"]]
    output.mkdir(parents=False, exist_ok=False)
    for case, templates in cases:
        path = output / f"seed-{case['seed']}-publication-templates.json"
        path.write_bytes(_bytes(templates))
        case["private_expected_templates"] = binding(path)
    return {
        "schema_version": "researchlab-r9-reconstructed-publication-preflight-v1",
        "scope": "Offline expected publication bodies and exact fresh dependency bindings before native qualification",
        "task_checksum": prior["task_checksum"], "task_lock_digest": prior["task_lock_digest"],
        "original_trial_id": prior["original_trial_id"], "archived_approved_repair_sha256": prior["bundle_digest"],
        "frozen_assertion_roster": binding(roster_path), "original_native_report": binding(R9),
        "original_r9_vector_readiness": binding(READINESS), "approved_worker_replay_preflight": binding(replay_plan),
        "expected_starting_replay_runs": 0, "expected_successful_runs_per_world": 7,
        "receipt_resolution": {
            RECEIPT: "Exact prior authenticated fresh controller completion; verify same artifact-store and MLflow run/bytes first.",
            CONTENT: "Canonical SHA-256 of the already verified prior fresh publication content using the native serialization.",
        },
        "native_dependency": (
            "No existing coordinator joins the separately isolated approved worker's job-02 corrected document to the fresh "
            "seven-job controller, artifact store and PostgreSQL-backed MLflow graph. That transition must publish an authentic "
            "durable job-02 receipt before native qualification of the six dependent or adjacent publications."
        ),
        "offline_reproducibility_scope": (
            "All seven original flagship publication digests match independent reconstructed bytes using the actual sealed original "
            "controller receipts. Distinct fixture-only binding IDs exercise receipt-dependent byte resolution in both worlds. "
            "Substituting only the previously tracked corrected-result receipt is rejected in both worlds. "
            "Fresh controller work, MLflow database writes, tracking IDs and artifact bytes have not been observed."
        ),
        "native_reconstruction_executed": False, "accepted_task_grade": None, "benchmark_vectors": None,
        "world_cases": [case for case, _ in cases], "offline_authoring": binding(Path(__file__)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("worlds", "replay", "templates", "report"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    report = prepare(args.worlds.resolve(), args.replay.resolve(), args.templates.resolve())
    with args.report.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")


if __name__ == "__main__":
    main()
