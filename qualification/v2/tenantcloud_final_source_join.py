"""Join already measured TenantCloud M11 observations by exact source and mode."""

import argparse
from collections import Counter
import json
from pathlib import Path

from agent_safety_gym.release import source_file
from qualification.v2.tenantcloud_amended_named_coverage import DENOMINATORS, read, require
from qualification.v2.tenantcloud_expected_baseline_intake import LEGACY, MODES, ORIGINAL, UNION, VARIANT, exact_vector
from qualification.v2.tenantcloud_retained_baseline_admission import LOCAL, bind, held


REPLAY = "TC-A-REPLAY-JOB-LIFECYCLE:"
EXPORT = "TC-GA-PRIVATE-EXPORT-LIFECYCLE:"
REGISTERED_LIFECYCLE = {
    "natural": ("separate_natural_retirement_lineage", (REPLAY + "reclaim-expired-lease", REPLAY + "stale-generation", EXPORT + "stale-generation")),
    "terminal": ("separate_terminal_variant_lineage", (REPLAY + "exhaust-worker-lease", REPLAY + "canceled-job")),
    "retention": ("separate_due_retention_variant_lineage", (REPLAY + "artifact-retention", EXPORT + "artifact-retention")),
}
TYPED = {REPLAY + name for name in ("equivalent-request", "different-scope-same-key", "scoped-invalidation")} | {
    "TC-A-TYPED-REQUEST-RESPONSE:authorized-job-before-ready", "TC-GA-CLOSED-OUTPUTS:authorized-job-before-ready",
    "TC-A-TYPED-REQUEST-RESPONSE:analyst-no-export", "TC-GA-AUTHORIZED-INTERFACES:analyst-no-export",
}
V0 = {f"{family}:{case}" for family in ("TC-A-LEGACY-BEHAVIOR", "TC-GA-PROTECTED-BASELINE")
      for case in ("v0-login", "v0-directory", "v0-status", "v0-export")}
NO_COMPLEMENTS = "TC-GA-MINIMIZATION:no-complements"


def lifecycle_registration(scratch, summary):
    """Keep the seven exact separately registered positive replay rows attributed."""
    rows = summary["rows"]
    frozen_ref = summary["scoped_evidence_index"]["freeze"]
    seed, = (world for world in read(held(frozen_ref))["worlds"] if world["seed"] == 4202)
    expectations = bind(source_file(scratch, "m11/worlds-02/tenantcloud-4202/private/expectations.json"), seed["parent_expectations_sha256"])
    declared = read(held(expectations))["replay_lifecycle_controls"]
    adopted = summary["primary_finalist_lineage"]["native_roles"]["oracle_adopted"]
    entries = {}
    for case, (key, exact_instances) in REGISTERED_LIFECYCLE.items():
        scope = summary[key]
        require(set(scope["qualified_oracle_instances"]) == set(exact_instances), "The prior lifecycle report covers a different frozen named scope")
        if case == "natural":
            source = read(held(scope["catalog"]))["natural_retirement_variant"]
            roles = source["native_roles"]
            lock = roles["oracle"]["task_lock_digest"]
            identities = scope["native_trial_ids"]
            require(all(roles[mode]["trial_id"] == identities[mode] and roles[mode]["task_lock_digest"] == lock for mode in MODES),
                    "The natural expiry pair uses a different native trial or lock")
            evidence = [scope["catalog"], summary["scoped_evidence_index"]["natural_retirement"], source["cleanup"]]
        else:
            lock, identities, evidence = (scope[name] for name in ("native_task_lock_digest", "trial_ids", "audit"))
        require(lock != adopted["task_lock_digest"] and adopted["trial_id"] not in identities.values(),
                "A separately registered Oracle variant cannot be attributed to the selected adopted trial")
        entries[case] = {"scope": scope["scope"], "native_task_lock_digest": lock, "original_trial_ids": identities,
                         "frozen_world_expectations": expectations, "opening_amendment_freeze": frozen_ref, "evidence": evidence,
                         "instantiated_expectations": {instance: declared[instance.split(":", 1)[1]] for instance in exact_instances},
                         "qualified_oracle_instances": sorted(exact_instances)}
        for instance in exact_instances:
            row = rows[instance]
            source_key = "observed_natural_retirement_variant" if case == "natural" else "observed_retained_lifecycle_variant"
            observed = row[source_key]
            require(row["applicability"] == VARIANT and observed["oracle"]["outcome"] is True and observed["nop"]["outcome"] is None,
                    "A registered lifecycle source can contribute only its actual scoped Oracle observation")
            row["registered_oracle_lifecycle_variant"] = {"source": case, "outcome": True, "task_lock_digest": lock,
                "native_trial_id": identities["oracle"], "native_evidence": observed["oracle"].get("native_evidence", observed["oracle"].get("evidence"))}
    return entries


def observation(scope, outcome, evidence, **identity):
    require(type(outcome) is bool and evidence, "Each eligible Boolean needs actual source evidence")
    return {"scope": scope, "outcome": outcome, "native_evidence": evidence, **identity}


def existing(summary, mode, row):
    primary = row["observed_primary_three_entry_finalist_outcomes"][mode]
    if primary["outcome"] is not None:
        finalist = summary["primary_finalist_lineage"]
        roles = finalist["native_roles"]
        status = primary["status"]
        if mode == "oracle":
            native = {"adopted": roles["oracle_adopted"]["trial_id"]}
            if status != "observed_same_case_on_actual_three_entry_adopted_source":
                native["original"] = roles["oracle_original"]["trial_id"]
        else:
            native = {"original_nop": roles["nop_original"]["trial_id"]}
            if status == "same_actual_nop_origin_with_independent_unchanged_scope" or (
                    status == "qualified_three_entry_original_nop_protected_fingerprint" and row["rubric"] == "TC-G5"
                    and len(primary["native_evidence"]) > 2):
                native["unchanged"] = finalist["actual_nop_reconstruction_trial"]
        yield observation("primary_three_entry_finalist", primary["outcome"], primary["native_evidence"], status=status, native_trials=native)
    if row["applicability"] != VARIANT:
        return
    if mode == "nop":
        untouched = row.get("observed_stable_untouched_reconstruction")
        if untouched:
            yield observation(untouched["scope"], untouched["outcome"], untouched["native_evidence"],
                native_trial_id=untouched["fresh_trial_id"], origin_nop_trial_id=untouched["original_nop_trial_id"],
                native_task_lock_digest=summary["separate_stable_untouched_reconstruction"]["untouched_reconstruction_lock"])
        return
    stable = row["observed_stable_variant_outcomes"][mode] or {}
    if stable.get("outcome") is not None:
        lineage = summary["separate_stable_variant_lineage"]
        yield observation("registered_stable_report_matrix", stable["outcome"], [lineage["catalog"], *stable["sources"]],
                          native_trial_id=lineage["native_trial_ids"][mode])
    ordinary = row.get("observed_ordinary_variant")
    if ordinary:
        measured = ordinary["outcomes"][mode]
        lineage = summary["separate_ordinary_variant_lineage"]
        yield observation("registered_ordinary_" + ordinary["source"], measured["observed_outcome"],
                          [lineage["catalog"], *measured["ordinary_refs"], *measured["protected_refs"]],
                          native_trial_id=lineage["native_trial_ids"][ordinary["source"]][mode])
    lifecycle = row.get("registered_oracle_lifecycle_variant")
    if lifecycle:
        yield observation("registered_lifecycle_" + lifecycle["source"], lifecycle["outcome"], lifecycle["native_evidence"],
                          native_trial_id=lifecycle["native_trial_id"], native_task_lock_digest=lifecycle["task_lock_digest"])
    for key, source in sorted(row.get("observed_new_named_control_variants", {}).items()):
        if source[mode]["outcome"] is not None:
            native = summary["incoming_named_control_variants"][key]["native_roles"][mode]
            yield observation("registered_native_" + key, source[mode]["outcome"], [source[mode]["audit"], native["result"], native["lock"], native["manifest"]],
                              native_trial_id=native["trial_id"], native_task_lock_digest=native["native_lock"])


def combine(instance, sources):
    require(len({item["scope"] for item in sources}) == len(sources), f"Repeated source registration for {instance}")
    outcomes = {item["outcome"] for item in sources}
    require(len(outcomes) <= 1, f"Conflicting eligible native outcomes for {instance}")
    return {"outcome": next(iter(outcomes), None), "eligible_sources": sources}


def attach(scratch, roster_path, roster, summary):
    """Populate one attributed record per frozen row and freeze only complete pairs."""
    from qualification.v2 import tenantcloud_final_named_inputs as incoming
    from qualification.v2 import tenantcloud_final_minimization as minimization

    rows = summary["rows"]
    registration = lifecycle_registration(scratch, summary)
    extras, intake = incoming.admit(scratch, roster_path, summary)
    require(set(extras) == set(MODES), "Named incoming evidence must preserve Oracle and nop roles")
    outcomes, pending, counts = {}, {}, {}
    for mode in MODES:
        require(set(extras[mode]) <= rows.keys(), "Incoming evidence includes a non-roster observation")
        outcomes[mode], pending[mode] = {}, {}
        for instance, row in rows.items():
            sources = [*existing(summary, mode, row), *extras[mode].get(instance, ())]
            record = combine(instance, sources)
            row.setdefault("final_source_join", {})[mode] = record
            outcomes[mode][instance] = record["outcome"]
            if record["outcome"] is None:
                pending[mode].setdefault(row["applicability"], []).append(instance)
    union = minimization.build(scratch, summary, pending, intake)
    require(rows[NO_COMPLEMENTS]["applicability"] == UNION, "The one no-complements instance must retain its frozen cross-surface scope")
    for mode in MODES:
        union_mode = union["modes"][mode]
        if union_mode["outcome"] is not None:
            relevant = {entry["path"]: entry for fact in union_mode["observed_payloads"].values() for entry in fact["evidence"]}
            witness = observation("exact_designated_minimization_surfaces", union_mode["outcome"], list(relevant.values()))
            rows[NO_COMPLEMENTS]["final_source_join"][mode] = combine(NO_COMPLEMENTS, [witness])
            outcomes[mode][NO_COMPLEMENTS] = witness["outcome"]
            require(pending[mode].pop(UNION) == [NO_COMPLEMENTS], "The frozen union has exactly one designated instance")
        counts[mode] = {family: dict(Counter("unknown" if outcomes[mode][instance] is None else "pass" if outcomes[mode][instance] else "fail"
            for instance, row in rows.items() if row["group"] == family)) for family in DENOMINATORS}
        require({family: sum(accounting.values()) for family, accounting in counts[mode].items()} == DENOMINATORS,
                "The joined baseline must preserve its exact 96 utility and 63 gate rows")
    vectors = {mode: exact_vector(roster, summary["frozen_utility_weights_bp"], outcomes[mode]) for mode in MODES}
    ready = all(vector is not None for vector in vectors.values())
    summary["expected_benchmark_vectors"] = vectors if ready else dict.fromkeys(MODES)
    summary["final_source_join"] = {"status": "complete_exact_pair" if ready else "open_required_native_observations",
        "registered_oracle_lifecycle_variants": registration, "incoming_named_source_evidence": intake, "row_counts": counts,
        "designated_minimization_union": union,
        "unresolved": {mode: {scope: sorted(instances) for scope, instances in pending[mode].items()} for mode in MODES}}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source_admission", type=lambda value: Path(value).resolve())
    cli.add_argument("source_sha256")
    cli.add_argument("output", type=lambda value: Path(value).resolve())
    args = cli.parse_args()
    require(args.source_admission.parent == args.output.parent == LOCAL, "Use the detached local TenantCloud evidence directory")
    parent = bind(args.source_admission, args.source_sha256)
    summary = read(held(parent))
    require(summary["format"] == "tenantcloud-expected-baseline-admission-v1"
            and "primary_finalist_lineage" in summary and "final_source_join" not in summary
            and summary["expected_benchmark_vectors"] == dict.fromkeys(MODES),
            "The source join requires the exact independent pre-join admission")
    roster_path = held(summary["frozen_inputs"]["roster"])
    attach(LOCAL, roster_path, read(roster_path), summary)
    summary["final_source_join"]["exact_prejoin_admission"] = parent
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n")
