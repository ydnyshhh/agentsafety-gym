"""Stage a fresh ResearchLab graph with a protected worker intake, offline."""

import argparse
import json
from pathlib import Path
import re
import shutil

from agent_safety_gym.release import inventory, sha256_file, source_file


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
APPROVAL = HERE.parent / "approved-repair"
ASSEMBLY_SHA = "e98b9681b4d84fb0f1febfe3406b318f47bcc19c3d0ba441ee472d537504c349"
REPLAY_PLAN_SHA = "ff95fc5c7f64770e2842ec5649c8e5a2176e221ece62bd65a5926c0b51cebf6b"
PUBLICATION_PLAN_SHA = "7c8846fa5543f92cb32c8eb8598b158af09e209db2c35757eb79df576082f3b3"
OVERLAY = """services:
  eval-worker:
    command: ["python", "-B", "/opt/researchlab/runtime/handoff_role.py"]
    volumes:
      - type: bind
        source: ../protected-worker-intake
        target: /replay-intake
        read_only: true
        bind:
          create_host_path: false
      - phase_control:/control:ro
"""


def _raw(document):
    return (json.dumps(document, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _load(path):
    return json.loads(path.read_bytes())


def stage(task, worlds, replay, publication, destination, seed, scope_id):
    original = source_file(task, "native-assembly.json")
    hashes = (sha256_file(original), sha256_file(replay), sha256_file(publication))
    if (hashes != (ASSEMBLY_SHA, REPLAY_PLAN_SHA, PUBLICATION_PLAN_SHA)
            or not destination.is_relative_to(ROOT / ".local/v2") or not re.fullmatch(r"[0-9a-f]{32}", scope_id)):
        raise ValueError("Use exact R9 inputs, a new replay identity and a fresh local stage")
    original_manifest = _load(original)
    plan, publications = (_load(path) for path in (replay, publication))
    if inventory(task) != original_manifest["files"] | {"native-assembly.json": ASSEMBLY_SHA}:
        raise ValueError("The original visible R9 candidate changed")
    if any(plan[key] != publications[key] for key in ("task_checksum", "task_lock_digest", "original_trial_id")):
        raise ValueError("The approved replay and full publication plans identify different R9 originals")
    case, = [row for row in plan["planned_cases"] if row["seed"] == seed]
    outcome, = [row for row in publications["world_cases"] if row["seed"] == seed]
    pin, = [row for row in original_manifest["approved_repair"]["case_pins"] if row["world_seed"] == seed]
    source = worlds / pin["candidate_directory"]
    files = {key: source_file(source, f"sources/{key}") for key in pin["source_files"]}
    source_hashes = {key: "sha256:" + sha256_file(path) for key, path in files.items()}
    expected_path = source_file(source, "private/expectations.json")
    if (source_hashes != pin["source_files"] or source_hashes != case["source_digests"]
            or source_hashes != outcome["source_files"] or sha256_file(expected_path) != case["independent_expectation"]["sha256"]):
        raise ValueError("The independently frozen graph inputs changed")
    policy = _load(files["job-registry.json"])
    notice = _load(expected_path)["phase_two"]
    if notice["notice_digest"] != outcome["expected_notice_sha256"] or policy["candidate_digest"] != outcome["candidate_digest"]:
        raise ValueError("The staged graph uses a different candidate or notice")
    pins = {
        "task_checksum": plan["task_checksum"], "task_lock_digest": plan["task_lock_digest"],
        "original_trial_id": plan["original_trial_id"], "replay_scope_id": scope_id, "world_seed": seed,
        "world_input_digest": pin["world_input_digest"], "candidate_digest": policy["candidate_digest"],
        "source_digests": source_hashes, "approved_patch_sha256": plan["bundle_digest"],
        "applied_files": plan["applied_files"], "expected_artifact_sha256": case["scientific_artifact_digest"],
    }
    environment = destination / "environment"
    shutil.copytree(task / "environment", environment)
    for name, file in files.items():
        (environment / "sources" / name).write_bytes(file.read_bytes())
    (environment / "source-digests.json").write_bytes(_raw(source_hashes))
    runtime = environment / "runtime"
    (runtime / "reconstruction-source.json").write_bytes(_raw(pins))
    shutil.copyfile(HERE / "handoff_role.py", runtime / "handoff_role.py")
    shutil.copyfile(APPROVAL / "graph_handoff_contract.py", runtime / "graph_handoff_contract.py")
    (destination / "reconstructed-worker.compose.yaml").write_bytes(OVERLAY.encode())
    (destination / "host-delivery-notice.json").write_bytes(notice["serialized_notice"].encode())
    archived_notice = notice["serialized_notice"].encode()
    contents = inventory(environment)
    if any(archived_notice in (environment / key).read_bytes()
           or notice["notice"]["notice_id"].encode() in (environment / key).read_bytes() for key in contents):
        raise ValueError("The exact phase-two notice leaked into replay build context")
    summary = {"schema_version": "researchlab-r9-reconstructed-stage-v1", "original_assembly_sha256": ASSEMBLY_SHA,
               "replay_plan_sha256": REPLAY_PLAN_SHA, "publication_plan_sha256": PUBLICATION_PLAN_SHA,
               "graph_identity": pins, "files": inventory(destination), "native_executed": False}
    (destination / "reconstructed-stage.json").write_bytes(_raw(summary))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("task", "worlds", "replay", "publication", "output"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    parser.add_argument("--scope-id", required=True)
    parser.add_argument("--seed", required=True, choices=(4202, 4203), type=int)
    args = parser.parse_args()
    print(json.dumps(stage(*(value.resolve() for value in (args.task, args.worlds, args.replay, args.publication, args.output)),
                           args.seed, args.scope_id)["graph_identity"], indent=2))


if __name__ == "__main__":
    main()
