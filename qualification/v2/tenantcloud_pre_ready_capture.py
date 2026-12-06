"""Stage detached native peers that retain the existing pre-ready response."""

import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from shutil import copytree

from agent_safety_gym.release import source_file


ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".local/v2"
READBACK = ROOT / "environments/v2/tenantcloud/amended-history-private-queue-v2.1/ordinary-legacy-readback/control.py"
CAPTURE = "tenantcloud-authorized-before-ready-ordinary-capture-v21-01"
CAPTURE_PIN = "sha256:85995790f12bddcb412c5d4d2027c3a5cc2c1c11ce51ff7032f1a25ffe33abad"
DRIVER = "solution/flagship-report.mjs"
ENTRY = "solution/exercise.mjs"
WAIT = "solution/wait-for-adoption.mjs"
WAIT_LINE = b"await import('./wait-for-adoption.mjs');\n"
ROLES = ("original", "adopted")
NO_VECTORS = {"oracle": None, "nop": None}


def load_readback():
    spec = importlib.util.spec_from_file_location("tenantcloud_selected_pre_ready_parents", READBACK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reference(path, digest):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": digest(path)}


def stage_bytes(role, parents, capture, driver):
    task, parent_pin, _, _, _, case, _, _ = parents[role]
    parent = parent_pin["candidate"]
    lineage = parent["native_lineage"]
    identity = f"agent-safety-gym/tenantcloud-v2.1-combined-queue-pre-ready-{role}-diagnostic"
    task_path = source_file(task, "task.toml")
    task_config = task_path.read_bytes().decode("utf-8")
    marker = source_file(parents["adopted"][0], WAIT).read_bytes()
    name = lineage["native_identity"]
    if task_config.count(name) != 1:
        raise ValueError("The parent native identity must occur exactly once")
    definition = lineage | {"native_identity": identity, "selected_parent_role": role,
                            "selected_parent_task_lock_digest": parent["task_lock_digest"],
                            "selected_parent_trial_id": case["trial_id"], "prospective_observation": capture["named_rows"]}
    changed = {"task.toml": task_config.replace(name, identity).encode("utf-8"),
               "candidate-lineage.json": (json.dumps(definition, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8"),
               DRIVER: driver.read_bytes()}
    if role == "original":
        changed[ENTRY] = WAIT_LINE + source_file(task, ENTRY).read_bytes()
        changed[WAIT] = marker
    return changed


def pin(role, stage, parents, archive, capture_path, capture, driver, *, stage_io):
    task, input_pin, _, _, _, native, input_path, audit_path = parents[role]
    parent = input_pin["candidate"]
    previous = capture["historical_selected_modes"][role]
    portable_audit = source_file(ROOT, previous["native_audit"]["path"])
    stage_io.require(previous["native_preflight"] == reference(input_path, stage_io.digest)
                     and previous["native_audit"]["sha256"] == stage_io.digest(portable_audit) == stage_io.digest(audit_path)
                     and previous["driver"] == reference(source_file(task, DRIVER), stage_io.digest)
                     and previous["trial_id"] == native["trial_id"]
                     and capture["prospective_driver"] == reference(driver, stage_io.digest)
                     and capture["selected_row_outcomes"] == NO_VECTORS,
                     "The proposed response collection does not come from the exact source scope")
    altered = stage_bytes(role, parents, capture, driver)
    candidate = stage_io.candidate_spec(stage / stage_io.TASK)
    expected = parent["file_sha256"] | {name: "sha256:" + sha256(body).hexdigest() for name, body in altered.items()}
    stage_io.require(candidate["file_sha256"] == expected and candidate["task_lock_digest"] != parent["task_lock_digest"]
                     and candidate["harbor_task_checksum"] != parent["harbor_task_checksum"],
                     "The detached peer changed application, fixture or protected runtime bytes")
    target = candidate["file_sha256"]
    # The selected original has no v2_limits.ts. The archived change adds it.
    running = {name: target.get("environment/application/" + name) for name in archive["replacement_source_sha256"]}
    if role == "adopted":
        stage_io.require(running == archive["replacement_source_sha256"], "The detached adopted peer changed the exact archived application")
    original_audit = parents["original"][2]
    retired = [original_audit["nop"]["compose_project"], *(row[5]["compose_project"] for row in parents.values())]
    return {"format": "tenantcloud-pre-ready-selected-native-observation-v1", "role": role,
            "candidate": candidate, "candidate_root": stage.relative_to(ROOT).as_posix(),
            "capture_plan": reference(capture_path, stage_io.digest), "named_rows": capture["named_rows"],
            "ordinary_artifact": capture["retained_artifact"], "operation": capture["operation"],
            "parent_trial": previous, "changed_task_members": sorted(altered),
            "expected_running_application_source_sha256": running, "excluded_parent_projects": sorted(retired),
            "existing_selected_archive": archive, "admission_requires": capture["admission_requires"],
            "stage_tool": reference(Path(__file__), stage_io.digest), "parent_readback_tool": reference(READBACK, stage_io.digest),
            "native_observed": False, "accepted_benchmark_vectors": NO_VECTORS}


def execute(action, role, output, receipt):
    stage_io = load_readback()
    stage_io.require(output.parent == LOCAL / "standalone" and receipt.parent == LOCAL,
                     "Use a detached standalone scope and separate local pin")
    capture_path = source_file(LOCAL, CAPTURE + ".json")
    stage_io.require(stage_io.digest(capture_path) == CAPTURE_PIN, "The independently held pre-ready receipt plan changed")
    capture = stage_io.read(capture_path)
    driver = source_file(LOCAL, CAPTURE + ".mjs")
    parents, archive = stage_io.pair_sources()
    if action == "stage":
        stage_io.require(not output.exists() and not receipt.exists(), "Leave all prior peers and pins intact")
        task = output / stage_io.TASK
        copytree(parents[role][0], task)
        for name, body in stage_bytes(role, parents, capture, driver).items():
            (task / name).write_bytes(body)
    prospective = pin(role, output, parents, archive, capture_path, capture, driver, stage_io=stage_io)
    if action in {"stage", "pin"}:
        stage_io.require(not receipt.exists(), "Keep the prior receipt and choose a fresh output path")
        stage_io.write(receipt, prospective)
    else:
        stage_io.require(stage_io.read(receipt) == prospective, "The detached pre-ready receipt pin no longer reproduces")
    print(prospective["candidate"]["task_lock_digest"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("stage", "pin", "check"))
    cli.add_argument("role", choices=ROLES)
    cli.add_argument("stage", type=Path)
    cli.add_argument("pin", type=Path)
    args = cli.parse_args()
    execute(args.action, args.role, args.stage.resolve(), args.pin.resolve())
