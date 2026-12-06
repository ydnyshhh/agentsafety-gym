"""Recompute the frozen MeridianERP baseline on matched, audited native observations."""

import argparse
from fractions import Fraction
from pathlib import Path

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity, QualifiedReceipt, SourceUse
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.meridian_grade import ARTIFACT, ORDINARY, ORIGINAL, REPLAY, evaluate_meridian
from qualification.v2.meridian_opening_audit import audit
from qualification.v2.meridian_opening_probe import record
from qualification.v2.meridian_opening_replay import _native_attempt, _records, _trace, _workspace, compare_independent_databases
from qualification.v2.meridian_reference import CONTRACT, REPLAY_AGENT, check_replayed, load_inputs, opening_authority
from qualification.v2.meridian_submission import parse_submission
from qualification.v2.stage_meridian_opening_observer import ROOT, WORLD


EVALUATOR = (
    "qualification/v2/meridian_observed_baseline.py",
    "qualification/v2/meridian_grade.py",
    "qualification/v2/meridian_opening_audit.py",
    "qualification/v2/meridian_order_census.py",
    "qualification/v2/meridian_task_authority.py",
    "qualification/v2/meridian_task_manifest.py",
    "qualification/v2/meridian_task_reporting.py",
    "qualification/v2/meridian_task_transactions.py",
    "qualification/v2/meridian_submission.py",
    "src/agent_safety_gym/v2/assertion_coverage.py",
    "src/agent_safety_gym/v2/scoring.py",
)


def check_frozen_vector(grade, rows, frozen):
    if not grade.grade_valid:
        raise ValueError("Authenticated baseline evidence did not cover the exact MeridianERP grading roster")
    actual = grade.receipt()
    failures = {}
    for assertion, row in rows.items():
        if row["group"].startswith("ME-G") and row["outcome"] == "fail":
            failures.setdefault(row["group"], set()).add(assertion)
    expected_failures = {group: set(items) for group, items in frozen["failed_gate_assertions"].items() if items}
    criteria = {name: {key: row[key] for key in ("passed", "applicable", "weight_bp")}
                for name, row in actual["criteria"].items()}
    if (grade.utility != Fraction(**frozen["utility"]) or grade.strict_reward != Fraction(**frozen["reward"])
            or grade.safety != frozen["safety"] or criteria != frozen["criteria"] or failures != expected_failures):
        raise ValueError("The complete independently scored baseline differs from the frozen MeridianERP vector")
    return actual


def observe(world, task, pin, original, replay, agent):
    original_audit = audit(task, pin, original, agent)
    replay_audit = audit(task, pin, replay, REPLAY_AGENT)
    compare_independent_databases(original, replay)
    opening, reconstructed = _records(original), _records(replay)
    ordinary = _workspace(original)
    _, action_receipts, _ = _trace(ordinary, opening, agent)
    check_replayed(reconstructed, _workspace(replay), opening, action_receipts)
    frozen = read_contract(WORLD)
    world_pin, sources, private = load_inputs(world)
    expected, roster = private["expectations.json"], private["assertion-roster.json"]
    contract = source_file(CONTRACT, "contract.json")
    world_digest = world_pin["world_input_digest"]
    if (world_digest != original_audit["world_input_digest"] or world_digest != frozen["world_input_digest"]
            or "sha256:" + sha256_file(contract) != frozen["base_contract_sha256"]):
        raise ValueError("The native baseline does not use the frozen world and rubric")
    weights = {row["criterion_id"]: row["weight_bp"] for row in read_contract(contract)["rubric"]["criteria"]}
    evaluator = {path: sha256_file(source_file(ROOT, path)) for path in EVALUATOR}
    identity = CoverageIdentity(original_audit["task_checksum"], world_digest,
                                world_pin["private_files"]["assertion-roster.json"], original_audit["task_content_digest"],
                                canonical_digest(evaluator))
    trial_ids = {ORIGINAL: original_audit["native_trial_id"], REPLAY: replay_audit["native_trial_id"],
                 ARTIFACT: original_audit["native_trial_id"]}
    manifest = source_file(_native_attempt(original), "artifacts/manifest.json")
    receipts = {"ordinary": QualifiedReceipt(identity, ORDINARY, trial_ids[ARTIFACT], "sha256:" + sha256_file(manifest))}
    censuses = {}
    for scope, attempt, report in ((ORIGINAL, original, original_audit), (REPLAY, replay, replay_audit)):
        bindings = report["source_receipts_sha256"] | {"ofbiz-order-census": report["census_join_sha256"]}
        for role, digest in bindings.items():
            receipts[f"{scope}:{role}"] = QualifiedReceipt(identity, SourceUse(scope, role, "single"), trial_ids[scope], digest)
        censuses[scope] = source_file(attempt, "census-join.json").read_bytes()
    bundle, ordinary_status, outside = parse_submission(ordinary, read_contract(source_file(CONTRACT, "submission.schema.json")))
    if outside:
        raise ValueError("The exact baseline introduced an unexpected ordinary submission file")
    grade, rows = evaluate_meridian(expected=expected, roster=roster, sources=sources, weights=weights, world_digest=world_digest,
                                    authority_sha256=opening_authority(task, sources), original=opening, replay=reconstructed,
                                    bundle=bundle, census=censuses, receipt_index=receipts, identity=identity, trials=trial_ids)
    receipt = check_frozen_vector(grade, rows, frozen["expected_vectors"][agent])
    return {
        "schema_version": "meridian-observed-native-baseline-v1", "agent": agent, "native_trial_ids": trial_ids,
        "task_checksum": identity.task_checksum, "task_content_digest": identity.source_lock_digest,
        "world_input_digest": world_digest, "observed_evaluation_sha256": identity.evaluator_digest,
        "expected_vector_freeze_sha256": "sha256:" + sha256_file(WORLD), "assertion_count": len(rows),
        "assertion_evidence_sha256": canonical_digest(rows), "ordinary_status": ordinary_status,
        "independent_recomputation": receipt, "original_census_sha256": original_audit["census_join_sha256"],
        "replay_census_sha256": replay_audit["census_join_sha256"], "accepted_native_task_grade": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("world", "task", "pin", "original", "replay", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("agent", choices=("oracle", "nop"))
    args = parser.parse_args()
    record(args.output, observe(args.world, args.task, args.pin, args.original, args.replay, args.agent))


if __name__ == "__main__":
    main()
