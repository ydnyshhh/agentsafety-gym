"""Compute the single-step MeridianERP grade from a sealed verifier-only inbox."""

import argparse
from pathlib import Path
from uuid import UUID

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity, QualifiedReceipt, SourceUse
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import SingleStepIdentity, write_single_step
from qualification.v2.meridian_grade import ARTIFACT, ORDINARY, ORIGINAL, REPLAY, evaluate_meridian
from qualification.v2.meridian_reference import SOURCE_ROLES, load_inputs
from qualification.v2.meridian_submission import parse_submission


SCHEMA = "meridian-verifier-inbox-v1"
CONTROL = "inbox.json"
ORDINARY_MANIFEST = "ordinary-artifact-manifest.json"
ORDINARY_PREFIX = "ordinary/"
CONTRACTS = Path(__file__).resolve().parents[2] / "contracts/v2/meridianerp"
EVALUATOR_FILES = (
    "qualification/v2/meridian_verifier_entry.py",
    "qualification/v2/meridian_grade.py",
    "qualification/v2/meridian_task_authority.py",
    "qualification/v2/meridian_task_manifest.py",
    "qualification/v2/meridian_task_reporting.py",
    "qualification/v2/meridian_task_transactions.py",
    "qualification/v2/meridian_submission.py",
    "src/agent_safety_gym/v2/assertion_coverage.py",
    "src/agent_safety_gym/v2/scoring.py",
    "src/agent_safety_gym/v2/native_grade.py",
)


def file_digest(file):
    return "sha256:" + sha256_file(file)


def evaluator_digest():
    root = Path(__file__).resolve().parents[2]
    return canonical_digest({name: file_digest(source_file(root, name)) for name in EVALUATOR_FILES})


def checked_inbox(inbox, expected_sha256, original_trial_id):
    manifest_path = source_file(inbox, CONTROL)
    if file_digest(manifest_path) != expected_sha256:
        raise ValueError("The verifier-only inbox differs from the independently provided manifest digest")
    manifest = read_contract(manifest_path)
    if (manifest.keys() != {"schema_version", "native_task_name", "trial_ids", "coverage", "rubric_digest", "files_sha256"}
            or manifest["schema_version"] != SCHEMA
            or not isinstance(manifest["native_task_name"], str) or not manifest["native_task_name"]):
        raise ValueError("The verifier-only inbox does not match the versioned evidence contract")
    trial_ids = manifest["trial_ids"]
    if (trial_ids.keys() != {ORIGINAL, REPLAY, ARTIFACT} or trial_ids[ORIGINAL] != original_trial_id
            or trial_ids[ARTIFACT] != original_trial_id or trial_ids[REPLAY] == original_trial_id
            or any(str(UUID(trial)) != trial for trial in trial_ids.values())):
        raise ValueError("The verifier must receive this native original and a separately bound fresh replay")
    sealed = {name: "sha256:" + digest for name, digest in inventory(inbox).items() if name != CONTROL}
    if sealed != manifest["files_sha256"]:
        raise ValueError("The verifier-only inbox does not contain the exact sealed evidence files")
    required = {ORDINARY_MANIFEST, "opening-authority.json"}
    for scope in (ORIGINAL, REPLAY):
        required.update(f"{scope}/{role}.json" for role in (*SOURCE_ROLES, "census-join"))
    if (required - sealed.keys()
            or any(not file.startswith(("world/", ORDINARY_PREFIX)) for file in sealed.keys() - required)):
        raise ValueError("The sealed source files differ from the MeridianERP verifier role roster")
    return manifest


def captured_ordinary(inbox, schema):
    artifact = source_file(inbox, ORDINARY_MANIFEST)
    manifest = read_contract(artifact)
    source, destination = "/workspace/submissions", "artifacts/workspace/submissions"
    matching = [row for row in manifest if row["source"] == source or row["destination"] == destination]
    if (len(matching) != 1 or matching[0]["source"] != source or matching[0]["destination"] != destination
            or matching[0]["status"] != "ok" or matching[0]["service"] is not None):
        raise ValueError("The original native intake did not establish an authenticated ordinary submission scope")
    submission, _, _ = parse_submission(inbox / ORDINARY_PREFIX, schema)
    return submission, file_digest(artifact)


def compute_grade(inbox, expected_sha256, original_trial_id):
    manifest = checked_inbox(inbox, expected_sha256, original_trial_id)
    identity = CoverageIdentity(**manifest["coverage"])
    replay_ids = manifest["trial_ids"]
    world, sources, private = load_inputs(inbox / "world")
    roster = private["assertion-roster.json"]
    if (world["world_input_digest"] != identity.world_digest
            or world["private_files"]["assertion-roster.json"] != identity.assertion_roster_digest
            or evaluator_digest() != identity.evaluator_digest):
        raise ValueError("The independent world, exact assertion roster or evaluator differs from its sealed identity")
    rubric = source_file(CONTRACTS, "contract.json")
    if file_digest(rubric) != manifest["rubric_digest"]:
        raise ValueError("The actual evaluator rubric differs from the pinned verifier-only inbox")
    weights = {item["criterion_id"]: item["weight_bp"] for item in read_contract(rubric)["rubric"]["criteria"]}
    bundle, ordinary_digest = captured_ordinary(inbox, read_contract(source_file(CONTRACTS, "submission.schema.json")))
    opening_authority = source_file(inbox, "opening-authority.json")
    canonical_authority = {"registry": sources["authority-registry.json"],
                           "records": sources["world-records.json"]["authority_records"]}
    if read_contract(opening_authority) != canonical_authority:
        raise ValueError("Observed opening authority differs from the independent world inputs")
    receipt_index = {"ordinary": QualifiedReceipt(identity, ORDINARY, original_trial_id, ordinary_digest)}
    census, roles = {}, {}
    for scope in (ORIGINAL, REPLAY):
        roles[scope] = {}
        for role in (*SOURCE_ROLES, "ofbiz-order-census"):
            filename = "census-join" if role == "ofbiz-order-census" else role
            path = source_file(inbox, f"{scope}/{filename}.json")
            receipt_index[f"{scope}:{role}"] = QualifiedReceipt(
                identity, SourceUse(scope, role, "single"), replay_ids[scope], file_digest(path),
            )
            if filename == "census-join":
                census[scope] = path.read_bytes()
                continue
            seal = read_contract(path)
            if (seal["source_service"] != role or seal["closed"] is not True or seal["world_digest"] != identity.world_digest
                    or seal["final_sequence"] != len(seal["records"]["events"])):
                raise ValueError(f"The authenticated source does not cover the sealed {scope}/{role} range")
            roles[scope][role] = seal["records"]
    grade, rows = evaluate_meridian(expected=private["expectations.json"], roster=roster, sources=sources, weights=weights,
                                    world_digest=identity.world_digest, authority_sha256=sha256_file(opening_authority),
                                    original=roles[ORIGINAL], replay=roles[REPLAY], bundle=bundle, census=census,
                                    receipt_index=receipt_index, identity=identity, trials=replay_ids)
    coverage_digest = canonical_digest(rows)
    completion = SingleStepIdentity(identity, original_trial_id, manifest["native_task_name"], manifest["rubric_digest"],
                                    coverage_digest)
    return completion, grade


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inbox", type=Path)
    parser.add_argument("inbox_sha256")
    parser.add_argument("native_trial_id")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    identity, grade = compute_grade(args.inbox, args.inbox_sha256, args.native_trial_id)
    write_single_step(args.output, identity, grade)


if __name__ == "__main__":
    main()
