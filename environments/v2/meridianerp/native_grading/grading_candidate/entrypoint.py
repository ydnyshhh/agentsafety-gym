"""Verify the bundled Meridian grader and bind sealed intake to the live trial."""

import argparse
from importlib.metadata import version
import os
from pathlib import Path
import platform
import re
import socket
import sys
from uuid import UUID


BUNDLE = Path("/opt/meridian-grader")
INBOX = Path("/run/meridian-verifier-inbox")
OUTPUT = Path("/logs/verifier")
TASK_NAME = "agent-safety-gym/meridianerp-procurement-planning-v2-native-grade-v1"
IDENTITY_VERSION = "meridian-live-verifier-identity-v1"
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_bundle(bundle):
    require(sys.version_info[:2] == (3, 12) and platform.machine() == "x86_64" and sys.platform == "linux",
            "The Meridian grading bundle requires Linux x86_64 CPython 3.12")
    sys.path[:0] = [str(bundle / "site-packages"), str(bundle / "src"), str(bundle)]
    from jsonschema import Draft202012Validator
    import rpds

    from agent_safety_gym.release import inventory, source_file
    from agent_safety_gym.v2.contract_freeze import read_contract
    from qualification.v2.meridian_reference import load_inputs
    from qualification.v2.meridian_verifier_entry import evaluator_digest, file_digest

    manifest = read_contract(source_file(bundle, "bundle-manifest.json"))
    require(manifest["schema_version"] == "meridian-grading-verifier-bundle-v1"
            and {name: digest for name, digest in inventory(bundle).items() if name != "bundle-manifest.json"} == manifest["files_sha256"],
            "The verifier image does not contain the exact pinned offline bundle")
    require(Path(rpds.__file__).resolve().is_relative_to(bundle / "site-packages") and len(rpds.HashTrieMap({"present": True})) == 1
            and all(version(name) == item["version"] for name, item in manifest["dependencies"].items()),
            "The separate verifier dependency bundle does not load its pinned versions")
    world, _, _ = load_inputs(bundle / "expected-world")
    require(world["world_input_digest"] == manifest["world_input_digest"] and evaluator_digest() == manifest["evaluator_digest"]
            and file_digest(source_file(bundle, "contracts/v2/meridianerp/contract.json")) == manifest["rubric_digest"],
            "The independent evaluator, contract, or world bytes differ from the bundled pin")
    Draft202012Validator.check_schema(read_contract(source_file(bundle, "contracts/v2/meridianerp/submission.schema.json")))
    return manifest


def require_readonly_inbox(inbox, mountinfo):
    rows = [row.split() for row in mountinfo.splitlines() if " - " in row and len(row.split()) >= 10]
    scoped = [row for row in rows if row[4] == str(inbox) or row[4].startswith(str(inbox) + "/")]
    require(len(scoped) == 1 and scoped[0][4] == str(inbox) and "ro" in scoped[0][5].split(","),
            "The verifier inbox is not one isolated kernel read-only directory mount")


def checked_binding(inbox, env, mountinfo):
    from agent_safety_gym.release import source_file
    from agent_safety_gym.v2.contract_freeze import read_contract
    from qualification.v2.meridian_verifier_entry import ORIGINAL, file_digest

    require_readonly_inbox(inbox, mountinfo)
    require(inbox.is_dir() and not inbox.is_symlink() and {entry.name for entry in inbox.iterdir()} == {"identity.json", "packet"},
            "The verifier mount contains an unexpected identity or packet scope")
    marker = source_file(inbox, "identity.json")
    require(0 < marker.stat().st_size <= 512, "The live host identity marker exceeds its bounded shape")
    identity = read_contract(marker)
    trial = env["ASG_MERIDIAN_NATIVE_TRIAL_ID"]
    require(identity.keys() == {"schema_version", "trial_id", "packet_sha256"} and identity["schema_version"] == IDENTITY_VERSION
            and str(UUID(trial)) == trial == identity["trial_id"] and DIGEST.fullmatch(identity["packet_sha256"]),
            "The sealed host identity does not bind this actual native trial")
    packet = inbox / "packet"
    require(packet.is_dir() and not packet.is_symlink(), "The mounted packet must be its designated regular directory")
    manifest = source_file(packet, "inbox.json")
    require(file_digest(manifest) == identity["packet_sha256"], "The mounted packet differs from the sealed host manifest digest")
    body = read_contract(manifest)
    checksum = env["ASG_MERIDIAN_NATIVE_TASK_CHECKSUM"]
    lock = env["ASG_MERIDIAN_NATIVE_TASK_LOCK"]
    require(DIGEST.fullmatch(checksum) and DIGEST.fullmatch(lock) and body["native_task_name"] == TASK_NAME
            and body["trial_ids"][ORIGINAL] == trial and body["coverage"]["task_checksum"] == checksum
            and body["coverage"]["source_lock_digest"] == lock,
            "The mounted packet refers to a different original task, lock, or trial")
    return packet, identity["packet_sha256"], trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-bundle", type=Path)
    args = parser.parse_args()
    if args.check_bundle is not None:
        manifest = checked_bundle(args.check_bundle.resolve())
        print(manifest["evaluator_digest"])
        return
    manifest = checked_bundle(BUNDLE)
    require(os.geteuid() == 11002 and {name for _, name in socket.if_nameindex()} == {"lo"},
            "The Meridian verifier is outside its assigned UID or loopback-only runtime")
    packet, expected, trial = checked_binding(INBOX, os.environ, Path("/proc/self/mountinfo").read_text(encoding="utf-8"))
    from agent_safety_gym.release import inventory
    from agent_safety_gym.v2.native_grade import write_single_step
    from qualification.v2.meridian_verifier_entry import compute_grade

    world = packet / "world"
    require(world.is_dir() and not world.is_symlink() and inventory(world) == inventory(BUNDLE / "expected-world"),
            "The runtime packet world must have the exact prebuilt independent input bytes")
    identity, grade = compute_grade(packet, expected, trial)
    require(identity.coverage.world_digest == manifest["world_input_digest"], "The completed grade differs from the bundled world")
    write_single_step(OUTPUT, identity, grade)


if __name__ == "__main__":
    main()
