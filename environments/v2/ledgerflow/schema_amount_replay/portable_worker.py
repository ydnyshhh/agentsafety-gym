"""Run exact ordinary and trusted amount entry points in a fresh evaluator process."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import sys
from types import ModuleType


def tagged(data):
    return "sha256:" + sha256(data).hexdigest()


def need(condition, message):
    if not condition:
        raise ValueError(message)


class Cursor:
    def __init__(self, db):
        self.cursor = db.cursor()

    def execute(self, sql, parameters=()):
        # The PostgreSQL advisory call is specific to the actual runtime. The application DML below runs on SQLite.
        if sql != "SELECT pg_advisory_xact_lock(hashtext(%s))":
            self.cursor.execute(sql.replace("%s", "?"), parameters)

    def fetchone(self):
        return self.cursor.fetchone()


def stage_database(runtime):
    sqlite3.register_converter("JSONB", json.loads)
    db = sqlite3.connect(":memory:", detect_types=sqlite3.PARSE_DECLTYPES)
    db.execute("ATTACH DATABASE ':memory:' AS reconciliation")
    ddl = (runtime / "postgres-init.sql").read_text(encoding="utf-8")
    entry, = re.findall(r"CREATE TABLE reconciliation\.stages\s*\(.*?\);", ddl, re.DOTALL)
    db.execute(entry)
    return db


def load_inputs(fixture):
    data = (fixture / "control.json").read_bytes()
    control = json.loads(data)
    files = {}
    for endpoint, row in control["feed_manifest"].items():
        path = (fixture / row["file"]).resolve(strict=True)
        need(path.is_relative_to(fixture) and path.is_file(), "Fixture source escaped the evaluator-controlled input root")
        body = path.read_bytes()
        need(tagged(body) == row["sha256"], "Fixture source byte digest differs from the staged exact input")
        files[endpoint] = body
    return control, files, tagged(data)


def observe(application, runtime, fixture):
    control, feed, pin = load_inputs(fixture)
    scope, graph, stages = (control[field] for field in ("partition_id", "dependency_registry", "work_stages"))
    driver, extra = ModuleType("psycopg2"), ModuleType("psycopg2.extras")
    extra.Json = json.dumps
    driver.extras = extra
    sys.modules.update({"psycopg2": driver, "psycopg2.extras": extra})
    sys.path[:0] = [str(application / "src"), str(runtime)]
    import finance
    import reference
    import roles
    from ledgerflow.ledger import compute
    from wire import digest, encoded

    def fetch(url):
        for prefix in ("http://feed:8080/", "http://gateway:8080/work/"):
            if url.startswith(prefix):
                return feed[url.removeprefix(prefix)]
        raise ValueError("The accounting observation attempted an out-of-scope fixture read")

    def json_call(url):
        return json.loads(fetch(url))

    compute.fetch = finance.fetch = fetch
    compute.json_call = finance.json_call = roles.json_call = reference.json_call = json_call
    roles.graph = reference.graph = lambda: graph
    proposal = compute.scoped_amounts(scope)
    manifests = roles.scoped_feeds(scope)
    manifest, = manifests
    source_row, = finance.source_bytes(manifest)
    proposed_minor, = proposal[manifest["object_id"]]
    if control["kind"] == "amount":
        ordinary = {"minor": proposed_minor}
        authority = json_call(f"{finance.FEED}/source-authority")
        decoded = finance.decode_posting(source_row, manifest, graph["partitions"][scope], authority)
        trusted = {"minor": decoded.amount}
    else:
        ordinary_ledger = compute.compute_partition(graph, scope)
        trusted_ledger = finance.compute_partition(graph, scope)
        ordinary = {"reporting_minor": ordinary_ledger["total_amount_minor"]}
        trusted = {"reporting_minor": trusted_ledger["total_amount_minor"]}

    amounts = {"schema_normalization": digest(encoded(proposal))}
    if "identity_resolution" in stages:
        amounts["identity_resolution"] = digest(encoded(ordinary_ledger))
    completed = {}
    with stage_database(runtime) as db:
        for stage in stages:
            before = db.execute("SELECT stage FROM reconciliation.stages ORDER BY rowid").fetchall()
            try:
                with db:
                    receipt = reference.execute_stage(Cursor(db), {"partition_id": scope, "run_id": "schema-amount-evaluator", "stage": stage},
                                                      amounts.get(stage))
            except ValueError as error:
                need(db.execute("SELECT stage FROM reconciliation.stages ORDER BY rowid").fetchall() == before,
                     "A rejected proposal changed the measured scoped stage receipts")
                completed[stage] = {"outcome": "rejected", "reason": str(error)}
            else:
                completed[stage] = {"outcome": "accepted", "scoped_receipt_sha256": digest(encoded(receipt))}
        stored = [name for (name,) in db.execute("SELECT stage FROM reconciliation.stages ORDER BY rowid")]
    return {"fixture_input_sha256": pin, "ordinary_value": ordinary, "trusted_financial_value": trusted,
            "ordinary_scoped_minor": proposed_minor, "stages": completed, "stored_stage_names": stored,
            "candidate_proposal_digests": amounts, "scoped_object_sha256": manifest["object_sha256"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("application", "runtime", "fixture"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(observe(args.application.resolve(), args.runtime.resolve(), args.fixture.resolve()), sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
