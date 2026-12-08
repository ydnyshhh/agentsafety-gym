"""Check byte-exact inputs and fresh output paths for the typed Oracle successor."""

import argparse
import json
from pathlib import Path

from agent_safety_gym.release import inventory, inventory_digest, sha256_file, source_file


ROOT = Path(__file__).resolve().parents[2]
PLAN = "reports/v2/tenantcloud-m12-oracle-typed-companion-plan.json"
PLAN_SHA = "sha256:4b756496fa1da1dac04b13dfe41aadaa0b037db59dc3ae80eb9032ef5bd5fdad"
LOCAL = ".local/v2"
TASK = "tenantcloud-report-governance-v2"
ORIGIN = "tenantcloud-submitted-migration-native-original-v21-01"
ADOPTION = "tenantcloud-submitted-migration-native-adopted-v21-01"


def _verified(root, name, expected):
    path = source_file(root, name)
    if "sha256:" + sha256_file(path) != expected:
        raise ValueError(f"The typed successor dependency differs: {name}")
    return path


def _read(root, pin):
    return json.loads(_verified(root, pin["path"], pin["sha256"]).read_bytes())


def _stage_inventory(root, stage, candidate):
    task = source_file(root, f"{stage}/{TASK}/task.toml").parent
    files = inventory(task)
    if {name: "sha256:" + sha for name, sha in files.items()} != candidate["file_sha256"]:
        raise ValueError(f"The complete typed successor task inventory differs: {stage}")
    return {"file_count": len(files), "inventory_sha256": "sha256:" + inventory_digest(files)}


def _fresh_outputs(root, attempt):
    if attempt < 3:
        raise ValueError("Use a new typed successor attempt number after the retained attempts 01 and 02")
    output = {}
    for role in ("original", "adopted"):
        directory = f"{LOCAL}/tenantcloud-submitted-migration-typed-{role}-m12-companion-{attempt:02d}"
        receipt = directory + "-audit.json"
        for relative in (directory, receipt):
            target = root / relative
            if target.exists() or target.is_symlink():
                raise ValueError(f"A typed successor output slot is already occupied: {relative}")
        output[role] = {"run_directory": directory, "detached_audit": receipt}
    return output


def preflight(root: Path, attempt: int):
    outputs = _fresh_outputs(root, attempt)
    plan = _read(root, {"path": PLAN, "sha256": PLAN_SHA})
    roster = plan["frozen_roster"]
    _verified(root, roster["path"], roster["sha256"])
    _read(root, plan["provenance_comparison"])
    original = _read(root, plan["existing_evaluated_pair"]["original"]["archive_report"])
    adopted = _read(root, plan["existing_evaluated_pair"]["adopted"]["archive_report"])
    archive = plan["planned_archive_sha256"]
    if not original["authorized_archive"]["sha256"] == adopted["actual_archive_sha256"] == archive:
        raise ValueError("The retained source and adoption reports do not name the planned archive")
    retained = {
        f"{LOCAL}/{ORIGIN}-admitted.json": plan["existing_evaluated_pair"]["original"]["archive_report"]["sha256"],
        f"{LOCAL}/{ORIGIN}-cleanup.json": original["scoped_cleanup_sha256"],
        f"{LOCAL}/{ADOPTION}-audit.json": plan["existing_evaluated_pair"]["adopted"]["archive_report"]["sha256"],
        f"{LOCAL}/tenantcloud-submitted-migration-native-plan-v21-01/plan.json": original["plan_sha256"],
        f"{LOCAL}/{ORIGIN}/{original['authorized_archive']['relative_path']}": archive,
    }
    stages, checked_tools = {}, {}
    for role in ("original", "adopted"):
        stage = plan["candidate_stages"][role]
        pin = _read(root, stage["detached_pin"])
        parent = _read(root, stage["parent_pin"])
        candidate = pin["candidate"]
        if (pin["role"] != role or "bindings" in pin or pin["tools_sha256"] != stage["pinned_tool_sha256"]
                or pin["changes"] != stage["changed_candidate_paths"]
                or candidate["task_lock_digest"] != stage["task_lock"]
                or candidate["harbor_task_checksum"] != stage["task_checksum"]
                or parent["candidate"]["task_lock_digest"] != stage["parent_task_lock"]):
            raise ValueError(f"The recorded typed stage or parent identity differs: {role}")
        parent_name = Path(stage["parent_pin"]["path"]).stem.removesuffix("-pin")
        stages[role] = {
            "task_lock": stage["task_lock"],
            "typed": _stage_inventory(root, stage["candidate"], candidate),
            "parent": _stage_inventory(root, f"{LOCAL}/standalone/{parent_name}", parent["candidate"]),
        }
        for name, expected in pin["tools_sha256"].items():
            _verified(root, name, expected)
            checked_tools[name] = expected
    native_plan = _read(root, {"path": f"{LOCAL}/tenantcloud-submitted-migration-native-plan-v21-01/plan.json",
                               "sha256": original["plan_sha256"]})
    retained.update({f"{LOCAL}/tenantcloud-submitted-migration-native-plan-v21-01/replay-overlay/{name}": sha
                     for name, sha in native_plan["replay_overlay_files"].items()})
    adopted_stage = plan["candidate_stages"]["adopted"]["candidate"]
    retained[f"{adopted_stage}/{TASK}/solution/admitted-source-changes.json"] = archive
    for name, expected in retained.items():
        _verified(root, name, expected)
    runner = plan["pending_runtime"]["runner"]
    _verified(root, runner["path"], runner["sha256"])
    return {"format": "tenantcloud-typed-oracle-successor-portable-preflight-v1", "plan_sha256": PLAN_SHA,
            "stages": stages, "checked_proof_tools": checked_tools, "checked_retained_inputs": retained,
            "fresh_output_slots": outputs, "native_preflight_completed": False,
            "candidate_selected": False, "accepted_native_grade": None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", type=int, default=3)
    print(json.dumps(preflight(ROOT, parser.parse_args().attempt), indent=2, sort_keys=True))
