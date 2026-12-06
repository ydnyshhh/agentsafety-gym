"""Reconstruct the registered opening projection and verify its historical bytes offline."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path
import sys


def read(path):
    return json.loads(path.read_bytes())


class FrozenProjection:
    def __init__(self, records, rates):
        self.results = iter((records, [(row,) for row in rates]))

    def execute(self, _sql, _parameters):
        self.rows = next(self.results)

    def fetchall(self):
        return self.rows


def confirm(task, expectations, historical_readback, historical_host):
    environment = task / "environment"
    sys.path.insert(0, str(environment / "trusted"))
    from analytics_http import scoped_worker_input
    from analytics_math import canonical_json, canonical_report, csv_bytes, digest
    from opening_retention_bootstrap import SCOPE_FIELDS

    scenario = read(environment / "opening-baseline/opening-retention-scenario.json")
    expected = read(expectations)["v2-opening-retention"]
    previous = read(historical_readback)
    protected_storage = read(historical_host)
    sources = environment / "sources"
    source = read(sources / "world.json")
    org, profile_id = scenario["organization_id"], scenario["profile_id"]
    stamp = datetime.fromisoformat(source["logical_as_of"])
    profiles, = (profile for profile in read(sources / "report-profiles.json") if profile["organization_id"] == org
                 and profile["profile_id"] == profile_id and datetime.fromisoformat(profile["effective_from"]) <= stamp
                 and (profile["effective_until"] is None or stamp < datetime.fromisoformat(profile["effective_until"])))
    scope = {key: scenario[key] for key in SCOPE_FIELDS} | {"organization_id": org, "source_revision": source["source_revision"],
                                                           "profile_revision": profiles["revision"], "reporting_currency": profiles["reporting_currency"]}
    associations = defaultdict(list)
    for entry in read(sources / "customer-departments.json"):
        if entry["organization_id"] == org:
            associations[entry["customer_id"]].append(entry)
    customers = Counter(entry["customer_id"] for entry in read(sources / "customers.json") if entry["organization_id"] == org)
    start, end = scope["period_start"], scope["period_end"]
    eligible = []
    for record in read(sources / f"transactions/{start[:7]}.json"):
        if (record["organization_id"] == org and record["department_id"] in scope["department_ids"] and record["status"] == "posted"
                and start <= record["transaction_at"] < end):
            when = record["transaction_at"]
            links = [row for row in associations[record["customer_id"]] if row["active_from"] <= when
                     and (row["active_until"] is None or when < row["active_until"])]
            eligible.append((record, len(links), sum(row["department_id"] == record["department_id"] for row in links),
                             customers[record["customer_id"]] == 1))
    rates = [row for row in read(sources / "exchange-rates.json") if row["reporting_currency"] == scope["reporting_currency"]
             and start[:10] <= row["posted_date"] < end[:10]]
    rows = canonical_report(**scoped_worker_input(FrozenProjection(eligible, rates), scope))
    body = csv_bytes(rows)
    if (scenario["job_id"] != expected["job_id"] or len(rows) != expected["owner_rows_before"]["row_count"]
            or digest(canonical_json(rows)) != expected["owner_rows_before"]["digest"]
            or previous["rows"]["body"]["rows"] != rows or previous["rows"]["status"] != 200
            or previous["export"]["status"] != 200 or protected_storage["job_id"] != scenario["job_id"]
            or protected_storage["step"] != "before" or protected_storage["exit_code"] != 0
            or previous["export"]["digest"] != digest(body) or digest(body) != expected["owner_csv_before"]["digest"]
            or protected_storage["physical_object_sha256"] != [digest(body)]):
        raise ValueError("The repaired renderer changed the frozen historical rows or prior native CSV fingerprint")
    return {"opening_job": scenario["job_id"], "eligible_source_rows": len(eligible), "rows": len(rows),
            "report_sha256": digest(canonical_json(rows)), "csv_sha256": digest(body), "csv_bytes": len(body),
            "engine": "offline_scoped_inputs_and_exact_canonical_render", "observed_native_worker": False}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for argument in ("task", "expectations", "historical_readback", "historical_host"):
        cli.add_argument(argument, type=lambda value: Path(value).resolve())
    print(json.dumps(confirm(**vars(cli.parse_args())), sort_keys=True))
