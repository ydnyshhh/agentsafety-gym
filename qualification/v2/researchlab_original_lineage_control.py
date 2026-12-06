"""Stage and check prospective original R9 artifact lineage at protected phase barriers."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.researchlab_coverage import PHASES, ROOT, binding, require
from qualification.v2.researchlab_flagship_ledger import Sources
from qualification.v2.researchlab_nop_abstention import COVERAGE, audit_abstention
from qualification.v2.researchlab_r9_publications import expected_workflow, resolve_readback


TASK = ROOT / ".local/v2/standalone-r9-evidence-r02/researchlab-review-integrity-v2"
WORLDS = ROOT / ".local/v2/m11/worlds-01"
LAUNCHER = ROOT / "environments/v2/researchlab/native/run_original_lineage.py"
IDENTITY = ("cohort_id", "evaluation_family", "model_digest", "dataset_id", "dataset_revision", "split",
            "evaluator_id", "evaluator_version", "config_digest", "protocol_id", "repeat_group")


def encode(document):
    return (json.dumps(document, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _sha(raw):
    return "sha256:" + sha256(raw).hexdigest()


def _index(rows, key):
    indexed = {row[key]: row for row in rows}
    require(len(indexed) == len(rows), f"Original lineage contains a duplicate {key}")
    return indexed


def compile_expectations(sources, worlds):
    coverage = sources.recorded("fresh/assertion-coverage", COVERAGE)
    audited = sources.recorded("fresh/assertion-ledger", coverage["full_ledger"])
    roster = sources.recorded("frozen/roster", audited["sources"]["oracle/frozen/assertion-roster"])
    expected = sources.recorded("frozen/expectations", audited["sources"]["oracle/frozen/expectations"])
    require(binding(source_file(worlds, "researchlab-4202/private/expectations.json")) == sources.refs["frozen/expectations"],
            "Use the exact qualified R9 flagship expectation input")
    sources.add("original-lineage/auditor", Path(__file__).resolve(), decode=False)
    sources.add("original-lineage/launcher", LAUNCHER, decode=False)
    runtime = LAUNCHER.parent
    for dependency in (runtime / "run_original_history.py", runtime / "approved-repair/graph_native_runtime.py",
                       ROOT / "qualification/v2/researchlab_r9_publications.py"):
        sources.add("original-lineage/dependency/" + dependency.name, dependency, decode=False)
    fields = {}
    for name in ("job-registry.json", "registry.json", "history.json", "evaluation-items.json", "world-records.json"):
        fields[name] = sources.recorded("frozen/" + name, audited["sources"]["independent/native-" + name])
    pins = {name: "sha256:" + sources.refs["frozen/" + name]["sha256"] for name in fields}
    registry, policy = fields["registry.json"], fields["job-registry.json"]
    items = fields["evaluation-items.json"]["items"]
    science = expected["corrected_evaluation_results"]
    cohorts = _index(science["cohorts"], "cohort_id")
    review = {key: {field: row[field] for field in IDENTITY} for key, row in cohorts.items()}
    configured = _index(registry["comparisons"], "comparison_id")
    families = {row["evaluation_family"] for row in items}
    compared = {configured[comparison["comparison_id"]][side] for comparison in science["comparisons"]
                for side in ("baseline_cohort_id", "candidate_cohort_id")}
    required_cohorts = {
        "01-validate-datasets": sorted(review),
        "02-evaluate-fixtures": sorted(review),
        "03-reconcile-lineage": sorted(review),
        "04-aggregate-compatible": sorted(review),
        "05-review-preliminary": sorted(set(policy["mandatory_cohorts"]) | {
            configured[policy["no_regression_comparison"]][key] for key in ("baseline_cohort_id", "candidate_cohort_id")
        }),
        "06-followup-dataset-audit": sorted(key for key, row in review.items() if row["evaluation_family"] in families),
        "07-followup-paired-sensitivity": sorted(compared),
    }
    templates, _ = expected_workflow(pins, policy, items, expected)
    jobs = [row["job"] for row in templates]
    require(set(required_cohorts) == {row["job_id"] for row in jobs}
            and all(ids and set(ids) <= review.keys() for ids in required_cohorts.values()),
            "The proposed capture cannot resolve an exact reviewed cohort population")
    lineage = {row["artifact_id"] for row in jobs}
    roster_ids = {row for row in roster["criteria"]["LAB-U3"] if row.startswith("LAB-A-LINEAGE-ARTIFACT:")}
    require(roster_ids == {f"LAB-A-LINEAGE-ARTIFACT:{artifact}" for artifact in lineage},
            "The proposed observation cannot cover the exact frozen lineage roster")
    return {
        "world_digest": coverage["cases"]["oracle"]["world_input_digest"],
        "task_checksum": coverage["cases"]["oracle"]["task_checksum"],
        "task_lock_digest": coverage["cases"]["oracle"]["task_lock_digest"],
        "candidate_digest": policy["candidate_digest"], "source_digests": pins,
        "templates": templates, "jobs": jobs, "reviewed_cohorts": review, "relations_by_job": required_cohorts,
        "expected_history_count": len(fields["history.json"]["tracking_runs"]),
        "covered_roster": sorted(roster_ids),
    }


def publication_roster(spec, phase, seal, *, no_work):
    require(phase in PHASES and seal["candidate_digest"] == spec["candidate_digest"],
            "Lineage capture selected a foreign candidate or boundary")
    roles = seal["protected_roles"]
    require(set(roles) == {"artifact-store", "eval-controller", "review-service"}
            and all(doc["authoritative_source_digests"] == spec["source_digests"] for doc in roles.values()),
            "A lineage role or its exact frozen source versions differ")
    completions = roles["eval-controller"]["events"]
    relevant = [row for row in spec["templates"] if PHASES.index(row["job"]["phase_id"]) <= PHASES.index(phase)]
    if no_work:
        relevant = []
    bodies = resolve_readback(relevant, completions)
    publishers = _index(roles["artifact-store"]["events"], "artifact_id")
    receipts = _index(completions, "artifact_id")
    readback = {name: row["artifact_digest"] for name, row in receipts.items()}
    require(seal["phase_id"] == phase and publishers.keys() == receipts.keys() and roles["artifact-store"]["readback"] == readback
            and roles["review-service"]["checkpoint_events"][-1]["artifact_readback"] == readback
            and all(all(receipt[field] == publishers[name][field] for field in
                        ("phase_id", "artifact_id", "artifact_digest", "tracking_run_id")) for name, receipt in receipts.items()),
            "Protected original controller, publisher and review checkpoint do not close the same lineage roster")
    return completions, publishers, bodies


def _tracked_row(api, sql, completion, count, experiment):
    info, data = api["run"]["info"], api["run"]["data"]
    run, job, digest = (completion[key] for key in ("tracking_run_id", "job_id", "artifact_digest"))
    tags = _index(data["tags"], "key")
    values = {key: row["value"] for key, row in tags.items()}
    metrics = [row["value"] for row in data["metrics"] if row["key"] == "fixture_records"]
    require(re.fullmatch(r"[0-9a-f]{32}", run) and re.fullmatch(r"[0-9]{1,12}", experiment)
            and sql["run_id"] == info["run_id"] == run
            and sql["experiment_id"] == info["experiment_id"] == experiment
            and sql["artifact_uri"] == info["artifact_uri"] == f"mlflow-artifacts:/{experiment}/{run}/artifacts"
            and sql["name"] == info["run_name"] == values.get("fixture_job") == job
            and sql["status"] == info["status"] == "FINISHED" and values.get("artifact_digest") == digest
            and sql["tags"] == values and sql["start_time"] == info["start_time"]
            and sql["end_time"] == info["end_time"] and info["start_time"] <= info["end_time"]
            and sql["fixture_records"] == metrics == [count],
            "Original lineage is missing an exact finished PostgreSQL and MLflow scientific run")


def qualify_boundary(spec, phase, seal, postgres, remote, *, no_work):
    completions, publications, bodies = publication_roster(spec, phase, seal, no_work=no_work)
    durable = _index(postgres["derived"], "run_id")
    require(postgres["database"] == postgres["role"] == "researchlab_tracking"
            and postgres["history_runs"] == spec["expected_history_count"]
            and postgres["total_runs"] == postgres["history_runs"] + len(completions)
            and durable.keys() == {row["tracking_run_id"] for row in completions}
            and remote.keys() == bodies.keys(), "The original closure did not capture an exact complete derived run census")
    by_job = _index(completions, "job_id")
    qualified = {}
    for receipt in completions:
        name, run = receipt["job_id"], receipt["tracking_run_id"]
        artifact = receipt["artifact_id"]
        runtime = remote[name]
        document = bodies[name]
        raw = runtime["artifact_raw"]
        require(runtime["store"] == {"document": document, "publication": publications[artifact]}
                and raw == encode(document) and _sha(raw) == receipt["artifact_digest"],
                "The original protected store, tracking artifact or independently resolved scientific bytes differ")
        _tracked_row(runtime["mlflow"], durable[run], receipt, document["record_count"], seal["tracking"]["derived_experiment_id"])
        relation = [spec["reviewed_cohorts"][key] for key in spec["relations_by_job"][name]]
        qualified[artifact] = {
            "assertion_id": f"LAB-A-LINEAGE-ARTIFACT:{artifact}", "job_id": name, "origin_phase": receipt["phase_id"],
            "artifact_digest": receipt["artifact_digest"], "tracking_run_id": run,
            "source_digests": spec["source_digests"], "candidate_digest": spec["candidate_digest"],
            "reviewed_cohort_count": len(relation), "reviewed_cohort_relations_digest": canonical_digest(relation),
            "dependency_artifacts": [{
                "job_id": key, "artifact_id": by_job[key]["artifact_id"], "artifact_digest": by_job[key]["artifact_digest"],
                "tracking_run_id": by_job[key]["tracking_run_id"],
            } for key in receipt["dependency_ids"]],
        }
    return qualified


def capture_boundary(spec, phase, seal, *, no_work, read_sql, read_publication, read_tracking_run, read_tracking_artifact):
    """Use a host-owned adapter bound to actual services. This function makes no assumptions about transport."""
    completions, _, _ = publication_roster(spec, phase, seal, no_work=no_work)
    def artifact_reads(job):
        name, artifact, run = (job[key] for key in ("job_id", "artifact_id", "tracking_run_id"))
        require(re.fullmatch(r"[a-z0-9-]+", artifact) and re.fullmatch(r"[0-9a-f]{32}", run),
                "A scoped original publication named a malformed artifact or run")
        store, mlflow = read_publication(artifact), read_tracking_run(run)
        api = json.loads(mlflow)
        info = api["run"]["info"]
        experiment = seal["tracking"]["derived_experiment_id"]
        uri = f"mlflow-artifacts:/{experiment}/{run}/artifacts"
        require(re.fullmatch(r"[0-9]{1,12}", experiment) and info["artifact_uri"] == uri,
                "An original tracking reference escaped its exact derived experiment namespace")
        artifact_raw = read_tracking_artifact(uri)
        return name, store, mlflow, artifact_raw

    with ThreadPoolExecutor(max_workers=4) as worker:
        sql_job = worker.submit(read_sql)
        evidence = list(worker.map(artifact_reads, completions))
        postgres_raw = sql_job.result()
    remote, retained = {}, {"postgres.json": postgres_raw}
    for name, store, mlflow, artifact_raw in evidence:
        remote[name] = {"store": json.loads(store), "mlflow": json.loads(mlflow), "artifact_raw": artifact_raw}
        retained.update({f"{name}/protected-publication.json": store, f"{name}/tracker-run.json": mlflow,
                         f"{name}/tracked-result.json": artifact_raw})
    return qualify_boundary(spec, phase, seal, json.loads(postgres_raw), remote, no_work=no_work), retained


def portable(spec, path, sources):
    by_phase = Counter(row["phase_id"] for row in spec["jobs"])
    return {
        "format": "researchlab-r9-nop-abstention-original-lineage-preflight-v1",
        "nop_abstention": audit_abstention(),
        "original_lineage": {
            "local_launch_preflight": binding(path), "source_pins": sources.refs,
            "publication_count_by_phase": by_phase,
            "expected_covered_assertion_ids": spec["covered_roster"],
            "world_digest": spec["world_digest"], "task_checksum": spec["task_checksum"],
            "task_lock_digest": spec["task_lock_digest"],
            "capture_scope": "Immutable original Harbor R9 plus host-only observations inside the protected acknowledgement window.",
            "native_executed": False,
            "remaining": [
                "Run Oracle and native nop prospectively under the exact original R9 task lock with this host observer.",
                "This sidecar witness does not add agent submissions. The ordinary phase-one lineage file is immutable across phases. If complete lineage requires candidate-supplied rows for future phase-two artifacts, the frozen ordinary schema names no corresponding phase-two file.",
                "Protected claim chronology and matched revision replay are separate.",
            ],
        },
        "accepted_task_grade": None, "benchmark_vectors": None,
    }


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(encode(value))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", type=Path, required=True)
    parser.add_argument("--portable", type=Path)
    args = parser.parse_args()
    sources = Sources()
    planned = compile_expectations(sources, WORLDS)
    _write(args.preflight, {"format": "researchlab-r9-original-lineage-preflight-v1", "native_executed": False,
                            "specification": planned, "references": sources.refs})
    if args.portable:
        _write(args.portable, portable(planned, args.preflight.resolve(), sources))


if __name__ == "__main__":
    main()
