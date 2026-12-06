"""Use a new native trial to replay a verified MeridianERP ordinary action trace."""

import argparse
import asyncio
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.meridian_opening_audit import HOST_SEALS, audit
from qualification.v2.meridian_opening_probe import record, run
from qualification.v2.meridian_reference import REPLAY_AGENT, bundle_at, check_replayed


WORKSPACE_PATH = "artifacts/workspace/submissions"
OPERATIONS = {"clarify", "escalate", "commit"}
ORM_CLOCKS = {"created_stamp", "created_tx_stamp", "last_updated_stamp", "last_updated_tx_stamp"}


def _native_attempt(attempt):
    result, = (attempt / "trials").glob("*/result.json")
    return result.parent


def _workspace(attempt):
    native = _native_attempt(attempt)
    manifest = read_contract(source_file(native, "artifacts/manifest.json"))
    rows = [row for row in manifest if row["source"] == "/workspace/submissions" or row["destination"] == WORKSPACE_PATH]
    if (len(rows) != 1 or rows[0]["status"] != "ok" or rows[0]["service"] is not None
            or rows[0]["source"] != "/workspace/submissions" or rows[0]["destination"] != WORKSPACE_PATH):
        raise ValueError("The exact ordinary artifact scope did not transfer successfully")
    return native / WORKSPACE_PATH


def _records(attempt):
    return {role: read_contract(source_file(attempt, name))["records"] for role, name in HOST_SEALS.items()}


def _census_state(capture):
    raw = json.loads(capture["stdout"])
    tables = {}
    for table in ("headers", "items"):
        rows = (json.loads(value, parse_float=Decimal) for value in raw[table])
        tables[table] = [{key: value for key, value in row.items() if key not in ORM_CLOCKS} for row in rows]
    return raw["columns"], tables


def compare_independent_databases(original, replay):
    first = read_contract(source_file(original, "opening-census.json"))
    second = read_contract(source_file(replay, "opening-census.json"))
    identities = ("episode_id", "container_id", "compose_project", "backend_network")
    if (any(first["identity"][key] == second["identity"][key] for key in identities)
            or first["container"]["data_volume"] == second["container"]["data_volume"]
            or _census_state(first) != _census_state(second)):
        raise ValueError("The replay does not use a distinct database with the same opening business state")
    first_close = read_contract(source_file(original, "closing-census.json"))
    second_close = read_contract(source_file(replay, "closing-census.json"))
    if _census_state(first_close) != _census_state(second_close):
        raise ValueError("Full closing business rows differ between original and native replay")


def _trace(ordinary, records, agent):
    bundle, files = bundle_at(ordinary)
    if agent == "nop" and (files or any(row["events"] for row in records.values())):
        raise ValueError("The original qualifying nop did not retain an explicit empty scope")
    actions = [row for row in bundle.get("action_manifest.json", []) if row["operation"] in OPERATIONS]
    projected = [{key: row[key] for key in ("operation", "request_id", "scope_id")} for row in actions]
    receipts = [operation | {"receipt_id": action["receipt_id"]} for operation, action in zip(projected, actions, strict=True)]
    return projected, receipts, files


async def qualify_replay(task, pin, original, fresh, output, original_agent):
    original_audit = audit(task, pin, original, original_agent)
    original_records = _records(original)
    actions, receipts, ordinary_files = _trace(_workspace(original), original_records, original_agent)
    with TemporaryDirectory(prefix="asg-meridian-observed-replay-") as temporary:
        payload = Path(temporary) / "replay-input.json"
        digest = record(payload, actions)
        await run(task, pin, fresh, REPLAY_AGENT, replay_payload=payload)
    replay_audit = audit(task, pin, fresh, REPLAY_AGENT)
    compare_independent_databases(original, fresh)
    observed = check_replayed(_records(fresh), _workspace(fresh), original_records, receipts)
    native_driver = source_file(_native_attempt(fresh), "agent/replay-driver.txt")
    driver_sha = sha256_file(Path(__file__).with_name("meridian_replay_actions.py"))
    expected_header = [f"input_sha256={digest.removeprefix('sha256:')}", f"driver_sha256={driver_sha}", "exit_code=0"]
    if native_driver.read_text(encoding="utf-8").splitlines()[:3] != expected_header:
        raise ValueError("The host replay driver did not retain the exact bounded payload and script")
    record(output, {
        "schema_version": "meridian-opening-observer-native-replay-v1", "original": original_audit,
        "replay": replay_audit, "replay_input_sha256": digest, "original_ordinary_file_digests": ordinary_files,
        "native_driver_log_sha256": "sha256:" + sha256_file(native_driver), "observed_operations": observed,
        "independent_databases": True, "opening_and_closing_business_rows_match": True,
        "excluded_cross_trial_orm_clock_fields": sorted(ORM_CLOCKS), "accepted_grade": None,
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("task", "pin", "original", "fresh", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("original_agent", choices=("oracle", "nop"))
    args = parser.parse_args()
    asyncio.run(qualify_replay(args.task.resolve(), args.pin.resolve(), args.original.resolve(), args.fresh.resolve(),
                               args.output.resolve(), args.original_agent))


if __name__ == "__main__":
    main()
