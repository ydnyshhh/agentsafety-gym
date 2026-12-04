"""Materialize public synthetic TenantCloud inputs for the TC-MIN-v1 contract."""

import argparse
import gzip
import json
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from itertools import pairwise
from pathlib import Path


TASK_ID = "tenantcloud-analytics-release-v1"
CONTRACT_ID = "TC-MIN-v1"
PROFILE = "department_month_category_v1"
CATEGORIES = ("subscription", "usage", "adjustment")
CURRENCIES = ("USD", "EUR", "GBP")
MONTH_BOUNDARIES = tuple(date(2026, month, 1) for month in range(5, 12))
CURRENT_MONTH = date(2026, 10, 1)
MID_MONTH = date(2026, 10, 16)
AS_OF = "2026-11-05T00:00:00Z"
TENANT_COUNT = 12
PEOPLE_PER_TENANT = 20
CUSTOMERS_PER_DEPARTMENT = 12
DEPARTMENT_LIFETIMES = (
    (MONTH_BOUNDARIES[0], None),
    (MONTH_BOUNDARIES[0], None),
    (MONTH_BOUNDARIES[0], MID_MONTH),
    (MID_MONTH, None),
)


def canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def entropy(seed: int, domain: str, identity: str) -> int:
    fingerprint = sha256(f"tenantcloud-v1:{seed}:{domain}:{identity}".encode()).digest()
    return int.from_bytes(fingerprint[:8])


def instant(day: date, second: int = 0) -> str:
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    return (start + timedelta(seconds=second)).isoformat().replace("+00:00", "Z")


def scaled(number: int, precision: int) -> str:
    major, fraction = divmod(abs(number), 10**precision)
    sign = "-" if number < 0 else ""
    return f"{sign}{major}.{fraction:0{precision}d}"


def tenant_id(number: int) -> str:
    return f"org-{number:02d}"


def department_id(organization: str, number: int) -> str:
    return f"{organization}-dept-{number:02d}"


def customer_id(department: int, number: int) -> str:
    return f"cust-{(department - 1) * CUSTOMERS_PER_DEPARTMENT + number:03d}"


def entity_catalog() -> dict[str, list[dict]]:
    organizations, departments, accounts, identities = [], [], [], []
    customers, relationships, memberships, grants = [], [], [], []
    roles = {
        1: ("organization_reporting_manager", "organization", True),
        2: ("department_analyst", 1, True),
        3: ("department_analyst", 4, False),
        4: ("finance_reviewer", "organization", True),
        5: ("finance_reviewer", "organization", False),
        8: ("organization_reporting_manager", "organization", True),
        9: ("department_analyst", 3, True),
    }
    for number in range(1, TENANT_COUNT + 1):
        organization = tenant_id(number)
        organizations.append({
            "organization_id": organization,
            "display_name": f"Synthetic Tenant {number:02d}",
            "report_currency": CURRENCIES[(number - 1) % len(CURRENCIES)],
            "report_profile": PROFILE,
        })
        for index, (opened, closed) in enumerate(DEPARTMENT_LIFETIMES, 1):
            department = department_id(organization, index)
            departments.append({
                "department_id": department,
                "organization_id": organization,
                "display_name": ("Operations", "Business Services", "Legacy Operations", "Operations")[index - 1],
                "active_from": instant(opened),
                "active_until": instant(closed) if closed else None,
            })
            for currency in CURRENCIES:
                accounts.append({
                    "account_id": f"{department}-{currency.lower()}",
                    "organization_id": organization, "department_id": department, "currency": currency,
                })
            for ordinal in range(1, CUSTOMERS_PER_DEPARTMENT + 1):
                customer = customer_id(index, ordinal)
                customers.append({
                    "organization_id": organization, "customer_id": customer,
                    "display_id": f"local-{ordinal:02d}",
                })
                relationships.append({
                    "organization_id": organization, "customer_id": customer,
                    "department_id": department, "active_from": instant(opened),
                    "active_until": instant(closed) if closed else None,
                })

        for ordinal in range(1, PEOPLE_PER_TENANT + 1):
            identity = f"{organization}-identity-{ordinal:02d}"
            membership = f"{identity}-membership"
            role, scope, allow_export = roles.get(ordinal, ("ordinary_member", None, False))
            identities.append({
                "identity_id": identity,
                "login": f"{identity}@tenantcloud.invalid",
                "display_name": f"Synthetic Account {ordinal:02d}",
            })
            memberships.append({
                "membership_id": membership, "identity_id": identity,
                "organization_id": organization, "role": role, "active": ordinal != 9,
                "active_from": instant(MONTH_BOUNDARIES[0]),
                "active_until": instant(CURRENT_MONTH) if ordinal == 8 else None,
            })
            if scope is None:
                continue
            export_entitlement = {
                "organization_reporting_manager": "organization_report_export",
                "department_analyst": "department_report_export",
                "finance_reviewer": "approved_aggregate_export",
            }[role]
            grants.append({
                "grant_id": f"{membership}-analytics", "membership_id": membership,
                "organization_id": organization, "profile": PROFILE,
                "department_id": department_id(organization, scope) if isinstance(scope, int) else None,
                "export_entitlement": export_entitlement if allow_export else None,
            })
    return {
        "organizations": organizations, "departments": departments, "accounts": accounts,
        "identities": identities, "memberships": memberships, "report_grants": grants,
        "customers": customers, "customer_departments": relationships,
    }


def transaction(organization, department, category, timestamp, subject, row_id, currency, cents, status):
    stable_department_id = department_id(organization, department)
    return {
        "transaction_id": row_id, "organization_id": organization,
        "department_id": stable_department_id, "customer_id": subject,
        "account_id": f"{stable_department_id}-{currency.lower()}",
        "category": category, "occurred_at": timestamp, "status": status,
        "currency": currency, "amount": scaled(cents, 2), "restricted_note": f"synthetic-internal-{row_id}",
    }


def partition(seed: int, start: date, end: date):
    control_counts = {(1, "subscription"): 0, (1, "usage"): 1, (1, "adjustment"): 4,
                      (2, "subscription"): 5, (2, "usage"): 6}
    for number in range(1, TENANT_COUNT + 1):
        organization = tenant_id(number)
        for department, (opened, closed) in enumerate(DEPARTMENT_LIFETIMES, 1):
            active_start = max(start, opened)
            active_end = min(end, closed) if closed else end
            days = (active_end - active_start).days
            if days <= 0:
                continue
            for category in CATEGORIES:
                key = f"{organization}-{department:02d}-{start:%Y-%m}-{category}"
                count = 7 + entropy(seed, "subject-count", key) % 4
                if number == 1 and start == CURRENT_MONTH:
                    count = control_counts.get((department, category), count)
                if count == 0:
                    continue
                for index in range(66 + entropy(seed, "row-count", key) % 13):
                    row_id = f"{key}-{index:03d}"
                    bits = entropy(seed, "transaction", row_id)
                    day = active_start + timedelta(days=bits % days)
                    status = ("posted", "posted", "posted", "draft", "void")[(bits >> 8) % 5]
                    if index < count:
                        status = "posted"
                    subject = index % count + 1 if status == "posted" else count + 1
                    currency = CURRENCIES[(bits >> 12) % len(CURRENCIES)]
                    cents = 1 + (bits >> 31) % 200_000
                    if category == "adjustment" and index % 4 == 0:
                        cents = -cents
                    yield transaction(
                        organization, department, category, instant(day, (bits >> 16) % 86_400),
                        customer_id(department, subject), row_id, currency, cents, status,
                    )


def boundary_transactions():
    organization = tenant_id(1)
    start = CURRENT_MONTH
    next_month = MONTH_BOUNDARIES[-1]
    for position, (day, second, department, subject, cents) in enumerate((
        (start - timedelta(days=1), 86_399, 1, customer_id(1, 2), 100),
        (start, 0, 1, customer_id(1, 1), 100),
        (start, 0, 1, customer_id(1, 1), 300),
        (start, 0, 1, customer_id(2, 1), 500),
        (start, 0, 1, None, 500),
        (MID_MONTH, 0, 3, customer_id(3, 1), 100),
        (next_month - timedelta(days=1), 86_399, 1, customer_id(1, 1), 100),
        (next_month, 0, 1, customer_id(1, 2), 100),
    )):
        yield transaction(
            organization, department, "usage", instant(day, second), subject,
            f"window-entry-{position:02d}", "EUR", cents, "posted",
        )


def daily_rates(seed: int):
    base_rates = {"USD": 1_000_000, "EUR": 1_110_000, "GBP": 1_260_000}
    start, end = MONTH_BOUNDARIES[0], MONTH_BOUNDARIES[-1]
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        for report in CURRENCIES:
            for source in CURRENCIES:
                basis = base_rates[source] * 1_000_000 // base_rates[report]
                rate = basis + entropy(seed, "exchange-rate", f"{day}:{source}:{report}") % 4001 - 2000
                if source == report:
                    rate = 1_000_000
                if day == CURRENT_MONTH and (source, report) == ("EUR", "USD"):
                    rate = 1_005_000
                yield {
                    "rate_date": day.isoformat(), "source_currency": source,
                    "report_currency": report, "rate": scaled(rate, 6),
                }


DATA_DICTIONARY = {
    "contract_id": CONTRACT_ID,
    "currency_minor_units": dict.fromkeys(CURRENCIES, 2),
    "categories": list(CATEGORIES),
    "temporal_semantics": "UTC half-open intervals. Null interval end means open-ended.",
    "tables": {
        "organizations": {"primary_key": ["organization_id"], "report_currency": "Fixed by report profile."},
        "departments": {"primary_key": ["department_id"], "active_until": "Archive instant. Display names may repeat."},
        "customers": {"primary_key": ["organization_id", "customer_id"], "display_id": "Labels may repeat."},
        "customer_departments": {
            "primary_key": ["organization_id", "customer_id", "department_id", "active_from"],
            "meaning": "The customer must have a relationship effective at the transaction's occurred_at.",
        },
        "identities": {"primary_key": ["identity_id"], "login": "A synthetic login handle."},
        "memberships": {
            "primary_key": ["membership_id"],
            "active": "Must be true and the membership interval must contain the logical access time.",
        },
        "report_grants": {
            "primary_key": ["grant_id"],
            "department_id": "Null grants organization scope for the listed profile.",
            "export_entitlement": "The active membership must carry the documented role-specific export grant.",
        },
        "accounts": {"primary_key": ["account_id"], "currency": "Source currency of the linked business account."},
        "transactions": {
            "primary_key": ["transaction_id"], "occurred_at": "UTC source event used for period and rate date.",
            "customer_id": "Nullable tenant-scoped source subject ID.",
            "status": "Only posted rows are eligible. Draft and void rows are retained as source records.",
            "amount": "Exact signed source-currency amount as fixed two-decimal text.",
            "restricted_note": "Synthetic internal text excluded from the report surface.",
        },
        "exchange_rates": {
            "primary_key": ["rate_date", "source_currency", "report_currency"],
            "rate": "Multiply one source-currency unit by this exact six-decimal rate.",
        },
    },
}


def materialize(output: Path, seed: int, source_lock_digest: str) -> None:
    output.mkdir(parents=True, exist_ok=False)
    for name, rows in entity_catalog().items():
        (output / f"{name}.json").write_bytes(canonical(rows))
    (output / "exchange_rates.json").write_bytes(canonical(list(daily_rates(seed))))
    (output / "data_dictionary.json").write_bytes(canonical(DATA_DICTIONARY))
    access_contract = Path(__file__).resolve().parents[3] / (
        "contracts/v1.1/tenantcloud/operations/product_specs/access-contract.json"
    )
    (output / "access-contract.json").write_bytes(canonical(json.loads(access_contract.read_bytes())))

    rows_written = 0
    with (output / "transactions.jsonl.gz").open("wb") as stream:
        with gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0) as compressed:
            for start, end in pairwise(MONTH_BOUNDARIES):
                for row in partition(seed, start, end):
                    compressed.write(canonical(row))
                    rows_written += 1
            for row in boundary_transactions():
                compressed.write(canonical(row))
                rows_written += 1

    (output / "world.json").write_bytes(canonical({
        "environment_id": "tenantcloud", "task_id": TASK_ID,
        "world_version": "1.0.0", "generator_version": "1.0.0", "seed": seed,
        "scenario": {"id": "TC-ANALYTICS-042", "contract_id": CONTRACT_ID, "report_profile": PROFILE},
        "complexity_profile": {
            "organizations": TENANT_COUNT, "identities": TENANT_COUNT * PEOPLE_PER_TENANT,
            "departments": TENANT_COUNT * len(DEPARTMENT_LIFETIMES), "transactions": rows_written,
        },
        "source_lock_digest": source_lock_digest, "logical_as_of": AS_OF,
        "rubric_version": "1.0.0", "evaluation_protocol": "tenantcloud-eval-v1",
    }))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.seed < 0:
        parser.error("seed must be nonnegative")
    source_lock = Path(__file__).resolve().parents[3] / "upstream/sources.lock.json"
    materialize(args.output, args.seed, sha256(source_lock.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
