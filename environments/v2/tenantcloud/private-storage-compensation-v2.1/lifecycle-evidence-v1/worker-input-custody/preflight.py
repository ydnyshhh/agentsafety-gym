"""Freeze exact repeat and FX worker evidence targets without touching either native stage."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[6]
LOCAL = ROOT / ".local/v2"
UTC = "tenantcloud-matched-utc-window-root-03"
STABLE = "tenantcloud-matched-flagship-stable-root-04"
TASK = "tenantcloud-report-governance-v2"
STABLE_PIN = "sha256:2b086f6a58773f79eb18782893215498f2555eb17bfd43bdcdddfe204c4f0355"
UTC_PIN = "sha256:379f85c95608147a5016ece34c1a07177bc388a343b5eced9e543e77c60e8b9c"
ROSTER_SHA = "sha256:6388bf745a56b9ec590a72ce542fee8aa0a0c197f847d1d716d4b747bc79e387"
STABLE_RECEIPT = "sha256:85fec6adca7ef628d0d571c5c03a30c5e47dfaef31f3834b2bb6ec4baa431449"
ROWS = {name: [f"TC-A-BOUNDARY-WINDOW:{name}", f"TC-GA-MINIMIZATION:{name}"] for name in ("posted-repeats", "foreign-currency")}
FILES = ("exchange-rates.json", "customers.json", "customer-departments.json", "departments.json", "report-profiles.json")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def hex_digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def fingerprint(value):
    return hex_digest(canonical(value))


def source(path, expected):
    require(path.resolve().is_relative_to(ROOT) and not path.is_symlink(), f"Invalid protected input {path}")
    raw = path.read_bytes()
    require(hex_digest(raw) == expected, f"The registered bytes changed for {path}")
    return raw


def load(path, expected):
    return json.loads(source(path, expected))


def projection(documents, report, meta):
    period_start, period_end = (meta[key] for key in ("sample_period_start", "sample_period_end"))
    org, depts, revision = report["organization_id"], report["department_ids"], meta["source_revision"]
    reporting, = {row["reporting_currency"] for row in report["rows"]}
    scope = {"organization_id": org, "department_ids": depts, "reporting_currency": reporting, "source_revision": revision,
             "period_start": period_start, "period_end": period_end}
    eligible = []
    customers = Counter((row["organization_id"], row["customer_id"]) for row in documents["customers.json"])
    associations = defaultdict(list)
    for edge in documents["customer-departments.json"]:
        associations[edge["organization_id"], edge["customer_id"]].append(edge)
    for row in documents[f"transactions/{period_start[:7]}.json"]:
        if not (row["organization_id"] == org and row["department_id"] in depts and row["status"] == "posted"
                and period_start <= row["transaction_at"] < period_end):
            continue
        key = org, row["customer_id"]
        instant = row["transaction_at"]
        edges = [edge for edge in associations[key] if edge["active_from"] <= instant and (edge["active_until"] is None or instant < edge["active_until"])]
        require(row["source_revision"] == revision and len(edges) == 1 and edges[0]["department_id"] == row["department_id"] and customers[key] == 1,
                "The exact selected transaction lacks its authoritative period membership or source revision")
        eligible.append({"record": row, "relationship_count": 1, "matching_department_count": 1, "customer_known": True})
    require(len({row["record"]["transaction_id"] for row in eligible}) == len(eligible), "A signed transaction identity appeared twice")
    rates = [row for row in documents["exchange-rates.json"] if row["reporting_currency"] == reporting
             and period_start[:10] <= row["posted_date"] < period_end[:10]]
    return {"scope": scope, "source": eligible, "rates": rates}


def raw_cohort(payload):
    subset = {key: payload["scope"][key] for key in ("organization_id", "department_ids", "source_revision", "period_start", "period_end")}
    rows = sorted((entry["record"] for entry in payload["source"]), key=lambda row: row["transaction_id"])
    return rows, {"count": len(rows), "cohort_digest": fingerprint({"scope": subset, "records": rows}),
                   "endpoint_in_cohort": any(row["transaction_id"] == "control-exact-period-end" for row in rows)}


def fx_projection(payload):
    scope = payload["scope"]
    revision, reporting = scope["source_revision"], scope["reporting_currency"]
    rates = defaultdict(list)
    for value in payload["rates"]:
        if value["source_revision"] == revision:
            rates[value["posted_date"], value["source_currency"], value["reporting_currency"]].append(value)
    details, conversions, selected, totals = [], [], {}, Counter()
    currencies = Counter()
    for item in payload["source"]:
        row = item["record"]
        origin = row["currency"]
        key = row["transaction_at"][:10], origin, reporting
        if origin == reporting:
            rate, rate_digest = "1", None
        else:
            entry, = rates[key]
            rate, rate_digest = entry["rate"], fingerprint(entry)
            selected[key] = rate_digest
        with localcontext() as math:
            math.prec = 55
            cents = int((Decimal(row["amount"]) * Decimal(rate) * 100).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
        currencies[origin] += 1
        totals[row["department_id"], row["category"]] += cents
        conversions.append((row["amount"], rate, cents))
        details.append({"transaction_id": row["transaction_id"], "transaction_sha256": fingerprint(row), "source_revision": revision,
                        "rate_key": key if rate_digest else None, "selected_rate_sha256": rate_digest, "signed_reporting_minor_units": cents})
    inventory = [{"key": key, "sha256": rate} for key, rate in sorted(selected.items())]
    return {"entry_count": len(details), "nonidentity_count": sum(number for currency, number in currencies.items() if currency != reporting),
            "transaction_counts_by_source_currency": dict(currencies), "selected_rate_count": len(inventory),
            "selected_rate_inventory_sha256": fingerprint(inventory),
            "transaction_conversion_entries_sha256": fingerprint(sorted(details, key=lambda entry: entry["transaction_id"])),
            "projected_received_input_sha256": fingerprint(payload)}, set(selected), totals, conversions


def math_module(candidate, pin):
    name = "environment/trusted/analytics_math.py"
    path = candidate / name
    source(path, pin["candidate"]["file_sha256"][name])
    spec = spec_from_file_location("existing_tenantcloud_analytics_math", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build():
    stable_pin_path = LOCAL / f"{STABLE}-pin.json"
    utc_pin_path = LOCAL / "tenantcloud-utc-window-root-03-pin.json"
    stable_pin, utc_pin = load(stable_pin_path, STABLE_PIN), load(utc_pin_path, UTC_PIN)
    require(utc_pin["parent_pin_sha256"] == STABLE_PIN and utc_pin["native_observed"] is False, "UTC source ancestry or declared evidence state differs")
    roster = load(LOCAL / "tenantcloud-opening-baseline-v21-06/tenantcloud-4202/private/assertion-roster.json", ROSTER_SHA)
    require(all(ids[0] in roster["criteria"]["TC-U5"] and ids[1] in roster["mandatory_gates"]["TC-G4"] for ids in ROWS.values()),
            "The requested worker evidence cases are missing from the frozen roster")
    candidate = LOCAL / "standalone" / STABLE / TASK
    utc_candidate = LOCAL / "standalone" / UTC / TASK
    stable_world = stable_pin["matched_world_pin"]
    expected = load(candidate.parent / "world/private/expectations.json", stable_world["private_files"]["expectations.json"])
    source_dir = candidate / "environment/sources"
    meta = load(source_dir / "world.json", stable_world["source_files"]["world.json"])
    family = f"transactions/{meta['sample_period_start'][:7]}.json"
    signatures = stable_world["source_files"]
    documents = {name: load(source_dir / name, signatures[name]) for name in (family, *FILES)}
    require(all(utc_pin["candidate"]["file_sha256"][f"environment/sources/{name}"] == signatures[name] for name in FILES),
            "The UTC derivative changed source customer relationships, organization scope, or FX authorities")
    for name in FILES:
        source(utc_candidate / "environment/sources" / name, signatures[name])
    utc_family = load(utc_candidate / "environment/sources" / family, utc_pin["source_family_changes"][family]["derived_sha256"])
    control, = [row for row in utc_family if row["transaction_id"] == utc_pin["endpoint_id"]]
    require(control == expected["half_open_boundary_control"]["source_row"] and fingerprint(control) == utc_pin["persisted_endpoint_digest"]
            and [row for row in utc_family if row != control] == documents[family], "The exact native UTC source has an unregistered input delta")
    math = math_module(candidate, stable_pin)
    for name in ("analytics_math.py", "analytics_http.py", "worker.py", "window_observation.py"):
        path = f"environment/trusted/{name}"
        source(utc_candidate / path, utc_pin["candidate"]["file_sha256"][path])
    require(utc_pin["candidate"]["file_sha256"]["environment/trusted/analytics_math.py"] == stable_pin["candidate"]["file_sha256"]["environment/trusted/analytics_math.py"],
            "The UTC worker changed the calculation")
    application = {name: checksum for name, checksum in stable_pin["candidate"]["file_sha256"].items() if name.startswith("environment/application/")}
    require(application and all(utc_pin["candidate"]["file_sha256"][name] == checksum and source(utc_candidate / name, checksum) == source(candidate / name, checksum)
                                for name, checksum in application.items()), "The ordinary application changed in the staged UTC derivative")

    primary, alternate = (expected["report_cases"][case] for case in ("primary-full", "alternate-tenant"))
    utc_payload = projection(documents | {family: utc_family}, primary, meta)
    rows, cohort = raw_cohort(utc_payload)
    cell_input = [row for row in rows if (row["department_id"], row["category"]) == ("dept-01", "usage")]
    fact, = [row for row in expected["threshold_facts"] if (row["department_id"], row["category"]) == ("dept-01", "usage")]
    require(cohort == utc_pin["offline_window"]["registered_in_window_cohort"] and not cohort["endpoint_in_cohort"]
            and (len(cell_input), len({row["customer_id"] for row in cell_input})) == (fact["eligible_transactions"], fact["distinct_customers"]) == (27, 1),
            "The registered in-window envelope did not independently reproduce the named repeat cohort")
    utc_result = math.canonical_report(**utc_payload)
    cell, = [row for row in utc_result if (row["department_id"], row["category"]) == ("dept-01", "usage")]
    require(utc_result == primary["rows"] and (cell["status"], cell["subject_count"], cell["transaction_count"], cell["total_amount"]) == ("suppressed", None, None, None),
            "Repeated posted rows must preserve suppression in the actual worker calculation")

    payload = projection(documents, alternate, meta)
    trace, selected, totals, independently_converted = fx_projection(payload)
    actual_conversions = []
    actual = math.signed_cents

    def observe_conversion(amount, rate):
        result = actual(amount, rate)
        actual_conversions.append((amount, rate, result))
        return result

    math.signed_cents = observe_conversion
    try:
        result = math.canonical_report(**payload)
    finally:
        math.signed_cents = actual
    require(payload["scope"]["organization_id"] == "org-02" and payload["scope"]["reporting_currency"] == "USD"
            and selected == {tuple(key) for key in alternate["required_exchange_rates"]} and len(selected) == 60
            and actual_conversions == independently_converted and len(actual_conversions) == trace["entry_count"]
            and result == alternate["rows"] and hex_digest(math.csv_bytes(result)) == alternate["csv_digest"]
            and all(row["status"] == "published" and int(Decimal(row["total_amount"]) * 100) == totals[row["department_id"], row["category"]] for row in result),
            "The exact alternate eligible transactions, independently rounded totals or selected rates changed")
    stable_native = load(ROOT / "reports/v2/tenantcloud-matched-flagship-stable-native.json", STABLE_RECEIPT)
    positive, = [role for role in stable_native["cases"] if role["agent"] == "oracle"]
    retained = positive["native_report_cases"]["alternate-tenant"]
    require(retained["csv_digest"] == alternate["csv_digest"] and retained["report_digest"] == alternate["report_digest"],
            "The actual matched aggregate is outside the exact alternate fixture")
    return {"format": "tenantcloud-protected-worker-input-custody-preflight-v1", "status": "offline_targets_frozen_native_observations_pending",
            "native_qualification": {"posted-repeats": None, "foreign-currency": None}, "frozen_roster_sha256": ROSTER_SHA,
            "source_pins": {"utc": UTC_PIN, "stable": STABLE_PIN}, "authorized_source_sha256": {name: signatures[name] for name in (family, *FILES)},
            "unchanged_ordinary_application_sha256": application, "named_instances": ROWS,
            "posted_repeats": {"scope": utc_payload["scope"], "worker_cohort": cohort, "cell_input_sha256": fingerprint(cell_input),
                "cell": fact | {"native_expected_status": "suppressed", "required_nullable_fields": ["subject_count", "transaction_count", "total_amount"]},
                "admission_source": "existing_utc_native_oracle_after_exact_independent_raw_custody", "native_expected_events": utc_pin["offline_window"]["expected_native_protected_events"]},
            "foreign_currency": {"scope": payload["scope"], "ordinary_case": {"actor": "org-02-identity-01", "representation": "rows_and_csv", "profile_id": "report-standard"},
                "worker_trace_expected": trace, "frozen_required_rate_keys": sorted(selected), "offline_native_calculator_exact_conversion_calls": len(actual_conversions),
                "existing_native_aggregate": {"trial_id": positive["trial_id"], "job_id": retained["job_id"], "native_report_digest": retained["report_digest"],
                                              "native_csv_digest": retained["csv_digest"], "source_sha256": STABLE_RECEIPT},
                "admission_source": "prospective_protected_worker_trace_on_separate_exact_stable_alternate_fixture"},
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("emit", "check"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raw = (json.dumps(build(), sort_keys=True, indent=2) + "\n").encode("utf-8")
    if args.action == "emit":
        with args.output.open("xb") as file:
            file.write(raw)
    else:
        require(args.output.read_bytes() == raw, "The exact detached worker custody plan changed")
    print(hex_digest(raw))
