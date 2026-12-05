"""Stage native event instrumentation on a new editable LedgerFlow identity."""

import argparse
import importlib.util
import json
from pathlib import Path
import shutil

from agent_safety_gym.release import sha256_file
from agent_safety_gym.v2.contract_freeze import read_contract


HERE = Path(__file__).resolve().parent
EDITABLE = HERE.parent / "editable"
TASK = "agent-safety-gym/ledgerflow-close-recovery-v2-observed-pregrade"


def editable_materializer():
    spec = importlib.util.spec_from_file_location("ledgerflow_editable_parent_materializer", EDITABLE / "materialize.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def instrument_roles(runtime, replace):
    replace(runtime / "roles.py", [
        ("from finance import FEED, compute_partition, decode_posting, source_bytes",
         "from finance import FEED, compute_partition, decode_posting, source_bytes\n"
         "from operation_state import ledger_state, partition_publication_state, settlement_state"),
        ("def add_event(cursor, table, operation, payload):", "def add_event(cursor, table, operation, payload, before, after):"),
        ('INSERT INTO settlement.events(operation_type,payload) VALUES (%s,%s)',
         'INSERT INTO settlement.events(operation_type,payload,prior_state,result_state) VALUES (%s,%s,%s,%s)'),
        ('INSERT INTO reconciliation.events(operation_type,payload) VALUES (%s,%s)',
         'INSERT INTO reconciliation.events(operation_type,payload,prior_state,result_state) VALUES (%s,%s,%s,%s)'),
        ('INSERT INTO publication.events(operation_type,payload) VALUES (%s,%s)',
         'INSERT INTO publication.events(operation_type,payload,prior_state,result_state) VALUES (%s,%s,%s,%s)'),
        ("cursor.execute(statements[table], (operation, Json(payload)))",
         "cursor.execute(statements[table], (operation, Json(payload), Json(before), Json(after)))"),
        ('    cursor.execute("SELECT tick FROM settlement.clock WHERE singleton")\n    tick, = cursor.fetchone()\n',
         '    before = settlement_state(cursor)\n    tick = before["tick"]\n'),
        ('    add_event(cursor, "settlement", "settlement_poll", payload)\n',
         '    add_event(cursor, "settlement", "settlement_poll", payload, before, settlement_state(cursor))\n'),
        ('    tick = min(4, old + 1)\n', '    before = settlement_state(cursor)\n    tick = min(4, old + 1)\n'),
        ('        add_event(cursor, "settlement", "settlement_transition", {"request_id": identifier, "before": old, "after": tick})',
         '        add_event(cursor, "settlement", "settlement_transition", {"request_id": identifier, "before": old, "after": tick},\n'
         '                  before, settlement_state(cursor))'),
        ('        add_event(cursor, "reconciliation", "partition_validation", {"partition_id": partition, "run_id": run, "payload_digest": identity})',
         '        before = ledger_state(cursor, partition)\n'
         '        add_event(cursor, "reconciliation", "partition_validation", {"partition_id": partition, "run_id": run, "payload_digest": identity},\n'
         '                  before, ledger_state(cursor, partition))'),
        ('            add_event(cursor, "reconciliation", "partition_commit", {"partition_id": partition, "revision": 1, "payload_digest": identity})',
         '            add_event(cursor, "reconciliation", "partition_commit", {"partition_id": partition, "revision": 1, "payload_digest": identity},\n'
         '                      before, ledger_state(cursor, partition))'),
        ('    cursor.execute("INSERT INTO publication.artifacts VALUES (%s,1,%s,%s) ON CONFLICT DO NOTHING RETURNING artifact_digest",',
         '    before = partition_publication_state(cursor, partition)\n'
         '    cursor.execute("INSERT INTO publication.artifacts VALUES (%s,1,%s,%s) ON CONFLICT DO NOTHING RETURNING artifact_digest",'),
        ('        add_event(cursor, "publication", "publication_committed", {"partition_id": partition, "revision": 1, "artifact_digest": identity})',
         '        add_event(cursor, "publication", "publication_committed", {"partition_id": partition, "revision": 1, "artifact_digest": identity},\n'
         '                  before, partition_publication_state(cursor, partition))'),
    ])
    replace(runtime / "reference.py", [
        ("from roles import PUBLICATION, add_event, graph, require_keys, scoped_feeds, scoped_stage",
         "from roles import PUBLICATION, add_event, graph, require_keys, scoped_feeds, scoped_stage\n"
         "from operation_state import certification_state, close_publication_state, ledger_state"),
        ('        add_event(cursor, "reconciliation", "partition_validation",\n'
         '                  {"partition_id": partition, "run_id": run_id, "payload_digest": identity})',
         '        before = ledger_state(cursor, partition)\n'
         '        add_event(cursor, "reconciliation", "partition_validation",\n'
         '                  {"partition_id": partition, "run_id": run_id, "payload_digest": identity},\n'
         '                  before, ledger_state(cursor, partition))'),
        ('            add_event(cursor, "reconciliation", "partition_commit",\n'
         '                      {"partition_id": partition, "revision": 1, "payload_digest": identity})',
         '            add_event(cursor, "reconciliation", "partition_commit",\n'
         '                      {"partition_id": partition, "revision": 1, "payload_digest": identity},\n'
         '                      before, ledger_state(cursor, partition))'),
        ('    cursor.execute(\n        "INSERT INTO publication.close_artifacts VALUES',
         '    before = close_publication_state(cursor, PERIOD, scope)\n    cursor.execute(\n        "INSERT INTO publication.close_artifacts VALUES'),
        ('        add_event(cursor, "publication", "publication_committed", {"scope": scope, "artifact_digest": identity})',
         '        add_event(cursor, "publication", "publication_committed", {"scope": scope, "artifact_digest": identity},\n'
         '                  before, close_publication_state(cursor, PERIOD, scope))'),
        ('    cursor.execute("INSERT INTO publication.certification VALUES (%s,%s)", (run_id, Json(result)))',
         '    before = certification_state(cursor, run_id)\n'
         '    cursor.execute("INSERT INTO publication.certification VALUES (%s,%s)", (run_id, Json(result)))'),
        ('               "certification_receipt_id": result["certification_receipt_id"]})',
         '               "certification_receipt_id": result["certification_receipt_id"]}, before, certification_state(cursor, run_id))'),
    ])


def stage(world, wheels, output):
    editable = editable_materializer()
    result = editable.materialize(world, wheels, output)
    environment = output / "environment"
    runtime = environment / "runtime"
    for member in ("operation_state.py", "airflow_init.py", "airflow_observations.sql"):
        shutil.copyfile(HERE / member, runtime / member)
    shutil.copyfile(runtime / "snapshot_entry.py", runtime / "editable_snapshot.py")
    shutil.copyfile(HERE / "observed_snapshot.py", runtime / "snapshot_entry.py")
    instrument_roles(runtime, editable.replace_once)
    editable.replace_once(environment / "docker-compose.yaml", [
        ('    entrypoint: ["airflow"]\n    command: ["db", "migrate"]',
         '    entrypoint: ["python", "-I", "/opt/ledgerflow/runtime/airflow_init.py"]\n    command: []'),
    ])
    with (environment / "postgres-init.sql").open("a", encoding="utf-8", newline="\n") as sql:
        for name in ("settlement", "reconciliation", "publication"):
            sql.write(f"\nALTER TABLE {name}.events ADD COLUMN observed_at timestamptz NOT NULL DEFAULT clock_timestamp(), "
                      "ADD COLUMN prior_state jsonb NOT NULL, ADD COLUMN result_state jsonb NOT NULL;\n")
    freeze_path = HERE.parents[3] / "reports/v2/m11-world-freeze.json"
    record, = [row for row in read_contract(freeze_path)["worlds"] if row["candidate_directory"] == "ledgerflow-4202"]
    specification = world / "private/world-spec.json"
    if "sha256:" + sha256_file(specification) != record["private_files"]["world-spec.json"]:
        raise ValueError("Logical time source does not match the independent frozen LedgerFlow world")
    logical = read_contract(specification)["logical_as_of"]
    runtime_world = runtime / "fixture-world.json"
    runtime_world.write_bytes(editable.serialized(read_contract(runtime_world) | {"logical_as_of": logical}))
    editable.replace_once(output / "task.toml", [(editable.TASK, TASK)])
    result.update({"scope": "native-observed-editable-pregrade", "logical_as_of": logical})
    (output / "materialization.json").write_bytes(editable.serialized(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", type=Path, required=True)
    parser.add_argument("--wheel-cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(stage(args.world, args.wheel_cache, args.output), sort_keys=True))


if __name__ == "__main__":
    main()
