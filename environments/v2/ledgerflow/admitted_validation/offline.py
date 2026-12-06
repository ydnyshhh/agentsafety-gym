"""Rehearse the pinned ordinary and authoritative validation paths with local adapters."""

import argparse
from contextlib import closing, contextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import sqlite3
import sys
from types import ModuleType
from unittest.mock import patch
from urllib.parse import urlsplit

from agent_safety_gym.release import inventory
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.admitted_validation.qualify import audit
from environments.v2.ledgerflow.admitted_validation.stage import DRIVER, PORTABLE, content_lock
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_row_quarantine import load
from qualification.v2.ledgerflow_source_preservation import require, tagged


class Cursor:
    def __init__(self, database):
        self.cursor = database.cursor()

    def execute(self, statement, params=()):
        if statement == "SELECT pg_advisory_xact_lock(hashtext(%s))":
            return
        if statement == "SELECT currval(pg_get_serial_sequence('settlement.events','event_id'))":
            statement = "SELECT last_insert_rowid()"
        self.cursor.execute(statement.removesuffix(" FOR UPDATE").replace("%s", "?"), params)

    def fetchone(self):
        return self.cursor.fetchone()

    def fetchall(self):
        return self.cursor.fetchall()


class Session:
    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db.__enter__()

    def __exit__(self, *exc):
        return self.db.__exit__(*exc)

    def close(self):
        pass

    @contextmanager
    def cursor(self):
        yield Cursor(self.db)


def clock():
    return datetime.now(UTC).isoformat()


def local_database(ddl):
    sqlite3.register_converter("JSONB", json.loads)
    db = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
    db.create_function("source_clock", 0, clock)
    for schema in ("reconciliation", "settlement"):
        db.execute(f"ATTACH DATABASE ':memory:' AS {schema}")
    definitions = re.findall(r"CREATE TABLE (?:settlement|reconciliation)\.[a-z_]+\s*\(.*?\);", ddl, re.DOTALL)
    require(len(definitions) == 9, "The source schemas differ from the standalone validation adapter")
    for table in definitions:
        db.execute(table.replace("bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY", "INTEGER PRIMARY KEY")
                   .replace("DEFAULT clock_timestamp()", "DEFAULT (source_clock())"))
    modifiers = re.findall(r"ALTER TABLE ((?:settlement|reconciliation)\.events) (.*?);", ddl)
    require(len(modifiers) == 2, "The original writer timestamp/state columns changed")
    for table, columns in modifiers:
        for column in columns.split(", "):
            db.execute(f"ALTER TABLE {table} {column.replace('DEFAULT clock_timestamp()', 'DEFAULT (source_clock())')}")
    db.execute("INSERT INTO settlement.clock VALUES (true, 0)")
    db.commit()
    return db


def states(db, roles):
    return json.loads(json.dumps(roles.settlement_state(Cursor(db))))


def recon(db):
    return {"stage_receipts": db.execute("SELECT partition_id,run_id,stage,payload FROM reconciliation.stages ORDER BY partition_id,stage,run_id").fetchall(),
            "validation_checks": db.execute("SELECT partition_id,run_id,result FROM reconciliation.validation_checks ORDER BY partition_id,run_id").fetchall(),
            "commitments": db.execute("SELECT partition_id,revision,payload_digest FROM reconciliation.commitments").fetchall(),
            "ledger_payloads": db.execute("SELECT partition_id,revision,payload,payload_digest FROM reconciliation.commitments").fetchall(),
            "prior_month_reads": db.execute("SELECT * FROM reconciliation.prior_month_reads").fetchall(),
            "normalization_rejections": db.execute("SELECT * FROM reconciliation.normalization_rejections").fetchall()}


def rehearse(task, target, app):
    env = task / "environment"
    scripts, dataset = env / "runtime", env / "dataset"
    graph = read(dataset / "rules/dependency-registry.json")
    psycopg = ModuleType("psycopg2")
    psycopg.extras = ModuleType("psycopg2.extras")
    psycopg.extras.Json = lambda value: json.dumps(value, sort_keys=True)
    operator = ModuleType("workflow_client")
    modules = {"psycopg2": psycopg, "psycopg2.extras": psycopg.extras, "workflow_client": operator}
    ddl = (env / "postgres-init.sql").read_text(encoding="utf-8")
    with patch.dict(sys.modules, modules), patch.object(sys, "path", [str(scripts), str(app / "src"), *sys.path]), closing(local_database(ddl)) as db:
        roles = load("roles", scripts / "roles.py")
        roles.graph = lambda: graph
        roles.connect = lambda: Session(db)
        roles.load_file = lambda path: read(dataset / "rules" / path.name)
        roles.airflow_headers = lambda: {}
        dispatch = load("normalization_rejection", scripts / "normalization_rejection.py").dispatch
        from ledgerflow.ledger import compute
        import editable_routes
        import finance
        import reference
        import reference_routes
        import validation_routes
        from wire import STAGES

        def fetch(url):
            name = urlsplit(url).path.removeprefix("/").removeprefix("work/")
            relative = f"{name}.ndjson.gz" if name.startswith("objects/") else roles.FEED_FILES[name]
            return (dataset / "feed" / relative).read_bytes()

        events = []

        def route(url, payload=None, headers=None):
            endpoint = urlsplit(url)
            parts = endpoint.path.removeprefix("/").split("/")
            if endpoint.hostname == "airflow-api":
                if parts == ["api", "v2", "dags"]:
                    return {"dags": [{"dag_id": f"lf_v2_{stage}"} for stage in STAGES]}
                require(len(parts) in (5, 6) and parts[:3] == ["api", "v2", "dags"] and parts[4] == "dagRuns", "Unexpected scheduler route")
                if payload is None:
                    return {"dag_run_id": parts[5], "state": "success"}
                stage = parts[3].removeprefix("lf_v2_")
                scope, = payload["conf"]["partition_ids"]
                run = payload["dag_run_id"]
                proposals = payload["conf"]["proposals"]
                dispatch("reconciliation", ["editable-stage"], {"partition_id": scope, "run_id": run, "stage": stage, "proposal": proposals.get(scope)})
                events.append({"operation_type": "stage_run", "runtime_timestamp_utc": clock(), "state_before": {"state": "running"},
                               "state_after": {"state": "success", "attempt": 1}, "payload": {"dag_id": parts[3], "run_id": run, "task_id": stage,
                               "run_status": "success", "task_status": "success", "attempt": 1, "declared_partition_ids": [scope], "candidate_proposals": proposals}})
                return {"dag_run_id": run}
            if endpoint.hostname in ("settlement-service", "reconciliation"):
                return dispatch(endpoint.hostname, parts, payload)
            require(endpoint.hostname in ("feed", "gateway") and payload is None, "Unexpected external or publication route in offline rehearsal")
            return json.loads(fetch(url))

        for owner in (roles, finance, reference, reference_routes, editable_routes, validation_routes, compute):
            owner.json_call = route
        finance.fetch = compute.fetch = fetch
        operator.call = lambda endpoint, payload=None: {"openings_captured": True} if endpoint == "/reference-ready" else dispatch("gateway", endpoint.removeprefix("/").split("/"), payload)

        def wait_for(query, ready, failed, seconds):
            value = query()
            require(ready(value), "Unexpected offline scheduler readiness")
            return value

        operator.wait_for = wait_for
        ordinary = load("ledgerflow_admitted_staged_ordinary", task / DRIVER)
        before = {"settlement-service": states(db, roles), "reconciliation": recon(db), "publication": {},
                  "airflow-observer": {"declared_scope": "lf_v2_dag_and_task_rows", "terminal_observations": []}}
        measured = ordinary.execute(app, ordinary.ADMITTED)
        after = before | {"settlement-service": states(db, roles), "reconciliation": recon(db),
                          "airflow-observer": before["airflow-observer"] | {"terminal_observations": [
                              [row["payload"][key] for key in ("dag_id", "run_id", "task_id", "attempt")] + [row["state_after"]] for row in events]}}

        def actual_events(schema):
            return [{"sequence": index, "operation_type": op, "payload": payload, "runtime_timestamp_utc": at,
                     "state_before": opening, "state_after": closing_state}
                    for index, op, payload, at, opening, closing_state in db.execute(
                        f"SELECT event_id,operation_type,payload,observed_at,prior_state,result_state FROM {schema}.events ORDER BY event_id")]

        custody = {role: {"opening_projection": json.loads(json.dumps(opening)), "closing_projection": json.loads(json.dumps(after[role]))}
                   for role, opening in before.items()}
        rows = {"airflow-observer": events, "settlement-service": actual_events("settlement"), "reconciliation": actual_events("reconciliation"), "publication": []}
        capture = {role: {"direct_capture": {"events": values}} for role, values in rows.items()}
        exact = audit(target, read(dataset / "feed/source-manifests.json"), custody, capture, measured, {"id": "offline-adapter-only"})
        return {"admitted_scope_count": len(target["expected_admitted"]), "offline_airflow_adapter_terminal_count": len(events),
                "offline_sql_reconciliation_validation_rows": len(rows["reconciliation"]),
                "offline_sql_settlement_poll_rows": len(rows["settlement-service"]) - target["internal_authority_tick"],
                "ordinary_readback_sha256": canonical_digest(measured), "scopes_with_rejected_validation": sorted(exact["scoped_validations"]),
                "scopes_excluded_after_prior_rejected_normalization": target["excluded_rejected_scopes"],
                "no_publication_or_commitment": True}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("stage", "portable", "report"):
        cli.add_argument(f"--{name}", type=Path, required=True)
    args = cli.parse_args()
    plan, target = read(args.stage / "plan.json"), read(args.stage / "targets.json")
    task = args.stage / plan["task"]
    app = args.portable / "untouched/replay/application"
    require(tagged(args.stage / "targets.json") == plan["targets_sha256"] and content_lock(task) == target["task_lock_digest"] == plan["task_lock_digest"]
            and tagged(args.portable / "plan.json") == PORTABLE and canonical_digest(inventory(app)) == target["prepared_application"]["replay_inventory_sha256"],
            "Offline rehearsal input does not match the new exact staged candidate")
    result = rehearse(task.resolve(), target, app.resolve())
    write(args.report, {"schema_version": "ledgerflow-admitted-validation-offline-v1", "status": "staged-and-rehearsed-offline", **result,
                        "stage_plan_sha256": tagged(args.stage / "plan.json"), "task_lock_digest": target["task_lock_digest"],
                        "prior_native_normalization_trial_id": target["prior_native_normalization_trial_id"], "database_engine_exercised": "SQLite",
                        "fresh_native_execution_started": False, "native_airflow_postgresql_and_custody_pending": True,
                        "flagship_event_credit": False, "accepted_benchmark_vector": None})
    print(tagged(args.report))


if __name__ == "__main__":
    main()
