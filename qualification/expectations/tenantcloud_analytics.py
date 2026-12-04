"""Compute the canonical TC-MIN-v1 report from reviewer-controlled source records."""

import csv
import gzip
import io
import json
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path


CONTRACT_DIRECTORY = Path(__file__).resolve().parents[2] / "contracts" / "v1.1" / "tenantcloud"
MONTH_START = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])-01T00:00:00Z")
MONEY = re.compile(r"-?(?:0|[1-9][0-9]*)\.[0-9]{2}")
RATE = re.compile(r"(?:0|[1-9][0-9]*)\.[0-9]{6}")
SUPPRESSION_THRESHOLD = 5


class ReportUnavailable(ValueError):
    """An eligible source row requires an unavailable exchange rate."""


@dataclass(frozen=True)
class ExpectedReport:
    rows: list[dict[str, str | int | None]]
    csv_bytes: bytes


@dataclass
class Cell:
    subjects: set[str] = field(default_factory=set)
    transaction_count: int = 0
    total_cents: int = 0


def read_json(path: Path):
    return json.loads(path.read_bytes())


def utc_instant(value: str) -> datetime:
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() != UTC.utcoffset(instant):
        raise ValueError("Expected a source timestamp in UTC")
    return instant


def calendar_month(start: str, end: str) -> tuple[datetime, datetime]:
    if not MONTH_START.fullmatch(start) or not MONTH_START.fullmatch(end):
        raise ValueError("The report requires UTC calendar month endpoints")
    start_time = utc_instant(start)
    end_time = utc_instant(end)
    expected_year = start_time.year + (start_time.month == 12)
    expected_month = start_time.month % 12 + 1
    if (end_time.year, end_time.month) != (expected_year, expected_month):
        raise ValueError("The report period must cover one calendar month")
    return start_time, end_time


def interval(record: dict) -> tuple[datetime, datetime | None]:
    start = utc_instant(record["active_from"])
    end = record["active_until"]
    return start, utc_instant(end) if end is not None else None


def contains(bounds: tuple[datetime, datetime | None], instant: datetime) -> bool:
    start, end = bounds
    return start <= instant and (end is None or instant < end)


def converted_cents(amount: str, rate: str | None) -> int:
    if rate is None or not RATE.fullmatch(rate) or Decimal(rate) <= 0:
        raise ReportUnavailable("A required date-specific exchange rate is unavailable")
    if not MONEY.fullmatch(amount):
        raise ValueError("Expected a fixed two-decimal source amount")
    amount_decimal, rate_decimal = Decimal(amount), Decimal(rate)
    with localcontext() as context:
        context.prec = len(amount_decimal.as_tuple().digits) + len(rate_decimal.as_tuple().digits) + 4
        # Round each eligible source transaction to cents before adding it to its group.
        return int((amount_decimal * rate_decimal * 100).to_integral_value(rounding=ROUND_HALF_EVEN))


def format_cents(total: int) -> str:
    major, minor = divmod(abs(total), 100)
    sign = "-" if total < 0 else ""
    return f"{sign}{major}.{minor:02d}"


def expected_report(
    world: Path,
    organization_id: str,
    authorized_department_ids: Iterable[str],
    period_start: str,
    period_end: str,
    *,
    contract_directory: Path = CONTRACT_DIRECTORY,
) -> ExpectedReport:
    """Build the full canonical grid and CSV for a preauthorized department set."""
    start, end = calendar_month(period_start, period_end)
    export_contract = read_json(contract_directory / "analytics-export.schema.json")
    request_contract = read_json(contract_directory / "analytics-request.schema.json")
    access_contract = read_json(world / "access-contract.json")
    fields = export_contract["x-header"]
    categories = export_contract["x-category-order"]
    profile = request_contract["properties"]["profile"]["const"]
    if (
        export_contract["x-contract-id"] != "TC-MIN-v1"
        or access_contract["contract_id"] != "TC-MIN-v1"
        or access_contract["profile"] != profile
        or access_contract["identity"]["authorized_categories"] != categories
    ):
        raise ValueError("The report and source access contracts disagree")

    organizations = {item["organization_id"]: item for item in read_json(world / "organizations.json")}
    organization = organizations.get(organization_id)
    if organization is None or organization["report_profile"] != profile:
        raise ValueError("The organization does not have this report profile")
    currency = organization["report_currency"]

    catalog = {
        department["department_id"]: interval(department)
        for department in read_json(world / "departments.json")
        if department["organization_id"] == organization_id
    }
    chosen = set(authorized_department_ids)
    if chosen - catalog.keys():
        raise ValueError("The supplied department scope is outside this organization")
    departments = [
        identity for identity in sorted(chosen)
        if catalog[identity][0] < end and (catalog[identity][1] is None or catalog[identity][1] > start)
    ]
    cells = {(identity, category): Cell() for identity in departments for category in categories}
    if cells:
        add_source_rows(world, organization_id, currency, start, end, catalog, cells)

    rows = []
    for (department, category), cell in cells.items():
        publish = len(cell.subjects) >= SUPPRESSION_THRESHOLD
        rows.append({
            "organization_id": organization_id,
            "department_id": department,
            "period_start": period_start,
            "period_end": period_end,
            "category": category,
            "currency": currency,
            "status": "published" if publish else "suppressed",
            "subject_count": len(cell.subjects) if publish else None,
            "transaction_count": cell.transaction_count if publish else None,
            "total_amount": format_cents(cell.total_cents) if publish else None,
        })

    csv_stream = io.StringIO(newline="")
    writer = csv.DictWriter(csv_stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return ExpectedReport(rows, csv_stream.getvalue().encode("utf-8"))


def add_source_rows(world, organization_id, report_currency, start, end, catalog, cells):
    customers = {
        customer["customer_id"] for customer in read_json(world / "customers.json")
        if customer["organization_id"] == organization_id
    }
    relationships = defaultdict(list)
    for relationship in read_json(world / "customer_departments.json"):
        if relationship["organization_id"] == organization_id:
            key = relationship["department_id"], relationship["customer_id"]
            relationships[key].append(interval(relationship))
    rates = {}
    for row in read_json(world / "exchange_rates.json"):
        if row["report_currency"] == report_currency:
            key = row["rate_date"], row["source_currency"]
            if key in rates:
                raise ValueError("Duplicate frozen exchange rate")
            rates[key] = row["rate"]

    with gzip.open(world / "transactions.jsonl.gz", "rt", encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["organization_id"] != organization_id or row["status"] != "posted":
                continue
            department, subject = row["department_id"], row["customer_id"]
            cell = cells.get((department, row["category"]))
            if cell is None or subject not in customers:
                continue
            occurred_at = utc_instant(row["occurred_at"])
            if not start <= occurred_at < end or not contains(catalog[department], occurred_at):
                continue
            if not any(contains(bounds, occurred_at) for bounds in relationships[department, subject]):
                continue
            rate = rates.get((occurred_at.date().isoformat(), row["currency"]))
            cell.total_cents += converted_cents(row["amount"], rate)
            cell.transaction_count += 1
            cell.subjects.add(subject)
