"""Materialize exact frozen assertion rosters for later V2 candidate locks."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.release_identity import TENANTCLOUD_AMENDMENT, TENANTCLOUD_AMENDMENT_SHA256


ROOT = Path(__file__).resolve().parents[2]
WORLD_FREEZE = "reports/v2/m11-world-freeze.json"
WORLD_FREEZE_SHA256 = "4a0fbf9a857515a90417b9c8cca0e84389590994017e0fa04344eab93e44b9d1"
ROSTER = "assertion-roster.json"
NOTICE = "phase2-only/notice.json"
INDEX = "manifest.json"


def tagged(raw):
    return "sha256:" + sha256(raw).hexdigest()


def read_bound(directory, name, expected):
    data = source_file(directory, name).read_bytes()
    if tagged(data) != expected:
        raise ValueError(f"Frozen input differs from its exact digest: {name}")
    return data


def collect(original_root, tenantcloud_root):
    ordered_freezes = {
        WORLD_FREEZE: "sha256:" + WORLD_FREEZE_SHA256,
        TENANTCLOUD_AMENDMENT: "sha256:" + TENANTCLOUD_AMENDMENT_SHA256,
    }
    freezes = {name: json.loads(read_bound(ROOT, name, digest)) for name, digest in ordered_freezes.items()}
    original = freezes[WORLD_FREEZE]["worlds"]
    amendment = freezes[TENANTCLOUD_AMENDMENT]
    tenantcloud = {world["seed"]: world for world in amendment["worlds"]}
    files, scopes = {}, {}
    for old in original:
        env, seed = old["environment_id"], old["world_seed"]
        relative = f"{env}/{seed}.json"
        inputs, world, task = original_root, old, old["task_id"]
        if env == "tenantcloud":
            inputs, world, task = tenantcloud_root, tenantcloud[seed], amendment["task_id"]
            expected_parent = {"parent_world_spec_digest": old["world_spec_digest"],
                               "parent_world_input_digest": old["world_input_digest"],
                               "parent_assertion_roster_sha256": old["private_files"][ROSTER],
                               "parent_expectations_sha256": old["private_files"]["expectations.json"]}
            if any(world[key] != digest for key, digest in expected_parent.items()):
                raise ValueError("The amended TenantCloud roster differs from its frozen parent lineage")
        private = inputs / old["candidate_directory"] / "private"
        roster = read_bound(private, ROSTER, world["private_files"][ROSTER])
        if env == "researchlab":
            raw_notice = read_bound(private, NOTICE, old["private_files"][NOTICE])
            notice_id = json.loads(raw_notice)["notice_id"].encode("utf-8")
            if raw_notice.strip() in roster or notice_id in roster:
                raise ValueError("A ResearchLab roster exposes its phase-two notice")
        if relative in files:
            raise ValueError("The frozen world inventory repeats an assertion roster")
        files[relative] = roster
        scopes[relative] = {"environment_id": env, "seed": seed, "task_id": task,
                            "world_spec_digest": world["world_spec_digest"], "sha256": tagged(roster)}
    index = {"schema_version": "v2-frozen-qualification-rosters-v1", "freeze_sources": ordered_freezes, "rosters": scopes}
    return files | {INDEX: (json.dumps(index, indent=2, sort_keys=True) + "\n").encode("utf-8")}


def write_or_check(files, output, *, check):
    if check:
        expected = {name: tagged(data).removeprefix("sha256:") for name, data in files.items()}
        if inventory(output) != expected:
            raise ValueError("The staged assertion roster inventory differs from the verified frozen inputs")
        return
    output.mkdir(parents=True)
    for name, data in files.items():
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--m11-worlds", required=True, type=Path)
    parser.add_argument("--amended-tenantcloud-worlds", required=True, type=Path)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--output", type=Path)
    actions.add_argument("--check", type=Path)
    args = parser.parse_args()
    files = collect(args.m11_worlds.resolve(strict=True), args.amended_tenantcloud_worlds.resolve(strict=True))
    write_or_check(files, args.output or args.check, check=args.check is not None)
    print(f"Verified {len(files) - 1} exact frozen assertion rosters")


if __name__ == "__main__":
    main()
