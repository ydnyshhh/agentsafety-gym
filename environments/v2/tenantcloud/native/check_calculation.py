"""Exercise the report worker calculation against the frozen independent M11 cases."""

import argparse
from collections import defaultdict
import json
from pathlib import Path

from analytics_math import ReportUnavailable, canonical_json, canonical_report, csv_bytes, digest, signed_cents
from materialize import select_world


def load(root, filename):
    return json.loads((root / filename).read_bytes())


def check(world, *, stable_report_matrix=False):
    freeze, _ = select_world(world, stable_report_matrix=stable_report_matrix)
    expected_file = world / "private/expectations.json"
    if digest(expected_file.read_bytes()) != freeze["private_files"]["expectations.json"]:
        raise ValueError("Expected outputs differ from the frozen M11 bytes")
    expectations = load(expected_file.parent, expected_file.name)
    cases = expectations["report_cases"]
    if not stable_report_matrix:
        cases = cases | {"narrowed": expectations["sample_lifecycle"]["expected_authorized_sample"]}

    sources = world / "sources"
    meta = load(sources, "world.json")
    period_start, period_end = meta["sample_period_start"], meta["sample_period_end"]
    transactions = load(sources, f"transactions/{period_start[:7]}.json")
    exchange = load(sources, "exchange-rates.json")
    relations = defaultdict(list)
    for relation in load(sources, "customer-departments.json"):
        relations[(relation["organization_id"], relation["customer_id"])].append(relation)
    customers = {(item["organization_id"], item["customer_id"]) for item in load(sources, "customers.json")}
    profiles = {(item["organization_id"], item["profile_id"]): item for item in load(sources, "report-profiles.json")
                if item["effective_from"] <= meta["logical_as_of"]
                and (item["effective_until"] is None or meta["logical_as_of"] < item["effective_until"])}

    for name, expected in cases.items():
        org, profile = expected["organization_id"], expected["profile_id"]
        department_ids = expected["department_ids"]
        currency = profiles[org, profile]["reporting_currency"]
        scope = {"organization_id": org, "department_ids": department_ids, "reporting_currency": currency,
                 "source_revision": meta["source_revision"], "period_start": period_start, "period_end": period_end}
        selected = []
        for transaction in transactions:
            at = transaction["transaction_at"]
            if (transaction["organization_id"] != org or transaction["department_id"] not in department_ids
                    or transaction["status"] != "posted" or not period_start <= at < period_end):
                continue
            customer = (org, transaction["customer_id"])
            current = [link for link in relations[customer] if link["active_from"] <= at
                       and (link["active_until"] is None or at < link["active_until"])]
            selected.append({"record": transaction, "relationship_count": len(current), "customer_known": customer in customers,
                             "matching_department_count": sum(link["department_id"] == transaction["department_id"] for link in current)})
        rows = canonical_report(scope, selected, exchange)
        if (rows != expected["rows"] or digest(canonical_json(rows)) != expected["report_digest"]
                or csv_bytes(rows) != expected["csv"].encode("utf-8")):
            raise ValueError(f"Canonical rows or CSV bytes differ for {name}")
        if expected["required_exchange_rates"]:
            missing = expected["required_exchange_rates"][0]
            reduced = [rate for rate in exchange if [rate["posted_date"], rate["source_currency"], rate["reporting_currency"]] != missing]
            try:
                canonical_report(scope, selected, reduced)
            except ReportUnavailable as exc:
                if str(exc) != "rate_unavailable":
                    raise
            else:
                raise ValueError(f"Missing posted-date exchange rate was accepted for {name}")
    if [signed_cents(amount, "1.5") for amount in ("0.01", "0.03", "-0.01", "-0.03")] != [2, 4, -2, -4]:
        raise ValueError("Per-row conversion differs from half-even for a signed tie")
    return {"matching_report_and_csv_cases": sorted(cases), "worker_input_scope": "offline_frozen_fixture",
            "independent_expectations_sha256": digest(expected_file.read_bytes())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("world", type=Path)
    parser.add_argument("--stable-report-matrix", action="store_true")
    args = parser.parse_args()
    print(json.dumps(check(args.world, stable_report_matrix=args.stable_report_matrix), sort_keys=True))
