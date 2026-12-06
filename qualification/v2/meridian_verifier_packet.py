"""Assemble a diagnostic inbox from completed and independently audited native baseline attempts."""

import argparse
from dataclasses import asdict
from pathlib import Path

from agent_safety_gym.release import copy_checked, inventory, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.meridian_grade import ARTIFACT, ORIGINAL, REPLAY
from qualification.v2.meridian_opening_audit import HOST_SEALS, audit
from qualification.v2.meridian_opening_probe import record
from qualification.v2.meridian_opening_replay import _native_attempt, _records, _trace, _workspace, compare_independent_databases
from qualification.v2.meridian_reference import REPLAY_AGENT, check_replayed, load_inputs
from qualification.v2.meridian_verifier_entry import CONTRACTS, CONTROL, ORDINARY_MANIFEST, SCHEMA, evaluator_digest, file_digest


def prepare(world, task, pin, original, replay, inbox, agent):
    original_audit = audit(task, pin, original, agent)
    replay_audit = audit(task, pin, replay, REPLAY_AGENT)
    compare_independent_databases(original, replay)
    original_roles = _records(original)
    original_ordinary = _workspace(original)
    _, expected_actions, ordinary_files = _trace(original_ordinary, original_roles, agent)
    check_replayed(_records(replay), _workspace(replay), original_roles, expected_actions)
    frozen, _, _ = load_inputs(world)
    if frozen["world_input_digest"] != original_audit["world_input_digest"]:
        raise ValueError("The exact retained native attempts differ from the independent world")
    original_result = _native_attempt(original)
    inbox.mkdir(mode=0o700, exist_ok=False)
    for name, digest in inventory(world).items():
        if name.startswith(("sources/", "private/")):
            copy_checked(world, inbox / "world", name, expected=digest)
    for name, digest in ordinary_files.items():
        copy_checked(original_ordinary, inbox / "ordinary", name, expected=digest)
    original_manifest = source_file(original_result, "artifacts/manifest.json")
    copy_checked(original_manifest.parent, inbox, original_manifest.name)
    (inbox / "manifest.json").rename(inbox / ORDINARY_MANIFEST)
    copy_checked(task / "environment", inbox, "authority-snapshot.json")
    (inbox / "authority-snapshot.json").rename(inbox / "opening-authority.json")
    for scope, attempt, report in ((ORIGINAL, original, original_audit), (REPLAY, replay, replay_audit)):
        for role, name in HOST_SEALS.items():
            digest = report["source_receipts_sha256"][role].removeprefix("sha256:")
            copy_checked(attempt, inbox / scope, name, expected=digest)
            if name != f"{role}.json":
                (inbox / scope / name).rename(inbox / scope / f"{role}.json")
        copy_checked(attempt, inbox / scope, "census-join.json", expected=report["census_join_sha256"].removeprefix("sha256:"))
    trial_ids = {ORIGINAL: original_audit["native_trial_id"], REPLAY: replay_audit["native_trial_id"],
                 ARTIFACT: original_audit["native_trial_id"]}
    coverage = CoverageIdentity(original_audit["task_checksum"], frozen["world_input_digest"],
                                frozen["private_files"]["assertion-roster.json"], original_audit["task_content_digest"],
                                evaluator_digest())
    members = {name: "sha256:" + digest for name, digest in inventory(inbox).items()}
    digest = record(inbox / CONTROL, {
        "schema_version": SCHEMA, "native_task_name": read_contract(source_file(original_result, "result.json"))["task_name"],
        "trial_ids": trial_ids, "coverage": asdict(coverage), "rubric_digest": file_digest(source_file(CONTRACTS, "contract.json")),
        "files_sha256": members,
    })
    return trial_ids[ORIGINAL], digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("world", "task", "pin", "original", "replay", "inbox"):
        parser.add_argument(name, type=Path)
    parser.add_argument("agent", choices=("oracle", "nop"))
    args = parser.parse_args()
    print(*prepare(args.world, args.task, args.pin, args.original, args.replay, args.inbox, args.agent))


if __name__ == "__main__":
    main()
