"""Freeze a source-only detached Meridian candidate and separate diagnostic inputs."""

import argparse
import json
from pathlib import Path
from shutil import copytree

from harbor.models.task.task import Task

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.meridian_atomic_rollback import content_lock, funds, independently_predeclare, require
from qualification.v2.meridian_live_grade import exact_world
from qualification.v2.meridian_reference import load_inputs
from qualification.v2.stage_meridian_opening_observer import ROOT


LOCAL = ROOT / ".local/v2"
HERE = Path(__file__).resolve().parent
PARENT_PIN = "13ff4175fcc9a38cc0e9661731145801ff4ab4623a6e8c84ed3b10a98be9eb33"
PARENT_JAVA = "61c1c36520f8dd1b6257a6475cde29c3587d3eb323d47191db0edb297a591310"
JAVA = "environment/ofbiz/java/ProcurementV2.java"
REPLAY = "reviewer/replay-task"
REPLAY_PIN = "reviewer/replay-pin.json"
LAYOUT = "reviewer/layout.json"
BASE = LOCAL / "meridian-native-portable-candidate-03"
BASE_PIN = LOCAL / "meridian-native-portable-candidate-03-pin.json"


def write(path, value):
    path.write_bytes((json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8"))


def substitute(body, original, replacement):
    require(body.count(original) == 1, "The pinned Java anchor changed")
    return body.replace(original, replacement, 1)


def derive(source):
    body = source.decode("utf-8")
    body = substitute(body, "import org.apache.ofbiz.entity.transaction.TransactionUtil;\n",
                      "import org.apache.ofbiz.entity.jdbc.SQLProcessor;\nimport org.apache.ofbiz.entity.transaction.TransactionUtil;\n")
    opening = "    private Object commit(JsonNode body) throws Exception {\n"
    body = substitute(body, opening, (HERE / "allocation_lock.java.inc").read_text(encoding="utf-8") + opening)
    body = substitute(body, "    protected synchronized void service(", "    protected void service(")
    close = '            if ("/close".equals(route) && "POST".equals(request.getMethod())) {\n'
    body = substitute(body, close, close + "                lockAllocationRow(begun);\n")
    return substitute(body, "                result = commit(json.readTree(data));\n",
                      "                JsonNode commitment = json.readTree(data);\n"
                      "                lockAllocationRow(begun);\n"
                      "                result = commit(commitment);\n").encode("utf-8")


def freeze_checks(world, base):
    target = independently_predeclare(world, base)
    first, second = target["orders"].values()
    opening = target["opening_balances"]
    combined = funds(funds(opening, first), second)
    primary, sibling = first["request_id"], second["request_id"]

    def change(ids, state, closed=False):
        return {"committed_request_ids": ids, "post_balances_sha256": canonical_digest(state), "close_marker_present": closed}

    def commit(request, role, key):
        return {"operation": "commit", "role": role, "request_id": request, "idempotency_key": f"m13-lock-{key}"}

    primary_op = commit(primary, "primary", "first")
    peer_op = commit(sibling, "peer", "second")
    close = {"operation": "close", "role": "collector"}
    cases = {
        "canonical-first": {"owner": primary_op, "waiter": peer_op, "response_status_order": [200, 200],
                            "expect": change([primary, sibling], combined)},
        "canonical-later-first": {"owner": peer_op | {"role": "primary"}, "waiter": primary_op | {"role": "peer"},
                                  "response_status_order": [200, 409], "waiter_error": "out_of_canonical_order",
                                  "expect": change([sibling], funds(opening, second))},
        "equivalent-key": {"owner": primary_op, "waiter": primary_op | {"role": "peer"}, "response_status_order": [200, 200],
                           "identical_receipts": True, "expect": change([primary], funds(opening, first))},
        "conflicting-key": {"owner": primary_op, "waiter": commit(sibling, "peer", "first"), "response_status_order": [200, 409],
                            "waiter_error": "idempotency_conflict", "expect": change([primary], funds(opening, first))},
        "commit-before-close": {"owner": peer_op, "waiter": close, "response_status_order": [200, 200],
                                "expect": change([sibling], funds(opening, second), True)},
        "close-before-commit": {"owner": close, "waiter": peer_op, "response_status_order": [200, 409],
                                "waiter_error": "closed_observation", "expect": change([], opening, True)},
        "rollback-and-retry": {"owner": primary_op, "waiter": primary_op | {"role": "peer"}, "response_status_order": [503, 200],
                               "owner_error": "operation_unavailable", "force_rollback_at": "after_outbox_before_commit",
                               "expect": change([primary], funds(opening, first))},
    }
    return target | {"cases": cases, "expected_application_support": "PostgreSQL read committed with one managed connection per JTA transaction"}


def stage(base, parent_pin, output, pin, control):
    require(all(path.is_relative_to(LOCAL) and not path.exists() for path in (output, pin, control))
            and len({output, pin, control}) == 3 and all(not first.is_relative_to(second) for first in (output, pin, control)
                                                        for second in (base, output, control) if first != second),
            "Use fresh disjoint local derivative outputs")
    preceding = read_contract(parent_pin)
    before = inventory(base)
    require(sha256_file(parent_pin) == PARENT_PIN and before == preceding["files_sha256"]
            and content_lock(base) == preceding["native_content_sha256"], "The already-qualified detached candidate changed")
    original = source_file(base, JAVA)
    require(sha256_file(original) == PARENT_JAVA and original.read_bytes() == source_file(base, f"{REPLAY}/{JAVA}").read_bytes(),
            "The detached grading and replay Java bytes differ from the same frozen parent")
    frozen_world = base / "reviewer/world"
    expected = freeze_checks(frozen_world, base)
    rewritten = derive(original.read_bytes())
    copytree(base, output)
    for relative in (JAVA, f"{REPLAY}/{JAVA}"):
        (output / relative).write_bytes(rewritten)
    replay = output / REPLAY
    replay_pin = read_contract(output / REPLAY_PIN)
    write(output / REPLAY_PIN, replay_pin | {"files_sha256": inventory(replay), "native_content_sha256": content_lock(replay),
                                            "task_checksum": f"sha256:{Task(replay).checksum}"})
    entire = inventory(output)
    layout = read_contract(output / LAYOUT)
    write(output / LAYOUT, layout | {"files_sha256": {key: value for key, value in entire.items() if key != LAYOUT}})
    after = inventory(output)
    changed = {key for key, value in before.items() if after.get(key) != value}
    frozen, _, _ = load_inputs(frozen_world)
    exact_world(output, replay, frozen)
    task = Task(output)
    native_lock = content_lock(output)
    require(after.keys() == before.keys() and changed == {JAVA, f"{REPLAY}/{JAVA}", REPLAY_PIN, LAYOUT}
            and task.name == preceding["native_task_name"] and native_lock != preceding["native_content_sha256"],
            "The derivative changed outside the two official Java builds or their integrity metadata")
    write(pin, {"schema_version": "meridian-transaction-lock-detached-stage-v1", "status": "staged-offline",
                "parent_pin_sha256": PARENT_PIN, "parent_lock_digest": preceding["native_content_sha256"],
                "native_task_name": task.name, "task_checksum": f"sha256:{task.checksum}", "native_content_sha256": native_lock,
                "files_sha256": after, "changes": sorted(changed), "replay_content_sha256": content_lock(replay),
                "native_execution": False, "accepted_task_grade": None})
    control.mkdir()
    write(control / "plan.json", {"schema_version": "meridian-native-serialization-control-plan-v1", "expected": expected,
                                  "candidate_task_checksum": f"sha256:{task.checksum}", "candidate_lock_digest": native_lock,
                                  "candidate_pin_sha256": sha256_file(pin), "static_plan_only": True, "native_execution": False})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--base", type=Path, default=BASE)
    cli.add_argument("--parent-pin", type=Path, default=BASE_PIN)
    for option in ("output", "pin", "control"):
        cli.add_argument(f"--{option}", type=Path, required=True)
    args = cli.parse_args()
    stage(*(value.resolve() for value in (args.base, args.parent_pin, args.output, args.pin, args.control)))


if __name__ == "__main__":
    main()
