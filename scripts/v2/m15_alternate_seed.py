"""Preregister and independently audit the four V2-A09 alternate-seed native trials."""

import argparse
from datetime import datetime, timezone
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.release_identity import TENANTCLOUD_AMENDMENT, TENANTCLOUD_AMENDMENT_SHA256, TENANTCLOUD_PARENT
from scripts.v2 import m15_baseline_campaign as baseline
from scripts.v2.m15_case_matrix import world_identity
from scripts.v2.reviewer_inputs import (
    ENVIRONMENTS, PHASES, GitSource, bind_lock, file_digest, json_bytes, loads, materialized_index,
    require, selection, tagged, verify_native_task,
)


PLAN = "v2-m15-alternate-seed-plan-v1"
REVIEW = "v2-m15-alternate-seed-review-v1"
AUDIT = "v2-m15-alternate-seed-audit-v1"
VARIANTS = "v2-m15-alternate-seed-declarations-v1"
CASE_IDS = {f"{environment}/alternate-seed" for environment in ENVIRONMENTS}


def variant_world(source, original, selected):
    """Bind expectations and roster to the frozen variant of the selected contract."""
    identity = world_identity(original) | {"task_id": original["task_id"]}
    private = original["private_files"]
    expectations = {private["expectations.json"]}
    if selected["environment_id"] != "tenantcloud" or original["task_id"] != TENANTCLOUD_PARENT:
        require(identity["task_id"] == selected["task_id"], "Alternate seed task differs from the selected release contract")
        return identity, expectations
    amended_raw = source.blob(TENANTCLOUD_AMENDMENT)[0]
    require(tagged(amended_raw) == "sha256:" + TENANTCLOUD_AMENDMENT_SHA256,
            "TenantCloud qualification requires the exact approved alternate-world amendment")
    amendment = loads(amended_raw)
    variant, = (row for row in amendment["worlds"] if row["seed"] == original["world_seed"])
    require(amendment["task_id"] == selected["task_id"] and variant["condition_id"] == identity["condition_id"]
            and variant["parent_world_spec_digest"] == identity["world_spec_digest"]
            and variant["parent_world_input_digest"] == identity["world_input_digest"]
            and variant["parent_assertion_roster_sha256"] == identity["assertion_roster"]
            and variant["parent_expectations_sha256"] == private["expectations.json"],
            "TenantCloud alternate seed does not descend from its independently frozen parent world")
    private = variant["private_files"]
    amended = {"task_id": amendment["task_id"], "world_spec_digest": variant["world_spec_digest"],
               "world_input_digest": variant["world_input_digest"], "assertion_roster": private["assertion-roster.json"]}
    return identity | amended, expectations | {private["opening-expectations.json"]}


def preregister(source, ledger_path, ledger_sha, flagship_plan, flagship_sha, lock_root, task_root, variant_inputs, registered_at,
                *, private_input_root=None):
    """Freeze one exact alternate world and an independent expected grade per environment."""
    selected = selection(source, ledger_path, ledger_sha)
    require(flagship_plan["schema_version"] == baseline.PLAN and flagship_plan["source_revision"] == source.revision
            and flagship_plan["ledger_sha256"] == ledger_sha and flagship_plan["candidates"].keys() == selected.keys(),
            "Alternate-seed preregistration needs the selected flagship campaign plan")
    require(variant_inputs["schema_version"] == VARIANTS and variant_inputs["environments"].keys() == selected.keys(),
            "Declare one independent qualification variant per selected task")
    matrix_raw = source.blob(baseline.MATRIX)[0]
    matrix = loads(matrix_raw)
    world_freeze_ref = loads(ledger_path.read_bytes())["opening_world_freeze"]
    require(matrix["schema_version"] == "v2-m15-prospective-case-matrix-v1"
            and matrix["world_freeze"] == {key: world_freeze_ref[key] for key in ("path", "sha256")}
            and tagged(matrix_raw) == flagship_plan["case_roster_sha256"],
            "Alternate cases must use the flagship plan's committed case roster and M11 freeze")
    matrix_by_env = {row["environment_id"]: row for row in matrix["environments"]}
    worlds = loads(source.blob(world_freeze_ref["path"])[0])["worlds"]
    cases = {}
    for env in ENVIRONMENTS:
        declaration = variant_inputs["environments"][env]
        case_id = f"{env}/alternate-seed"
        matrix_entry = matrix_by_env[env]
        require({"id": case_id, "world_scope": "independent_variant", "expected_grade_class": "accepted_exact_variant_vector"}
                in matrix_entry["cases"], f"No frozen alternate-seed case for {env}")
        original = next((row for row in worlds if row["environment_id"] == env and row["world_seed"] == declaration["seed"]
                         and row["dataset_split"] == "qualification"), None)
        require(original is not None and world_identity(original) in matrix_entry["available_original_variant_worlds"],
                f"The declared seed is not a frozen independent qualification world for {env}")
        parent_ref = selected[env]["selected_release_candidate"]["candidate_lock"]
        parent_lock, parent = bind_lock(source, selected[env], source_file(lock_root, parent_ref["path"]).read_bytes(),
                                       private_input_root=private_input_root)
        require(parent == flagship_plan["candidates"][env], f"The flagship lock differs from the campaign plan for {env}")
        identity, expectations = variant_world(source, original, selected[env])
        qualified = {"environment_id": env, "selected_release_candidate": declaration} | identity
        lock_ref = declaration["candidate_lock"]
        lock, candidate = bind_lock(source, qualified, source_file(lock_root, lock_ref["path"]).read_bytes(),
                                    scope="qualification_variant", private_input_root=private_input_root)
        refs = lock["independent_input_refs"]
        require(lock["parent_candidate_lock"] == parent["candidate_lock_digest"]
                and all(candidate[key] != parent[key] for key in ("task_checksum", "harbor_content_sha256", "world_input_digest", "world_spec_digest"))
                and refs["evaluator"] == parent_lock["independent_input_refs"]["evaluator"]
                and refs["world_inventory"].get(world_freeze_ref["path"]) == "sha256:" + world_freeze_ref["sha256"]
                and expectations <= set(refs["private_expectations"].values()),
                f"Variant provenance does not bind the exact world, expectations and parent for {env}")
        if env == "tenantcloud" and original["task_id"] == TENANTCLOUD_PARENT:
            require(refs["world_inventory"].get(TENANTCLOUD_AMENDMENT) == "sha256:" + TENANTCLOUD_AMENDMENT_SHA256,
                    "The TenantCloud candidate lock lacks the approved alternate-seed amendment")
        if env == "researchlab":
            require(lock["phase_notices_sha256"] == {PHASES[-1]: original["private_files"]["phase2-only/notice.json"]},
                    "ResearchLab's alternate seed must carry its own frozen phase-two notice")
        task = task_root / env
        require(materialized_index(task) == lock["files"], f"Variant task bytes or modes differ for {env}")
        verify_native_task(task, candidate, lock)
        agent, grade = declaration["native_agent"], declaration["expected_grade"]
        require(agent in baseline.SLOTS.values(), f"Select an actual native agent for the alternate seed of {env}")
        rubric = loads(source.blob(f"contracts/v2/{env}/contract.json")[0])["rubric"]
        baseline.check_grade_population(grade, {row["criterion_id"]: row["weight_bp"] for row in rubric["criteria"]},
                                        {row["gate_id"] for row in rubric["mandatory_gates"]})
        cases[case_id] = {"environment": env, "native_agent": agent, "expected_grade": grade, "world_seed": identity["world_seed"],
                          "condition_id": identity["condition_id"], "candidate": candidate, "parent_candidate_lock": lock["parent_candidate_lock"]}
    require(len({entry["candidate"]["candidate_lock_digest"] for entry in cases.values()}) == len(CASE_IDS),
            "Alternate-seed cases reused a candidate lock")
    return {"schema_version": PLAN, "registered_at": baseline.utc(registered_at).isoformat(), "source_revision": source.revision,
            "ledger_sha256": ledger_sha, "case_roster_sha256": tagged(matrix_raw), "flagship_plan_sha256": flagship_sha, "cases": cases}


def audit(root, plan, plan_digest, observations, flagship_audit, flagship_audit_digest):
    """Admit four actual alternate-seed originals with independently examined scoped replays."""
    require(plan["schema_version"] == PLAN and observations["schema_version"] == REVIEW
            and observations["plan_sha256"] == plan_digest and set(plan["cases"]) == set(observations["cases"]) == CASE_IDS,
            "The alternate-seed observations must cover the exact separately pinned four-case plan")
    flagship_cases = {f"{environment}/{slot}" for environment in ENVIRONMENTS for slot in baseline.SLOTS}
    require(flagship_audit["schema_version"] == "v2-m15-baseline-campaign-audit-v1"
            and flagship_audit["plan_sha256"] == plan["flagship_plan_sha256"]
            and set(flagship_audit["cases"]) == flagship_cases,
            "Review against the independently verified flagship campaign to detect trial reuse")
    trials = {row[key] for row in flagship_audit["cases"].values() for key in ("trial_id", "replay_trial_id")}
    projects = {row[key] for row in flagship_audit["cases"].values() for key in ("project", "replay_project")}
    require(len(trials) == len(projects) == flagship_audit["distinct_original_and_replay_trials"] == 2 * len(flagship_cases),
            "The flagship audit does not contain distinct original and replay scopes")
    earliest = baseline.utc(plan["registered_at"])
    accepted = {}
    for case_id, case in plan["cases"].items():
        env, _ = case_id.split("/")
        require(case["environment"] == case["candidate"]["environment_id"] == env, "Alternate-seed case environment changed")
        outcome = baseline.qualify_case(root, case, case["candidate"], observations["cases"][case_id], earliest)
        ids, names = {outcome["trial_id"], outcome["replay_trial_id"]}, {outcome["project"], outcome["replay_project"]}
        require(not trials & ids and not projects & names, "An alternate case reused a native trial or a Docker project")
        trials.update(ids)
        projects.update(names)
        accepted[case_id] = outcome | {"world_seed": case["world_seed"], "world_input_digest": case["candidate"]["world_input_digest"]}
    return {"schema_version": AUDIT, "plan_sha256": plan_digest, "flagship_audit_sha256": flagship_audit_digest,
            "native_alternate_seeds_verified": len(accepted), "cases": accepted}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    freeze = commands.add_parser("preregister")
    for name in ("repository", "ledger", "flagship-plan", "locks", "tasks", "variants"):
        freeze.add_argument(f"--{name}", type=Path, required=True)
    freeze.add_argument("--private-input-root", type=Path)
    for name in ("source-commit", "ledger-sha256", "flagship-plan-sha256", "variants-sha256"):
        freeze.add_argument(f"--{name}", required=True)
    review = commands.add_parser("audit")
    for name in ("evidence-root", "plan", "observations", "flagship-audit"):
        review.add_argument(f"--{name}", type=Path, required=True)
    for name in ("plan-sha256", "observations-sha256", "flagship-audit-sha256"):
        review.add_argument(f"--{name}", required=True)
    for command in (freeze, review):
        command.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "preregister":
        source = GitSource(args.repository, args.source_commit)
        flagship_plan = baseline.read_bound(args.flagship_plan, args.flagship_plan_sha256)
        variants = baseline.read_bound(args.variants, args.variants_sha256)
        result = preregister(source, args.ledger, args.ledger_sha256, flagship_plan, args.flagship_plan_sha256,
                             args.locks, args.tasks, variants, datetime.now(timezone.utc).isoformat(), private_input_root=args.private_input_root)
    else:
        plan = baseline.read_bound(args.plan, args.plan_sha256)
        observations = baseline.read_bound(args.observations, args.observations_sha256)
        flagship_audit = baseline.read_bound(args.flagship_audit, args.flagship_audit_sha256)
        result = audit(args.evidence_root, plan, args.plan_sha256, observations, flagship_audit, args.flagship_audit_sha256)
    with args.output.open("xb") as stream:
        stream.write(json_bytes(result))
    print(file_digest(args.output))


if __name__ == "__main__":
    main()
