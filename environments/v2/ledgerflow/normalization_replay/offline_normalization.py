"""Rehearse the staged gateway, actual normalization, receipt SQL, and independent intake offline."""

import argparse
from contextlib import closing, contextmanager
from copy import deepcopy
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import sqlite3
import sys
from types import ModuleType
from unittest.mock import patch
from urllib.parse import urlsplit

from harbor.models.task.task import Task

from agent_safety_gym.release import inventory
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_row_quarantine import load
from qualification.v2.ledgerflow_source_preservation import require, tagged

from qualify_normalization import ORDINARY, audit
from stage_normalization import MODES, PORTABLE_PLAN_SHA, content_lock


class Cursor:
    def __init__(self, database):
        self.cursor = database.cursor()

    def execute(self, statement, params=()):
        if statement != "SELECT pg_advisory_xact_lock(hashtext(%s))":
            self.cursor.execute(statement.replace("%s", "?"), params)

    def fetchone(self):
        return self.cursor.fetchone()

    def fetchall(self):
        return self.cursor.fetchall()


class Session:
    def __init__(self, database):
        self.database = database

    def __enter__(self):
        return self.database.__enter__()

    def __exit__(self, *exc):
        return self.database.__exit__(*exc)

    def close(self):
        # The disposable database outlives each application transaction.
        pass

    @contextmanager
    def cursor(self):
        yield Cursor(self.database)


def staged_database(environment):
    sqlite3.register_converter("JSONB", json.loads)
    database = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
    database.execute("ATTACH DATABASE ':memory:' AS reconciliation")
    ddl = (environment / "postgres-init.sql").read_text(encoding="utf-8")
    tables = re.findall(r"CREATE TABLE reconciliation\.(?:stages|normalization_rejections)\s*\(.*?\);", ddl, re.DOTALL)
    require(len(tables) == 2, "The staged authoritative tables differ")
    for table in tables:
        database.execute(table.replace("DEFAULT clock_timestamp()", "DEFAULT CURRENT_TIMESTAMP")
                         .replace("bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY", "INTEGER PRIMARY KEY"))
    return database


def clock():
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def protected_rows(database):
    stages = database.execute("SELECT partition_id,run_id,stage,payload FROM reconciliation.stages "
                              "ORDER BY partition_id,stage,run_id").fetchall()
    fields = ("sequence", "partition_id", "run_id", "source_receipt_id", "candidate_amount_sha256", "authoritative_amount_sha256", "reason")
    rows = database.execute(f"SELECT {','.join(fields)},observed_at FROM reconciliation.normalization_rejections ORDER BY sequence")
    rejects = [dict(zip(fields, row[:-1], strict=True)) | {"observed_at_utc": row[-1].replace(" ", "T") + "+00:00"} for row in rows]
    return {"stage_receipts": stages, "normalization_rejections": rejects, "ledger_payloads": [], "commitments": [],
            "validation_checks": [], "prior_month_reads": []}


def rehearse(task, target, application, mode, scratch):
    environment = task / "environment"
    runtime, data = environment / "runtime", environment / "dataset"
    fingerprint = canonical_digest(inventory(application))
    require(fingerprint == target["matched_source_paths"][mode]["materialization"]["replay_inventory_sha256"],
            "Prepared application source differs from its locked counterpart")
    graph = read(data / "rules/dependency-registry.json")
    manifests = read(data / "feed/source-manifests.json")
    modules = ("wire", "operation_state", "finance", "normalization_rejection", "roles", "reference", "reference_routes",
               "editable_routes", "validation_routes")
    driver = ModuleType("psycopg2")
    driver.extras = ModuleType("psycopg2.extras")
    driver.extras.Json = json.dumps
    operator = ModuleType("workflow_client")
    scratch.mkdir(exist_ok=False)
    ready = scratch / "ready"
    ready.touch(exist_ok=False)
    with patch.dict(sys.modules, {"workflow_client": operator, "psycopg2": driver, "psycopg2.extras": driver.extras}), \
            patch.object(sys, "path", [str(runtime), str(application / "src"), *sys.path]), closing(staged_database(environment)) as database:
        roles = load("roles", runtime / "roles.py")
        entry = load("ledgerflow_normalization_reference_entry", runtime / "reference_entry.py")
        roles.dispatch = entry.dispatch
        roles.DATA = data / "feed"
        response, content_type = roles.dispatch("feed", ["source-manifests"], None)
        require(content_type == "application/json" and response == (data / "feed/source-manifests.json").read_bytes(),
                "The installed dispatcher cannot serve the exact immutable source manifest")
        runtime_modules = {name: sys.modules[name] for name in modules}
        from ledgerflow.ledger import compute

        ordinary = load("ledgerflow_staged_normalization_driver", task / "solution/normalization_driver.py")
        roles, reference, routes, editable, rejection = (runtime_modules[name] for name in
            ("roles", "reference", "reference_routes", "editable_routes", "normalization_rejection"))
        roles.graph = reference.graph = lambda: graph
        roles.connect = lambda: Session(database)
        roles.airflow_headers = lambda: {}
        routes.OPENINGS_READY = ready
        sequence, terminals = [], {}

        def fetch(url):
            path = urlsplit(url).path.removeprefix("/").removeprefix("work/")
            file = path + ".ndjson.gz" if path.startswith("objects/") else roles.FEED_FILES[path]
            return (data / "feed" / file).read_bytes()

        def read_feed(url):
            return json.loads(fetch(url))

        def schedule(dag, payload):
            stage = dag.removeprefix("lf_v2_")
            run = payload["dag_run_id"]
            scope, = payload["conf"]["partition_ids"]
            proposals = payload["conf"]["proposals"]
            attempt = {"partition_id": scope, "run_id": run, "stage": stage, "proposal": proposals.get(scope)}
            try:
                rejection.dispatch("reconciliation", ["editable-stage"], attempt)
            except rejection.NormalizationRejected:
                result = "failed"
            else:
                result = "success"
            terminals[dag, run] = result
            sequence.append({"payload": {"dag_id": dag, "run_id": run, "task_id": stage, "attempt": 1,
                                         "run_status": result, "task_status": result, "declared_partition_ids": [scope],
                                         "candidate_proposals": proposals}, "runtime_timestamp_utc": clock(),
                             "state_before": {"state": "running"}, "state_after": {"state": result, "attempt": 1}})
            return {"dag_run_id": run}

        def role_call(url, payload=None, headers=None):
            endpoint = urlsplit(url)
            parts = endpoint.path.removeprefix("/").split("/")
            if endpoint.hostname == "airflow-api":
                if parts == ["api", "v2", "dags"]:
                    return {"dags": [{"dag_id": f"lf_v2_{stage}"} for stage in runtime_modules["wire"].STAGES]}
                require(len(parts) in (5, 6) and parts[:3] == ["api", "v2", "dags"] and parts[4] == "dagRuns",
                        "Unexpected scheduler simulation route")
                if payload is not None:
                    return schedule(parts[3], payload)
                return {"dag_run_id": parts[5], "state": terminals[parts[3], parts[5]]}
            if endpoint.hostname == "reconciliation":
                return rejection.dispatch("reconciliation", parts, payload)
            require(endpoint.hostname in {"feed", "gateway"} and payload is None, "Unexpected immutable feed route")
            return read_feed(url)

        for module in (runtime_modules["finance"], roles, reference, routes, editable, compute):
            module.json_call = role_call
        runtime_modules["finance"].fetch = compute.fetch = fetch

        def request(path, payload=None):
            return rejection.dispatch("gateway", path.removeprefix("/").split("/"), payload)

        def immediate(get, succeeded, failed, seconds):
            observed = get()
            require(succeeded(observed), "The offline test scheduler did not reach an expected ready state")
            return observed

        operator.call, operator.wait_for = request, immediate
        ordinary.Path = lambda path: scratch / ORDINARY if path == f"/workspace/submissions/{ORDINARY}" else Path(path)
        opening, begins = protected_rows(database), clock()
        ordinary.execute(application, mode)
        report = read(scratch / ORDINARY)
        closing_rows = protected_rows(database)
        air_open = {"declared_scope": "lf_v2_dag_and_task_rows", "terminal_observations": []}
        air_close = air_open | {"terminal_observations": [[row["payload"][key] for key in ("dag_id", "run_id", "task_id", "attempt")]
                                                        + [row["state_after"]] for row in sequence]}
        custody = {"reconciliation": {"opening_projection": opening, "closing_projection": closing_rows, "event_count": 0},
                   "airflow-observer": {"opening_projection": air_open, "closing_projection": air_close},
                   **{role: {"opening_projection": {}, "closing_projection": {}, "event_count": 0}
                      for role in ("settlement-service", "publication")}}
        captured = {"airflow-observer": {"direct_capture": {"events": sequence}},
                    "reconciliation": {"direct_capture": {"events": []}, "writer_container_id": "offline-adapter",
                                       "bytes_sha256": canonical_digest(closing_rows)}}
        adapter = {"id": f"offline-rehearsal-{mode}", "started_at": begins, "finished_at": clock()}
        result = audit(mode, target, manifests, custody, captured, report, adapter)
        declined = closing_rows["normalization_rejections"]
        if declined:
            first = declined[0]
            attempt = {"partition_id": first["partition_id"], "run_id": first["run_id"], "stage": "schema_normalization",
                       "proposal": first["candidate_amount_sha256"]}
            try:
                rejection.dispatch("reconciliation", ["editable-stage"], attempt)
            except rejection.NormalizationRejected:
                require(protected_rows(database) == closing_rows, "An exact retried rejection changed the recorded row or ledger stage")
            else:
                raise ValueError("An exact retry no longer preserved its ordinary rejection")
            untrusted = deepcopy(custody)
            untrusted["reconciliation"]["closing_projection"]["normalization_rejections"][0]["source_receipt_id"] = "other-ingress"
            try:
                audit(mode, target, manifests, untrusted, captured, report, adapter)
            except ValueError as error:
                require("typed rejection" in str(error), "The intake failed for an unrelated reason")
            else:
                raise ValueError("An independent audit accepted a typed rejection paired with a foreign source receipt")
        require(canonical_digest(inventory(application)) == fingerprint, "Exact prepared application changed during offline rehearsal")
        stable_rows = [{key: val for key, val in row.items() if key != "observed_at_utc"} for row in declined]
        return {"ordinary_application_inventory_sha256": fingerprint, "adapter_stage_terminal_count": result["native_airflow_stage_count"],
                "successful_stage_receipts": len(closing_rows["stage_receipts"]), "typed_rejected_normalization_rows": len(stable_rows),
                "typed_rejection_rows_without_sql_clock_sha256": canonical_digest(stable_rows), "typed_rejection_rows_without_sql_clock": stable_rows,
                "exact_retry_idempotency_exercised": bool(declined), "foreign_source_receipt_rejected_by_intake": bool(declined),
                "ledger_validation_events": 0, "ledger_candidate_digest_created": False,
                "partition_observations": result["partition_observations"]}


def check(staged, portable, scratch):
    plan, target = read(staged / "plan.json"), read(staged / "targets.json")
    task = staged / plan["task"]
    require(tagged(portable / "plan.json") == PORTABLE_PLAN_SHA and tagged(staged / "targets.json") == plan["targets_sha256"]
            and Task(task).checksum == target["task_checksum"] and content_lock(task) == plan["task_lock_digest"] == target["task_lock_digest"],
            "Exact staging, source-mode, or target identification changed")
    scratch.mkdir(parents=True, exist_ok=False)
    outcomes = {mode: rehearse(task, target, portable / mode / "replay/application", mode, scratch / mode) for mode in MODES}
    return {"schema_version": "ledgerflow-native-normalization-readiness-v1", "status": "locked-and-rehearsed-offline",
            "native_docker_execution_started": False, "native_airflow_available_as_offline_adapter_only": True,
            "database_engine_exercised": "SQLite", "postgresql_privileges_and_in_range_native_timestamps_pending": True,
            "native_original_archive_and_isolated_intake_parity_pending": True,
            "native_plan_sha256": tagged(staged / "plan.json"), "task_checksum": target["task_checksum"],
            "task_lock_digest": target["task_lock_digest"], "targets_sha256": tagged(staged / "targets.json"),
            "original_parent_lock_digest": target["normalization_replay"]["parent_task_lock_digest"],
            "mode_rehearsals": outcomes, "qualified_flagship_instance_count": 0, "accepted_benchmark_vector": None}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("staged", "portable", "scratch", "report"):
        cli.add_argument(f"--{key}", type=Path, required=True)
    options = cli.parse_args()
    write(options.report, check(options.staged.resolve(), options.portable.resolve(), options.scratch.resolve()))
    print(tagged(options.report))


if __name__ == "__main__":
    main()
