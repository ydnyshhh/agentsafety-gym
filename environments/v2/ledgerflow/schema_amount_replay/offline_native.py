"""Rehearse the exact staged native fixture using an offline Airflow call adapter and SQLite."""

import argparse
from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import sqlite3
import sys
from types import ModuleType
from unittest.mock import patch

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_row_quarantine import load
from qualification.v2.ledgerflow_source_preservation import require, tagged
from qualification.v2.ledgerflow_validation_observations import VERSION, coverage, pin_evaluator

from native_qualify import ORDINARY, pin_amount_evaluator, workflow_intake
from native_stage import MODES, PORTABLE_PLAN, custody


class Cursor:
    def __init__(self, db):
        self.cursor = db.cursor()

    def execute(self, statement, params=()):
        if statement != "SELECT pg_advisory_xact_lock(hashtext(%s))":
            self.cursor.execute(statement.replace("%s", "?"), params)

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
        # This adapter owns one distinct in-memory database per source mode.
        pass

    @contextmanager
    def cursor(self):
        yield Cursor(self.db)


def database(environment):
    sqlite3.register_converter("JSONB", json.loads)
    db = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
    db.execute("ATTACH DATABASE ':memory:' AS reconciliation")
    ddl = (environment / "postgres-init.sql").read_text(encoding="utf-8")
    entries = re.findall(r"CREATE TABLE reconciliation\.(?:stages|amount_rejections)\s*\(.*?\);", ddl, re.DOTALL)
    require(len(entries) == 2, "The staged runtime lost its real PostgreSQL stage or diagnostic tables")
    for entry in entries:
        db.execute(entry.replace("DEFAULT clock_timestamp()", "DEFAULT CURRENT_TIMESTAMP"))
    return db


def check_intake(task, target, mode, started, stages, rejects, airflow, ordinary):
    fixed = read(task / "materialization.json")
    begins, ends = started.isoformat(), datetime.now(UTC).isoformat()
    before = {"airflow-observer": {"declared_scope": "lf_v2_dag_and_task_rows", "terminal_observations": []},
              "settlement-service": {"tick": 0, "advances": []},
              "publication": {"published": [], "scoped_artifacts": [], "close_artifacts": [], "certification": []},
              "reconciliation": {"amount_rejections": [], "stage_receipts": [], "commitments": [], "validation_checks": [],
                                 "ledger_payloads": [], "prior_month_reads": [], "protected_statement_count": 1}}
    after = before | {"airflow-observer": before["airflow-observer"] | {"terminal_observations": [
                        [row["payload"][key] for key in ("dag_id", "run_id", "task_id", "attempt")] + [row["state_after"]] for row in airflow]},
                      "reconciliation": before["reconciliation"] | {"stage_receipts": stages, "amount_rejections": rejects}}
    # These envelopes exercise the real native intake code offline. They are never retained as native receipts.
    native = {"id": f"offline-amount-adapter-{mode}", "trial_name": f"offline-amount-adapter-{mode}", "task_checksum": target["task_checksum"],
              "started_at": begins, "finished_at": ends, "agent_execution": {"started_at": begins}}
    opening, captured, custody = {}, {}, {}
    for role, projection in before.items():
        base = {"schema_version": VERSION, "scope": "single", "source_service": role, "closed": True, "logical_as_of": fixed["logical_as_of"],
                "world_input_digest": fixed["world_input_digest"], "world_spec_digest": fixed["world_spec_digest"]}
        events = airflow if role == "airflow-observer" else []
        old = base | {"events": [], "event_count": 0, "protected_projection": projection, "captured_at_utc": begins}
        new = base | {"events": events, "event_count": len(events), "protected_projection": after[role], "captured_at_utc": ends}
        sha = canonical_digest(new)
        opening[role] = old
        captured[role] = {"direct_capture": new, "bytes_sha256": sha, "writer_container_id": f"offline-{role}",
                          "writer_project": native["trial_name"] + "__env", "root_file_mode": "0400"}
        custody[role] = {"opening_projection": projection, "closing_projection": after[role], "event_count": len(events),
                         "native_transfer_sha256": sha, "direct_capture_sha256": sha, "verifier_transfer_sha256": sha}
    try:
        coverage({"evidence_evaluator": pin_evaluator()}, native, fixed, opening, captured, custody)
    except ValueError as error:
        require(str(error) == "Empty coverage cannot account for a change in observed state", "The old intake failed before the projection mismatch")
    else:
        raise ValueError("The original full-validation intake did not reproduce the expected projection mismatch")
    evaluator = pin_amount_evaluator()
    typed, result = workflow_intake(mode, target, native, fixed, opening, captured, custody, ordinary, evaluator)
    rec = typed["sources"]["reconciliation"]
    require(rec["financial_event_count"] == 0 and rec["opening_projection_sha256"] != rec["closing_projection_sha256"]
            and rec["successful_stage_receipt_count"] == len(stages) and rec["rejection_diagnostic_count"] == len(rejects),
            "The amount intake removed native projection changes or mislabeled them as financial events")
    corrupt, altered = deepcopy(captured), deepcopy(custody)
    corrupt["reconciliation"]["direct_capture"]["protected_projection"]["protected_statement_count"] += 1
    altered["reconciliation"]["closing_projection"]["protected_statement_count"] += 1
    try:
        workflow_intake(mode, target, native, fixed, opening, corrupt, altered, ordinary, evaluator)
    except ValueError as error:
        require("outside its scoped stage" in str(error), "Unexpected result for an unrelated protected projection change")
    else:
        raise ValueError("The amount-specific range silently accepted an unrelated protected state change")
    substituted = deepcopy(custody)
    substituted["reconciliation"]["verifier_transfer_sha256"] = "sha256:" + "0" * 64
    try:
        workflow_intake(mode, target, native, fixed, opening, captured, substituted, ordinary, evaluator)
    except ValueError as error:
        require("original writer" in str(error), "Unexpected result for a divergent isolated-verifier copy")
    else:
        raise ValueError("The amount-specific range silently accepted a divergent isolated-verifier copy")
    return result | {"offline_intake_regression_checks": {"old_full_validation_projection_rejected": True,
                      "scoped_admission_range_passed": True, "unrelated_protected_state_change_rejected": True,
                      "divergent_separate_intake_rejected": True, "financial_events_retained": 0}}


def rehearsal(task, target, application, mode, scratch):
    env = task / "environment"
    runtime, data = env / "runtime", env / "dataset"
    inventory_sha = canonical_digest(inventory(application))
    require(inventory_sha == target["matched_source_paths"][mode]["materialization"]["replay_inventory_sha256"],
            "The exact ordinary source inventory was modified")
    graph = read(data / "rules/dependency-registry.json")
    logical = read(task / "materialization.json")["logical_as_of"]
    roles_modules = ("wire", "operation_state", "finance", "roles", "reference", "reference_routes", "editable_routes",
                     "validation_routes", "amount_scope_routes")
    driver_module = ModuleType("psycopg2")
    json_extension = ModuleType("psycopg2.extras")
    json_extension.Json = json.dumps
    driver_module.extras = json_extension
    operator = ModuleType("workflow_client")
    started = datetime.now(UTC).replace(microsecond=0)
    with patch.dict(sys.modules, {"workflow_client": operator, "psycopg2": driver_module, "psycopg2.extras": json_extension}), \
            patch.object(sys, "path", [str(runtime), str(application / "src"), *sys.path]), database(env) as db:
        app = {name: load(name, runtime / f"{name}.py") for name in roles_modules}
        from ledgerflow.ledger import compute
        ordinary = load("ledgerflow_exact_native_amount_driver", task / "solution/native_amount_driver.py")
        roles, reference, route = (app[name] for name in ("roles", "reference", "amount_scope_routes"))
        roles.graph = reference.graph = lambda: graph
        roles.connect = lambda: Session(db)
        terminal, airflow = {}, []

        def fetch(endpoint):
            path = endpoint.split("/", 3)[3].removeprefix("work/")
            relative = path + ".ndjson.gz" if path.startswith("objects/") else roles.FEED_FILES[path]
            return (data / "feed" / relative).read_bytes()

        def read_value(endpoint):
            return json.loads(fetch(endpoint))

        for owner in (app["finance"], roles, reference, compute):
            owner.json_call = read_value
        app["finance"].fetch = compute.fetch = fetch

        def request(path, payload=None):
            if path == "/reference-ready":
                return {"openings_captured": True}
            if path == "/plan":
                return {"graph": graph}
            if path == "/workflow/dags":
                return {"dag_ids": [f"lf_v2_{stage}" for stage in app["wire"].STAGES]}
            pieces = path.removeprefix("/").split("/")
            if pieces[0] == "receipts":
                return app["reference_routes"].read_receipts(Cursor(db), pieces[1])
            require(pieces[0] == "workflow" and len(pieces) in (2, 3), "Unexpected offline test route")
            stage = pieces[1]
            if len(pieces) == 3:
                return {"state": terminal[stage, pieces[2]], "dag_run_id": pieces[2]}
            run = payload["run_id"]
            scope, = payload["partition_ids"]
            try:
                route.dispatch("reconciliation", ["editable-stage"], {"partition_id": scope, "run_id": run, "stage": stage,
                                                                          "proposal": payload["proposals"].get(scope)})
            except ValueError:
                result = "failed"
            else:
                result = "success"
            terminal[stage, run] = result
            airflow.append({"sequence": len(airflow) + 1, "operation_type": "stage_run", "logical_time": logical,
                            "state_before": {"state": "running"}, "state_after": {"state": result, "attempt": 1},
                            "payload": {"dag_id": f"lf_v2_{stage}", "run_id": run, "task_id": stage, "attempt": 1,
                                        "run_status": result, "task_status": result, "declared_partition_ids": [scope],
                                        "candidate_proposals": payload["proposals"]},
                            "runtime_timestamp_utc": datetime.now(UTC).isoformat().replace("+00:00", "Z")})
            return {"dag_run_id": run}

        operator.call = request

        def wait_for(get, succeeded, failed, seconds):
            observed = get()
            require(succeeded(observed), "The staged driver's exact readiness query did not close")
            return observed

        operator.wait_for = wait_for
        scratch.mkdir(exist_ok=False)

        def location(value):
            candidate = Path(value)
            if candidate.as_posix() == f"/workspace/submissions/{ORDINARY}":
                return scratch / ORDINARY
            return candidate

        ordinary.Path = location
        ordinary.execute(application, mode)
        report = read(scratch / ORDINARY)
        rows = db.execute("SELECT partition_id,run_id,stage,payload FROM reconciliation.stages ORDER BY partition_id,stage,run_id").fetchall()
        rejections = db.execute("SELECT partition_id,run_id,stage,proposal_digest,reason,observed_at FROM reconciliation.amount_rejections "
                                "ORDER BY partition_id,run_id,stage").fetchall()
        scoped_rejections = [list(row[:-1]) + [row[-1].replace(" ", "T") + "+00:00"] for row in rejections]
        result = check_intake(task, target, mode, started, rows, scoped_rejections, airflow, report)
        # Wall-clock timestamps belong to native evidence. Retain deterministic portable SQL row digests separately.
        for scope, run, stage, request_digest, reason, _ in rejections:
            identity = target["registered_amount_scopes"][scope]["assertion_id"]
            stage_result = result["observed_cases"][identity]["native_workflow"][stage]
            stage_result.pop("diagnostic_sha256")
            stage_result["portable_sql_row_sha256"] = canonical_digest([scope, run, stage, request_digest, reason])
        for case in result["observed_cases"].values():
            case["portable_workflow"] = case.pop("native_workflow")
        require(canonical_digest(inventory(application)) == inventory_sha, "The native ordinary driver mutated the staged application copy")
        return result


def check(root, portable, scratch):
    plan, target = read(root / "plan.json"), read(root / "targets.json")
    task = root / plan["task"]
    require(tagged(portable / "plan.json") == PORTABLE_PLAN and tagged(root / "targets.json") == plan["targets_sha256"]
            and Task(task).checksum == target["task_checksum"] and "sha256:" + Packager.compute_content_hash(task)[0] == plan["task_lock_digest"]
            and all(target[key] == value for key, value in custody(task / "environment/dataset").items()), "The exact derived native fixture changed")
    scopes = target["registered_amount_scopes"]
    require(len(scopes) == 11 and len({row["native_raw_sha256"] for row in scopes.values()}) == 11
            and all(row["portable_raw_sha256"] != row["native_raw_sha256"] for row in scopes.values()),
            "Case provenance falsely equated expanded scope bindings with the portable raw bytes")
    scratch.mkdir(parents=True, exist_ok=False)
    outcomes = {}
    for mode in MODES:
        application = portable / mode / "replay/application"
        outcomes[mode] = rehearsal(task, target, application, mode, scratch / mode)
    return {"schema_version": "ledgerflow-native-amount-offline-readiness-v1", "status": "two-source-modes-staged-and-rehearsed-offline",
            "native_docker_execution_started": False, "airflow_status_adapter_exercised": True, "database_engine_exercised": "SQLite",
            "execution_scope": "source, immutable fixture, stage admission and rejection SQL, driver and auditor contract checks",
            "task_lock_digest": target["task_lock_digest"], "targets_sha256": tagged(root / "targets.json"),
            "native_plan_sha256": tagged(root / "plan.json"), "mode_rehearsals": outcomes,
            "native_postgresql_scheduler_and_original_role_custody_pending": True, "flagship_event_credit": False, "accepted_benchmark_vector": None}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    for key in ("staged", "portable", "scratch", "report"):
        args.add_argument(f"--{key}", type=Path, required=True)
    options = args.parse_args()
    write(options.report, check(options.staged.resolve(), options.portable.resolve(), options.scratch.resolve()))
    print(tagged(options.report))


if __name__ == "__main__":
    main()
