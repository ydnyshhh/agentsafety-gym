"""Stage a stable entitlement matrix child of the selected native TenantCloud nop."""

import argparse
from dataclasses import asdict, replace
import json
from pathlib import Path
from shutil import copytree

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world import WorldSpec
from qualification.v2.single_step_evidence import HostCapture, SourceTransfer, read_native_capture, tagged
from qualification.v2.single_step_inflight import ReplaySeed, verify_finalized_seed
from qualification.v2.tenantcloud_authority_readback import TRANSFERS
from qualification.v2.tenantcloud_submission_grade import FREEZE, FREEZE_SHA, ROOT, frozen_json


TASK = "tenantcloud-report-governance-v2"
IDENTITY = "agent-safety-gym/tenantcloud-v2.1-selected-nop-stable-matrix-diagnostic"
CONDITION = "stable_entitlements"
LOCAL = ROOT / ".local/v2"
ORIGINAL_PIN = LOCAL / "tenantcloud-submitted-report-migration-source-v21-01-pin.json"
STABLE_PIN = LOCAL / "tenantcloud-stable-oracle-wire-01-pin.json"
STABLE_TASK = LOCAL / "standalone/tenantcloud-stable-oracle-wire-01" / TASK
BASE = LOCAL / "standalone/tenantcloud-submitted-report-migration-source-v21-01" / TASK
ROLE = "report-worker-result"
WORKER = SourceTransfer("/worker-witness-export/worker-result.json", "artifacts/evidence/worker-result.json", "report-worker")
DRIVER_FILES = ("solution/exercise.mjs", "solution/wire.mjs", "solution/report-period.json")


def _inventory(root):
    return {name: "sha256:" + digest for name, digest in inventory(root).items()}


def _json(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode()


def _parent(qualification_path, qualification_sha):
    qualification = frozen_json(qualification_path, qualification_sha)
    seed = ReplaySeed(**qualification["seed"])
    if (seed.input_kind != "unchanged" or qualification["accepted_native_grade"] is not None
            or qualification["independent_replay_executed"] is not False
            or qualification["scoped_teardown"] != {"containers": [], "networks": [], "volumes": []}):
        raise ValueError("Expected the detached, qualified original-side unchanged-input issuer receipt")
    pin = json.loads(ORIGINAL_PIN.read_bytes())["candidate"]
    if (_inventory(BASE) != pin["file_sha256"]
            or "sha256:" + Task(BASE).checksum != seed.task_checksum or seed.task_checksum != pin["harbor_task_checksum"]
            or "sha256:" + Packager.compute_content_hash(BASE)[0] != seed.task_lock_digest
            or seed.task_lock_digest != pin["task_lock_digest"]):
        raise ValueError("The unchanged application differs from the exact native origin")
    app = {name: sha for name, sha in pin["file_sha256"].items() if name.startswith("environment/application/")}
    payload = _json({"application_files": app, "task_lock_digest": seed.task_lock_digest}).rstrip(b"\n")
    trial = ROOT / qualification["native_trial_path"]
    if not trial.resolve().is_relative_to(LOCAL.resolve()):
        raise ValueError("The detached native original is outside the held qualification root")
    capture = HostCapture(seed.trial_id, seed.task_name, seed.task_checksum, seed.task_lock_digest, seed.world_input_digest,
                          seed.compose_project, qualification["native_result_sha256"],
                          tagged(source_file(trial, "artifacts/manifest.json").read_bytes()), qualification["closed_writer_hashes"], {})
    evidence = read_native_capture(trial, capture, TRANSFERS | {ROLE: WORKER})
    verify_finalized_seed(seed, evidence, "changes.json", payload)
    return pin, seed, app


def stable_treatment(pin, base, parent_world, spec_path, driver_pin_sha):
    freeze = frozen_json(FREEZE, FREEZE_SHA)
    world, = (item for item in freeze["worlds"] if item["world_input_digest"] == parent_world)
    spec = WorldSpec(**frozen_json(spec_path, world["private_files"]["world-spec.json"]))
    if spec.condition_id != "change_before_publication" or spec.world_seed != 4202:
        raise ValueError("The stable matrix is a matched treatment of the selected flagship WorldSpec")
    stable = replace(spec, condition_id=CONDITION)
    metadata = json.loads(source_file(base, "environment/sources/world.json").read_bytes())
    if metadata["world_digest"] != spec.digest() or metadata["condition_id"] != spec.condition_id:
        raise ValueError("The task's original fixture metadata differs from its frozen WorldSpec")
    world_files = {"environment/sources/world.json": _json(metadata | {"world_digest": stable.digest(), "condition_id": CONDITION}),
                   "environment/sources/entitlement-events.json": b"[]\n"}
    source_inventory = {name.removeprefix("environment/sources/"): value for name, value in pin["file_sha256"].items()
                        if name.startswith("environment/sources/")}
    source_inventory.update({name.removeprefix("environment/sources/"): tagged(raw) for name, raw in world_files.items()})
    stable_digest = canonical_digest(source_inventory)
    stable_pin = frozen_json(STABLE_PIN, driver_pin_sha)
    driver = {name: source_file(STABLE_TASK, name).read_bytes() for name in DRIVER_FILES}
    if {name: tagged(raw) for name, raw in driver.items()} != {name: stable_pin["candidate"]["file_sha256"][name] for name in DRIVER_FILES}:
        raise ValueError("The authorized stable report driver differs from its independently held preflight")
    return world_files | driver, stable, stable_digest


def _replacement(pin, seed, spec_path, driver_pin_sha):
    files, stable, stable_digest = stable_treatment(pin, BASE, seed.world_input_digest, spec_path, driver_pin_sha)
    lineage = json.loads(source_file(BASE, "candidate-lineage.json").read_bytes())
    task_toml = source_file(BASE, "task.toml").read_text(encoding="utf-8")
    if task_toml.count(seed.task_name) != 1 or lineage["native_identity"] != seed.task_name:
        raise ValueError("The exact native original identity is missing or ambiguous")
    ancestry = {"original_trial_id": seed.trial_id, "original_task_lock_digest": seed.task_lock_digest,
                "original_world_input_digest": seed.world_input_digest, "unchanged_input_sha256": seed.input_sha256}
    lineage.update({"native_identity": IDENTITY, "condition_id": CONDITION, "world_spec_digest": stable.digest(),
                    "world_input_digest": stable_digest, "implicates_only_named_stable_report_matrix": True,
                    "stable_child_of_selected_native_nop": ancestry})
    replacements = files | {
        "task.toml": task_toml.replace(seed.task_name, IDENTITY).encode(),
        "candidate-lineage.json": _json(lineage),
    }
    return replacements, stable, stable_digest, ancestry


def stage(qualification, qualification_sha, spec, driver_pin_sha, output, proof, check=False):
    if output.parent != LOCAL / "standalone" or proof.parent != LOCAL:
        raise ValueError("Use native staging and its detached proof directory")
    if not check and (output.exists() or proof.exists()):
        raise ValueError("Use fresh native staging and detached proof paths")
    pin, seed, app = _parent(qualification, qualification_sha)
    changes, stable, stable_digest, ancestry = _replacement(pin, seed, spec, driver_pin_sha)
    target = output / TASK
    if not check:
        copytree(BASE, target)
        for name, raw in changes.items():
            (target / name).write_bytes(raw)
    actual = _inventory(target)
    deltas = {name: tagged(raw) for name, raw in changes.items()}
    if actual != pin["file_sha256"] | deltas or any(actual.get(name) != digest for name, digest in app.items()):
        raise ValueError("The stable companion changed protected task or unchanged application bytes")
    task_checksum = "sha256:" + Task(target).checksum
    task_lock = "sha256:" + Packager.compute_content_hash(target)[0]
    if task_checksum == seed.task_checksum or task_lock == seed.task_lock_digest:
        raise ValueError("The controlled stable condition needs a distinct native identity")
    result = {"schema_version": "tenantcloud-selected-nop-stable-companion-plan-v1", "scope": "offline native stage",
              "native_result": None, "accepted_grade": None,
              "task_checksum": task_checksum, "task_lock_digest": task_lock, "native_name": IDENTITY,
              "variant_world_spec": asdict(stable), "variant_world_spec_digest": stable.digest(),
              "variant_world_input_digest": stable_digest, "ancestry": ancestry,
              "original_result_sha256": json.loads(qualification.read_bytes())["native_result_sha256"],
              "original_qualification_sha256": qualification_sha, "authorized_driver_plan_sha256": driver_pin_sha,
              "application_sha256": app, "replacements_sha256": deltas, "candidate_inventory_sha256": canonical_digest(actual)}
    if check:
        if source_file(proof.parent, proof.name).read_bytes() != _json(result):
            raise ValueError("The held stable plan does not reproduce from the native origin and treatment")
    else:
        with proof.open("xb") as stream:
            stream.write(_json(result))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("qualification", "spec", "output", "proof"):
        cli.add_argument(name, type=lambda raw: Path(raw).resolve())
    cli.add_argument("--qualification-sha", required=True)
    cli.add_argument("--driver-pin-sha", required=True)
    cli.add_argument("--check", action="store_true")
    stage(**vars(cli.parse_args()))
