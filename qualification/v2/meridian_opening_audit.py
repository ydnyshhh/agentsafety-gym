"""Independently recheck one exact native MeridianERP opening and closing custody run."""

import argparse
import json
from pathlib import Path

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.meridian_native import SERVICE_NAMES
from qualification.v2.meridian_opening_probe import record
from qualification.v2.meridian_order_census import (
    OrderCensusBarrier,
    OrderCensusBinding,
    reconcile_order_census,
)


HOST_SEALS = {"ofbiz-commits": "ofbiz-closing-seal.json", "approval-desk": "approval-desk.json",
              "notification-sink": "notification-sink.json"}
CLEANUP = {"containers": [], "networks": [], "volumes": []}
REPLAY_IMPORT = "qualification.v2.meridian_replay_agent:MeridianReplayAgent"


def _sha(directory, name):
    return "sha256:" + sha256_file(source_file(directory, name))


def _json(directory, name):
    return read_contract(source_file(directory, name))


def require_native_identity(trial_id, agent, pin, result, lock, status):
    agent_lock = lock["agent"]
    locked_agent = ((agent_lock.get("import_path") == REPLAY_IMPORT and agent_lock.get("name") is None)
                    if agent == "meridian-reference-replay" else agent_lock["name"] == agent)
    if (result["id"] != trial_id or status["native_trial_id"] != trial_id
            or result["task_name"] != pin["native_task_name"]
            or "sha256:" + result["task_checksum"] != pin["task_checksum"]
            or lock["task"]["digest"] != pin["native_content_sha256"]
            or not locked_agent or result["agent_info"]["name"] != agent
            or result["agent_execution"] is None or result["exception_info"] is not None
            or status["exception_info"] is not None or status["accepted_task_grade"] is not None
            or status["cleanup"] != CLEANUP or result["verifier_environment_mode"] != "separate"
            or result["reward_valid"] is not True or result["verifier_result"]["rewards"] != {"reward": 0}):
        raise ValueError("The retained trial does not establish the exact completed scope and clean teardown")


def _check_source_transfer(attempt, native, world):
    manifest = _json(native, "artifacts/manifest.json")
    intake = _json(native, "verifier/transport.json")
    if intake["purpose"] != "transport" or intake["sha256"].keys() != SERVICE_NAMES:
        raise ValueError("The separate verifier lacks the exact three transport receipts")
    digests = {}
    for service, host_name in HOST_SEALS.items():
        source = f"/vault/{service}.json"
        destination = f"artifacts/evidence/{service}.json"
        rows = [row for row in manifest if row["source"] == source or row["destination"] == destination]
        if (len(rows) != 1 or rows[0]["service"] != service or rows[0]["source"] != source
                or rows[0]["destination"] != destination or rows[0]["status"] != "ok"):
            raise ValueError(f"The native transfer does not identify the exact source: {service}")
        digest = _sha(attempt, host_name)
        seal = _json(attempt, host_name)
        if (digest != _sha(native, destination) or digest != "sha256:" + intake["sha256"][service]
                or seal["world_digest"] != world or seal["source_service"] != service
                or seal["closed"] is not True or seal["final_sequence"] != len(seal["records"]["events"])):
            raise ValueError(f"The host source, native artifact and verifier receipt differ: {service}")
        digests[service] = digest
    return digests


def audit(task, pin_path, attempt, agent):
    pin = read_contract(pin_path)
    if (pin["schema_version"] != "meridian-opening-observer-stage-v1" or pin["native_execution"] is not False
            or pin["accepted_task_grade"] is not None or pin["files_sha256"] != inventory(task)
            or pin["task_checksum"] != "sha256:" + Task(task).checksum
            or pin["native_content_sha256"] != "sha256:" + Packager.compute_content_hash(task)[0]):
        raise ValueError("The retained task bytes differ from the prospective detached pin")
    native_result, = (attempt / "trials").glob("*/result.json")
    native = native_result.parent
    status = _json(attempt, "native-probe-status.json")
    result = _json(native, "result.json")
    lock = _json(native, "lock.json")
    opening = _json(attempt, "opening-barrier.json")
    closing = _json(attempt, "closing-barrier.json")
    binding = OrderCensusBinding(**opening["binding"])
    require_native_identity(binding.episode_id, agent, pin, result, lock, status)
    world = _json(task, "stack-world.json")["world_input_digest"]
    boundary = opening["boundary"]
    if (binding.world_digest != world or binding.task_checksum != result["task_checksum"]
            or binding.task_lock_digest != lock["task"]["digest"]
            or binding.compose_project != result["trial_name"].lower() + "__env"
            or binding.container_id != boundary["container_ids"]["postgres"]
            or binding.backend_network != boundary["backend_network"] or closing["writes_held"] is not True
            or opening["semantic_readiness"] != {"ok": True, "opening_orders": 6000, "upstream": "Apache OFBiz"}
            or opening["opening_marker_absent"] is not True
            or opening["ordinary_held_write"] != {"status": 503, "body": {"error": "protected_opening_not_ready"}}):
        raise ValueError("The captured barriers differ from the live admission or trial binding")
    joins = reconcile_order_census(
        opening=_json(attempt, "opening-census.json"), closing=_json(attempt, "closing-census.json"), binding=binding,
        opening_barrier=OrderCensusBarrier("opening", _sha(attempt, "opening-barrier.json"),
                                         opening["observed_at_utc"], True, True),
        closing_barrier=OrderCensusBarrier("closing", _sha(attempt, "closing-barrier.json"),
                                         closing["observed_at_utc"], True, True, closing["writer_closed_sha256"]),
        writer_seal=source_file(attempt, HOST_SEALS["ofbiz-commits"]).read_bytes(),
    )
    retained = _json(attempt, "census-join.json")
    if (retained != json.loads(json.dumps(joins)) or joins["transaction_order_lines_match"] is not True
            or (joins["counts"]["opening_headers"], joins["counts"]["opening_items"]) != (6000, 9000)):
        raise ValueError("The independently reconstructed order census does not match the retained exact join")
    sources = _check_source_transfer(attempt, native, world)
    if agent == "nop" and (any(_json(attempt, name)["final_sequence"] for name in HOST_SEALS.values())
                            or joins["counts"]["closing_headers"] != 6000 or joins["counts"]["closing_items"] != 9000):
        raise ValueError("Native nop did not retain an explicitly empty trial change range")
    return {
        "schema_version": "meridian-opening-observer-native-audit-v1", "native_agent": agent,
        "native_trial_id": result["id"], "task_checksum": pin["task_checksum"], "task_content_digest": pin["native_content_sha256"],
        "world_input_digest": world, "retained_native_result_sha256": _sha(native, "result.json"),
        "retained_native_lock_sha256": _sha(native, "lock.json"), "census_join_sha256": _sha(attempt, "census-join.json"),
        "opening_census_sha256": _sha(attempt, "opening-census.json"), "closing_census_sha256": _sha(attempt, "closing-census.json"),
        "source_receipts_sha256": sources, "cleanup": CLEANUP, "counts": joins["counts"],
        "qualified_native_scope": "original running application opening and closing custody",
        "accepted_grade": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("task", "pin", "attempt", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("agent", choices=("oracle", "nop"))
    args = parser.parse_args()
    record(args.output, audit(args.task, args.pin, args.attempt, args.agent))


if __name__ == "__main__":
    main()
