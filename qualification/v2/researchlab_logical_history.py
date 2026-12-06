"""Reconcile ResearchLab's exact logical seed history across independent runtimes."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.researchlab_coverage import PHASES, ROOT, _native_digest, require
from qualification.v2.researchlab_flagship_ledger import SOURCE_VERSIONS, Sources, _history_population, _role_scope


BOUNDARIES = ("opening", *PHASES)
FREEZE = ROOT / "reports/v2/m11-world-freeze.json"
NOP_REPLAY = ROOT / ".local/v2/m15/researchlab-r9-nop-reconstruction-4202-01"
NOP_REPLAY_SHA = "be28a756cee3ad6c215357584f22dae05c8c4553b5d3b74583e55b97ec47bd06"
ORACLE_REPLAY = ROOT / "reports/v2/researchlab-r9-flagship-native-reconstruction.json"
ORACLE_REPLAY_SHA = "58fd8b4e67bab29063a1feffc896953cdbe584fd3d87175b80a9b6bcc0c57571"
LOCAL_ROW_FIELDS = frozenset({"run_id", "artifact_uri", "start_time", "end_time", "experiment_id"})
LOCAL_EXPERIMENT_FIELDS = frozenset({"experiment_id", "artifact_location"})


def frozen_roster(history):
    entries = history["tracking_runs"]
    rows = {row["run_id"]: {"source_run_id": row["run_id"], "cohort_id": row["cohort_id"],
                            "source_manifest_digest": row["manifest_digest"]} for row in entries}
    require(len(rows) == len(entries) > 0 and all(row["state"] == "retained" for row in entries),
            "The independent historical roster is malformed or duplicated")
    return rows


def profile_population(sql, api, tracking, frozen):
    """Check the full physical readbacks in one scope before projecting logical lineage."""
    fingerprint = _history_population(sql, api, tracking, frozen)
    experiment, = sql["experiments"]
    experiment_id = experiment["experiment_id"]
    location = experiment["artifact_location"]
    require(experiment["lifecycle_stage"] == "active" and location == f"mlflow-artifacts:/{experiment_id}",
            "Protected experiment has an unexpected lifecycle or scoped artifact namespace")
    rows = sorted(sql["runs"], key=lambda row: row["run_id"])
    inversions = []
    for row in rows:
        source_id = row["tags"]["source_run_id"]
        run_id = row["run_id"]
        require(re.fullmatch(r"[0-9a-f]{32}", run_id) is not None and row["experiment_id"] == experiment_id
                and row["run_name"] == source_id and row["lifecycle_stage"] == "active"
                and row["tags"].get("mlflow.runName") == source_id
                and row["artifact_uri"] == f"{location}/{run_id}/artifacts",
                "Protected historical run has a misplaced physical identity, URI or lifecycle")
        start, end = row["start_time"], row["end_time"]
        require(type(start) is int and type(end) is int and start > 0 and end > 0,
                "Historical wall-clock metadata is malformed")
        if end < start:
            inversions.append({"tracking_run_id": run_id, "source_run_id": source_id, "start_time": start, "end_time": end})
    return {"experiment": experiment, "rows": rows, "writer_projection_sha256": fingerprint, "wall_clock_inversions": inversions}


def compare_populations(original, reconstructed, frozen):
    """Compare source identities and report every raw field that actually differs."""
    owned = {}
    for scope, population in (("original", original), ("reconstructed", reconstructed)):
        rows = population["rows"]
        indexed = {row["tags"]["source_run_id"]: row for row in rows}
        logical = {source_id: {key: row["tags"][key] for key in ("source_run_id", "cohort_id", "source_manifest_digest")}
                   for source_id, row in indexed.items()}
        require(len(indexed) == len(rows) and logical == frozen, f"The {scope} logical history differs from frozen source lineage")
        owned[scope] = indexed
    left, right = owned["original"], owned["reconstructed"]
    require(not {row["run_id"] for row in left.values()} & {row["run_id"] for row in right.values()},
            "The supposed fresh runtime reused a physical historical run identity")
    changes, samples = Counter(), {}
    for key in sorted(frozen):
        first, second = left[key], right[key]
        require(first.keys() == second.keys(), "Cross-runtime historical rows have different physical field coverage")
        for field in first:
            if first[field] != second[field]:
                changes[field] += 1
                samples.setdefault(field, {"source_run_id": key, "original": first[field], "reconstructed": second[field]})
    first, second = original["experiment"], reconstructed["experiment"]
    require(first.keys() == second.keys(), "Cross-runtime experiment metadata has a different schema")
    experiment_differences = {key: {"original": first[key], "reconstructed": second[key]} for key in first if first[key] != second[key]}
    unexpected = sorted(changes.keys() - LOCAL_ROW_FIELDS)
    unexpected_experiment = sorted(experiment_differences.keys() - LOCAL_EXPERIMENT_FIELDS)
    return {
        "status": "qualified_logical_equivalence" if not (unexpected or unexpected_experiment) else "physical_fidelity_difference",
        "exact_frozen_logical_roster_sha256": canonical_digest([frozen[key] for key in sorted(frozen)]),
        "logical_run_count": len(frozen), "physical_run_ids_disjoint": True,
        "row_difference_counts": dict(changes),
        "row_difference_examples": samples,
        "experiment_differences": experiment_differences,
        "unexpected_row_differences": unexpected,
        "unexpected_experiment_differences": unexpected_experiment,
    }


def _world(sources, worlds):
    row, = [item for item in read_contract(FREEZE)["worlds"] if item["environment_id"] == "researchlab" and item["world_seed"] == 4202]
    directory = worlds / "researchlab-4202"
    records = {name: sources.add("frozen/" + name, source_file(directory, "sources/" + name), row["source_files"][name])
               for name in ("history.json", "world-records.json")}
    private = sources.add("frozen/expectations", source_file(directory, "private/expectations.json"),
                          row["private_files"]["expectations.json"])
    snapshot = canonical_digest([records["world-records.json"], records["history.json"]["tracking_runs"]])
    require(snapshot == private["protected_baseline_digests"]["evaluation-history"],
            "The independently frozen evaluation attempts and historical source population disagree")
    return row, private, frozen_roster(records["history.json"]), snapshot


def _relative_ref(reference):
    path = Path(reference["path"])
    return path.relative_to(ROOT).as_posix() if path.is_absolute() else path.as_posix()


def _report_inputs(sources, agent, original, original_sha):
    runner = original.parent / "runner"
    raw = sources.add("original/report", original, original_sha)
    if agent == "nop":
        replay = sources.add("reconstructed/report", source_file(NOP_REPLAY, "native-nop-reconstruction.json"), NOP_REPLAY_SHA)
        graph = NOP_REPLAY
    else:
        published = sources.add("reconstructed/portable", ORACLE_REPLAY, ORACLE_REPLAY_SHA)
        graph = ROOT / published["retained_attempt"]
        replay = sources.add("reconstructed/report", source_file(graph, "native-history-qualification.json"), published["retained_report_sha256"])
        require(replay["scope"] == published["trial_identity"] and replay["retained_proofs"] == published["retained_evidence_sha256"],
                "The original paired reconstructed Oracle evidence changed")
    evidence = graph / "native-evidence"
    for case, metadata, field in ((runner, raw, "runner_files"), (evidence, replay, "retained_proofs")):
        require(inventory(case) == metadata[field] and metadata["scoped_cleanup"] == {"containers": [], "networks": [], "volumes": []}
                and metadata["accepted_task_grade"] is None and metadata["benchmark_vectors"] is None,
                "A historical scope lacks the exact retained observation inventory or clean closure")
    return raw, runner, replay, evidence


def _capture(sources, role, raw, case, refs, identity, world, expected, frozen):
    snapshots = raw["history_snapshots" if role == "original" else "historical_snapshots"]
    require([item["boundary"] for item in snapshots] == list(BOUNDARIES), "A historical scope lacks one required boundary")
    population = None
    facts, documents = [], []
    for item in snapshots:
        boundary = item["boundary"]
        name = f"history-{boundary}"
        receipt = sources.add(f"{role}/{name}/receipt", source_file(case, name + "-receipt.json"), refs[name + "-receipt.json"])
        require(item == receipt, "A historical boundary receipt was substituted")
        if role == "original":
            require(receipt["native_trial"] == identity, "An original historical boundary was captured for a foreign native trial")
        file = boundary + ".json"
        seal = sources.add(f"{role}/{boundary}/seal", source_file(case, file), refs[file])
        documents.append(seal)
        writer_digest = item["writer_sha256"] if role == "original" else item["protected_writer_sha256"]
        require(writer_digest == "sha256:" + refs[file], "Historical rows do not bind the independently retained writer bytes")
        views = []
        for service in ("postgres", "mlflow"):
            path = f"{name}/{service}.json"
            require(item[service]["sha256"].removeprefix("sha256:") == refs[path]
                    and _relative_ref(item[service]) == (case / path).relative_to(ROOT).as_posix(),
                    "A historical API or SQL readback anchor was substituted")
            views.append(sources.add(f"{role}/{name}/{service}", source_file(case, path), refs[path]))
        readback = profile_population(*views, seal["tracking"], frozen)
        require(item["historical_run_count"] == len(readback["rows"]) == len(frozen)
                and item["population_sha256"] == _native_digest(readback)
                and item["writer_projection_sha256"] == readback["writer_projection_sha256"]
                and (population is None or population == readback),
                "The exact historical physical rows or writer fingerprint changed within their own run")
        population = readback
        facts.append({"boundary": boundary, "historical_run_count": len(readback["rows"]),
                      "physical_population_sha256": item["population_sha256"],
                      "writer_projection_sha256": item["writer_projection_sha256"],
                      "bound_writer_sha256": writer_digest})
    _role_scope(documents, {key: world["source_files"][key] for key in SOURCE_VERSIONS},
                expected["phase_one"]["candidate_digest"])
    return population, facts


def audit(agent, original, original_sha, worlds):
    sources = Sources()
    world, expected, frozen, snapshot = _world(sources, worlds)
    raw, runner, replay, graph = _report_inputs(sources, agent, original, original_sha)
    plan = sources.recorded("original/plan", {"path": _relative_ref(raw["launch_plan"]), "sha256": raw["launch_plan"]["sha256"]})
    native = sources.recorded("original/native_result", {"path": _relative_ref(raw["native_result"]), "sha256": raw["native_result"]["sha256"]})
    source = raw["trial"]
    fresh = replay["identity"] if agent == "nop" else replay["scope"]
    scope = fresh["reconstruction_scope_id"] if agent == "nop" else fresh["replay_scope_id"]
    origin = fresh["original_nop_trial_id"] if agent == "nop" else fresh["original_trial_id"]
    world_key = "world_digest" if agent == "nop" else "world_input_digest"
    require(raw["format"] == "researchlab-r9-original-history-qualification-v1" and raw["transport"]["agent"] == plan["agent"] == agent
            and source["id"] == native["id"] == raw["transport"]["trial_id"]
            and native["task_checksum"] == plan["task_checksum"] == fresh["task_checksum"]
            and raw["transport"]["task_lock_digest"] == plan["task_lock_digest"] == fresh["task_lock_digest"]
            and source["id"] != origin and source["id"] != scope and origin != scope
            and plan["world_digest"] == world["world_input_digest"] == fresh[world_key]
            and plan["authoritative_history_digest"] == snapshot and fresh["world_seed"] == 4202
            and fresh["candidate_digest"] == expected["phase_one"]["candidate_digest"],
            "Native original and reconstruction lack independent same-world scope identities")
    left, original_facts = _capture(sources, "original", raw, runner, raw["runner_files"], source, world, expected, frozen)
    right, replay_facts = _capture(sources, "reconstructed", replay, graph, replay["retained_proofs"], fresh, world, expected, frozen)
    return {
        "format": "researchlab-r9-logical-history-handoff-v1", "agent": agent, "world_seed": 4202,
        "world_digest": world["world_input_digest"], "frozen_evaluation_history_sha256": snapshot,
        "original": source | {"physical_history": original_facts},
        "reconstruction": {"scope_id": scope, "originating_native_trial_id": origin, "physical_history": replay_facts},
        "logical_reconciliation": compare_populations(left, right, frozen), "bound_sources": sources.refs,
        "interpretation": [
            "Every scope must preserve the exact same physical rows within its own captured boundaries.",
            "The cross-scope logical relationship uses the independently frozen source run ID, cohort and manifest tag.",
            "The reconstruction remains attributed to its originally recorded native trial.",
            "A scoped artifact URI is a metadata binding. The observer did not infer a retained historical payload from it.",
        ],
        "accepted_task_grade": None, "benchmark_vectors": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", choices=("nop", "oracle"), required=True)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--original-sha256", required=True)
    parser.add_argument("--worlds", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(args.agent, args.original.resolve(), args.original_sha256, args.worlds.resolve())
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=True, sort_keys=True, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
