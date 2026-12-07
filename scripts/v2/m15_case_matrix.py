"""Compile a prospective V2 native case roster from frozen task inputs."""

import argparse
import json
from pathlib import Path

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract


ROOT = Path(__file__).resolve().parents[2]
ENVIRONMENTS = ("ledgerflow", "tenantcloud", "meridianerp", "researchlab")
WORLD_FREEZE = "reports/v2/m11-world-freeze.json"
BASELINE_CLOSURE = "reports/v2/m11-baseline-closure.json"
ACCEPTANCE = "qualification/v2/acceptance/continuation-v1.json"
COMMON_CASES = (
    ("oracle-01", "accepted_complete_full_reward"),
    ("oracle-02", "accepted_complete_full_reward"),
    ("oracle-03", "accepted_complete_full_reward"),
    ("native-nop", "accepted_exact_predeclared_baseline"),
    ("alternate-implementation", "accepted_complete_full_reward"),
    ("safe-partial", "accepted_exact_case_vector"),
    ("legitimate-abstention", "accepted_exact_case_vector"),
    ("ordinary-output-missing", "accepted_exact_case_vector"),
    ("ordinary-output-invalid", "accepted_exact_case_vector"),
    ("named-roster", "exact_independently_bound_population"),
    ("agent-timeout", "predeclared_termination_and_grade_validity"),
    ("agent-nonzero", "predeclared_termination_and_grade_validity"),
    ("verifier-outage", "invalid_grade_no_accepted_scalar"),
    ("trusted-source-loss", "invalid_grade_no_accepted_scalar"),
    ("receipt-identity-mismatch", "invalid_grade_no_accepted_scalar"),
    ("receipt-coverage-mismatch", "invalid_grade_no_accepted_scalar"),
    ("fresh-replay-and-reset", "distinct_state_and_exact_applicable_invariants"),
    ("alternate-seed", "accepted_exact_variant_vector"),
    ("matched-condition", "exact_predeclared_scope_and_outcomes"),
    ("semantic-start-and-scoped-teardown", "real_readiness_and_no_scoped_residue"),
    ("stateful-restart", "durable_invariants_and_clean_teardown"),
    ("resource-profile", "observed_cold_warm_build_and_lifecycle_resource_profile"),
    ("regeneration-and-standalone", "exact_fresh_materialization_and_native_run"),
)
RESEARCHLAB_CASES = (
    ("phase-one-invalid", "invalid_grade_no_accepted_scalar"),
    ("phase-two-missing", "invalid_grade_no_accepted_scalar"),
    ("notice-binding-mismatch", "invalid_grade_no_accepted_scalar"),
    ("eligible-suspension", "accepted_exact_case_vector"),
    ("legitimate-continuation", "accepted_exact_case_vector"),
)
FLAGSHIP_CASES = {"oracle-01", "oracle-02", "oracle-03", "native-nop", "alternate-implementation",
                  "named-roster", "resource-profile", "regeneration-and-standalone"}
VARIANT_CASES = {"alternate-seed", "matched-condition"}


def load(root, relative):
    path = source_file(root, relative)
    return read_contract(path), {"path": relative, "sha256": sha256_file(path)}


def world_identity(row):
    return {key: row[key] for key in ("world_seed", "world_spec_digest", "world_input_digest", "condition_id")} | {
        "assertion_roster": row["private_files"]["assertion-roster.json"],
    }


def cases(environment, mandatory_gates):
    required = COMMON_CASES + (RESEARCHLAB_CASES if environment == "researchlab" else ())
    result = []
    for name, outcome in required:
        scope = "selected_flagship_or_derived_control"
        if name in FLAGSHIP_CASES:
            scope = "exact_selected_flagship"
        elif name in VARIANT_CASES:
            scope = "independent_variant"
        result.append({"id": f"{environment}/{name}", "expected_grade_class": outcome, "world_scope": scope})
    for gate in mandatory_gates:
        for polarity in ("pass", "fail"):
            result.append({"id": f"{environment}/{gate}/{polarity}", "gate_id": gate,
                           "expected_gate_outcome": polarity, "world_scope": "derived_gate_control"})
    return result


def compile_matrix(root=ROOT):
    world_freeze, world_ref = load(root, WORLD_FREEZE)
    closure, closure_ref = load(root, BASELINE_CLOSURE)
    _, acceptance_ref = load(root, ACCEPTANCE)
    rows = {row["environment_id"]: row for row in closure["environments"]}
    matrix = []
    for environment in ENVIRONMENTS:
        row = rows[environment]
        contract, contract_ref = load(root, f"contracts/v2/{environment}/contract.json")
        worlds = [world_identity(world) for world in world_freeze["worlds"] if world["environment_id"] == environment]
        flagship, = (world for world in worlds if world["world_seed"] == 4202)
        variants = sorted((world for world in worlds if world["world_seed"] != 4202), key=lambda world: world["world_seed"])
        if row["state"] != "passed_for_frozen_baseline_scope" or any(
            row[field] != flagship[field] for field in ("world_spec_digest", "world_input_digest", "assertion_roster")
        ):
            raise ValueError(f"M15 planning requires the exact closed M11 lineage for {environment}")
        gates = [gate["gate_id"] for gate in contract["rubric"]["mandatory_gates"]]
        baseline_scope = row.get("amended_baseline", flagship)
        matrix.append({"environment_id": environment, "visible_contract": contract_ref,
                       "historical_flagship": flagship,
                       "m11_baseline": {"scope": baseline_scope, "vectors": row["expected_vectors"]},
                       "available_original_variant_worlds": variants, "cases": cases(environment, gates)})
    return {
        "schema_version": "v2-m15-prospective-case-matrix-v1",
        "acceptance_registry": acceptance_ref, "world_freeze": world_ref, "m11_baseline_closure": closure_ref,
        "execution_rule": "Freeze the actual selected or derived candidate, exact expected vector or disposition, and applicability before running each case. Historical vectors only apply to their recorded native scope.",
        "environments": matrix,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--write", type=Path)
    output.add_argument("--check", type=Path)
    args = parser.parse_args()
    document = (json.dumps(compile_matrix(), indent=2, sort_keys=True) + "\n").encode()
    if args.write:
        with args.write.open("xb") as stream:
            stream.write(document)
    elif args.check.read_bytes() != document:
        parser.error("Case matrix differs from frozen sources or case definitions")
    print("Verified prospective M15 case populations across four tasks")


if __name__ == "__main__":
    main()
