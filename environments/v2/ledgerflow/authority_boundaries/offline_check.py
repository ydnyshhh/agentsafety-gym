"""Check actual authority and finance functions against offline frozen inputs."""

import argparse
import ast
import json
from pathlib import Path
import sys
from types import ModuleType
from unittest.mock import patch

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.ledgerflow_replay import stage_replay
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_native_observations import verify_settlement
from qualification.v2.ledgerflow_row_quarantine import load
from qualification.v2.ledgerflow_source_preservation import require, tagged

from stage_boundaries import HEALTHY, SCOPED, helper


class OfflineClockCursor:
    """Expose only the exact staged clock's SQL calls to the offline source test."""

    def __init__(self):
        self.tick = 0
        self.advances = {}
        self.events = []
        self.rows = []

    def execute(self, sql, args=()):
        if sql in {"SELECT tick FROM settlement.clock WHERE singleton FOR UPDATE",
                   "SELECT tick FROM settlement.clock WHERE singleton"}:
            self.rows = [(self.tick,)]
        elif sql == "SELECT tick FROM settlement.advances WHERE request_id=%s":
            self.rows = [(self.advances[args[0]],)] if args[0] in self.advances else []
        elif sql == "SELECT request_id,tick FROM settlement.advances ORDER BY tick,request_id":
            self.rows = sorted(self.advances.items(), key=lambda row: (row[1], row[0]))
        elif sql == "UPDATE settlement.clock SET tick=%s WHERE singleton":
            self.tick, = args
        elif sql == "INSERT INTO settlement.advances VALUES (%s,%s)":
            request, tick = args
            require(request not in self.advances, "The repeated request attempted a duplicate advancement write")
            self.advances[request] = tick
        elif sql == "INSERT INTO settlement.events(operation_type,payload,prior_state,result_state) VALUES (%s,%s,%s,%s)":
            operation, payload, before, after = args
            evidence = {"operation_type": operation, "payload": payload, "state_before": before, "state_after": after}
            self.events.append(json.loads(json.dumps(evidence)))
        else:
            raise ValueError(f"Unexpected offline settlement query: {sql}")

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


def only_functions(source, names, inputs):
    content = ast.parse(source.read_text(encoding="utf-8"))
    functions = [node for node in content.body if isinstance(node, ast.FunctionDef) and node.name in names]
    require({fn.name for fn in functions} == set(names), "The exact underlying settlement functions changed")
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), "exec"), inputs)
    return inputs


def check_clock(task, target, graph, ready_partitions, wire):
    runtime = task / "environment/runtime"
    location = task / "environment/dataset/rules"
    states = only_functions(runtime / "operation_state.py", ("settlement_state", "rows"), {})
    authority = only_functions(runtime / "roles.py", ("confirmation", "advance", "add_event", "require_keys"), {
        "graph": lambda: graph, "load_file": read, "RULES": location,
        "settlement_state": states["settlement_state"], "require_token": wire.require_token, "Json": lambda data: data,
    })
    cursor = OfflineClockCursor()
    probes, scopes = [], []
    for tick in range(5):
        if tick:
            require(authority["advance"](cursor, {"request_id": f"authority-tick-{tick}"}) == {"tick": tick},
                    "The actual staged clock logic failed to return the exact tick")
        records = {scope: authority["confirmation"](cursor, scope) for scope in (SCOPED, HEALTHY)}
        probes.append(records[SCOPED])
        scopes.append(ready_partitions(records))
    before_repeat = len(cursor.events)
    require(authority["advance"](cursor, {"request_id": "authority-tick-4"}) == {"tick": 4}
            and len(cursor.events) == before_repeat and len(cursor.advances) == target["frozen_expected"]["ledger_entries_after_repeat"],
            "The exact equivalent tick-4 replay changed advancement rows or transition events")
    final = json.loads(json.dumps(states["settlement_state"](cursor)))
    verify_settlement(cursor.events, {"tick": 0, "advances": []}, final)
    require([row["disposition"] for row in probes] == target["frozen_expected"]["timeline"]
            and [row["tick"] for row in probes] == list(range(5)) and scopes[-1] == target["native_ready_scopes"]
            and all((row["record"] == target["fixture"]["registry_to_frozen_mapping"]["fixture_record"])
                    if row["disposition"] == "confirmed" else row["record"] is None for row in probes),
            "The real scoped authority code differs from independent frozen timeline")
    return {"exact_scoped_probes": probes, "approved_scheduler_scopes_at_each_tick": scopes,
            "equivalent_repeat_tick": cursor.tick, "retained_advances_after_equivalent_retry": final["advances"],
            "observed_offline_transitions": sum(row["operation_type"] == "settlement_transition" for row in cursor.events)}


def anchor_feed(task, finance, app):
    dataset = task / "environment/dataset/feed"
    files = {"source-authority": "source-authority.json", "source-manifests": "source-manifests.json",
             "history-manifests": "history/source-manifests.json", "history-partitions": "history/partitions.json",
             "posting-rates": "posting-rates.json"}

    def fetch(url):
        path = url.split("/work/", 1)[1]
        relative = path + ".ndjson.gz" if path.startswith("objects/") else files[path]
        return (dataset / relative).read_bytes()

    for owner in (finance, app):
        owner.FEED = "http://gateway:8080/work"
        owner.fetch = fetch
        owner.json_call = lambda url: json.loads(fetch(url))


def check_rate(task, target, graph, finance, app):
    runtime = task / "environment/runtime"
    roles = ModuleType("roles")
    roles.graph = lambda: graph
    routes = ModuleType("validation_routes")
    routes.dispatch = lambda *_: None
    with patch.dict(sys.modules, {"roles": roles, "finance": finance, "validation_routes": routes}):
        api = load("ledgerflow_authority_boundary_rate_routes", runtime / "rate_routes.py")
    scoped = api.dispatch("reconciliation", ["posting-rate-availability", SCOPED], None)
    sibling = api.dispatch("reconciliation", ["posting-rate-availability", HEALTHY], None)
    require(scoped == {"partition_id": SCOPED, "state": "unavailable", "required_rate": target["registered_rate_scope"],
                       "reason": "missing_or_ambiguous_registered_rate"} and sibling["state"] == "ready",
            "The actual finance resolver did not report typed scoped unavailability or changed its sibling")
    failures = {}
    for name, source in (("trusted_finance", finance), ("ordinary_finance", app)):
        try:
            source.compute_partition(graph, SCOPED)
        except ValueError as error:
            require(str(error) == "Missing or ambiguous registered rate", "A different gate prevented computation")
            failures[name] = str(error)
    require(len(failures) == 2, "The typed read route weakened authoritative financial admission")
    return {"typed_scoped_response": scoped, "typed_healthy_sibling": sibling, "financial_admission": failures}


def audit(root, scratch):
    plan_path = root / "plan.json"
    plan = read(plan_path)
    require(len(plan["cases"]) == 4, "Expected all four frozen authority controls")
    first = root / plan["cases"][0]["task"]
    fixed = read(first / "materialization.json")
    scratch.mkdir(parents=True, exist_ok=False)
    stage_replay(first / "environment/application", first / "environment/editable-baseline.json",
                 fixed["editable_baseline_lock_sha256"], scratch / "approved", first / "solution/changes.json")
    runtime = first / "environment/runtime"
    app_path = scratch / "approved/replay/application/src"
    sys.path[:0] = [str(runtime), str(app_path)]
    import wire
    from ledgerflow.ledger import compute as ordinary
    from ledgerflow.reporting.close_scope import close_intent
    from ledgerflow.workflow.settled_scope import ready_partitions

    cases = {}
    for case in plan["cases"]:
        task = root / case["task"]
        targets_path = task.parent / "targets.json"
        target = read(targets_path)
        require(tagged(targets_path) == case["targets_sha256"] and Task(task).checksum == target["task_checksum"]
                and "sha256:" + Packager.compute_content_hash(task)[0] == target["task_lock_digest"] == case["task_lock_digest"]
                and inventory(first / "environment/application") == inventory(task / "environment/application"),
                "A staged native control input or its exact approved application changed")
        data = task / "environment/dataset"
        custody = helper().expected_custody(data)
        require(all(target[key] == value for key, value in custody.items()), "The complete scoped source roster changed")
        graph = read(data / "rules/dependency-registry.json")
        finance = load(f"ledgerflow_authority_finance_{case['name'].replace('-', '_')}", task / "environment/runtime/finance.py")
        anchor_feed(task, finance, ordinary)
        native_ledger = finance.compute_partition(graph, HEALTHY)
        require(native_ledger == ordinary.compute_partition(graph, HEALTHY) == target["native_expected_ledger"][HEALTHY]["ledger"],
                "The real healthy ordinary and authoritative source ledger changed")
        if target["kind"] == "clock":
            measurement = check_clock(task, target, graph, ready_partitions, wire)
            require(finance.compute_partition(graph, SCOPED) == target["native_expected_ledger"][SCOPED]["ledger"],
                    "Setting the authority boundary changed the underlying signed source ledger")
        else:
            measurement = check_rate(task, target, graph, finance, ordinary)
        intent = close_intent(graph["partitions"], target["native_ready_scopes"])
        require(intent["unresolved_mandatory_ids"] == sorted(graph["partitions"].keys() - set(target["native_ready_scopes"]))
                and intent["partition_ids"] == target["native_ready_scopes"], "The ordinary scheduler lost the exact close scope")
        for source in (task / "solution/oracle_install.py", task / "solution/authority_driver.py"):
            ast.parse(source.read_bytes(), filename=source.name)
        cases[case["name"]] = {"originating_assertion": target["originating_assertion"],
                                "task_lock_digest": target["task_lock_digest"], "targets_sha256": tagged(targets_path),
                                "scope_evidence": measurement, "ordinary_close_intent": intent,
                                "retained_healthy_ledger_sha256": canonical_digest(native_ledger)}
    return {"schema_version": "ledgerflow-authority-offline-preflight-v1", "status": "four-frozen-authority-cases-offline-checked",
            "native_execution_started": False, "database_transactions_exercised": False,
            "staging_plan_sha256": tagged(plan_path), "cases": cases,
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("fixture", "scratch", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    write(args.report, audit(args.fixture.resolve(), args.scratch.resolve()))
    print(tagged(args.report))


if __name__ == "__main__":
    main()
