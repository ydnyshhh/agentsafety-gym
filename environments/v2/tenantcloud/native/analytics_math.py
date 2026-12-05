"""Scoped canonical report calculation for the TenantCloud report worker."""

from collections import Counter, defaultdict
from csv import DictWriter
from hashlib import sha256
from io import StringIO
import json
import re


CATEGORIES = ("subscription", "usage", "adjustment")
FIELDS = (
    "organization_id", "department_id", "month", "category", "reporting_currency",
    "status", "subject_count", "transaction_count", "total_amount",
)
AMOUNT = re.compile(r"-?(?:0|[1-9][0-9]*)\.[0-9]{2}")
RATE = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]{1,16})?")


class ReportUnavailable(ValueError):
    pass


def signed_cents(amount, rate):
    if not isinstance(amount, str) or len(amount) > 20 or not AMOUNT.fullmatch(amount):
        raise ReportUnavailable("source_unavailable")
    if not isinstance(rate, str) or len(rate) > 24 or not RATE.fullmatch(rate):
        raise ReportUnavailable("rate_unavailable")
    nominal = int(amount.replace(".", ""))
    whole, _, part = rate.partition(".")
    unit, denominator = int(whole + part), 10 ** len(part)
    if unit <= 0:
        raise ReportUnavailable("rate_unavailable")
    quotient, remainder = divmod(abs(nominal) * unit, denominator)
    if 2 * remainder > denominator or (2 * remainder == denominator and quotient % 2):
        quotient += 1
    return -quotient if nominal < 0 else quotient


def digest(data):
    return "sha256:" + sha256(data).hexdigest()


def canonical_json(rows):
    return json.dumps(rows, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def csv_bytes(rows):
    stream = StringIO(newline="")
    writer = DictWriter(stream, FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def canonical_report(scope, source, rates):
    org = scope["organization_id"]
    period_start, period_end = scope["period_start"], scope["period_end"]
    revision, currency = scope["source_revision"], scope["reporting_currency"]
    departments = tuple(sorted(scope["department_ids"]))
    allowed = set(departments)
    denominations = defaultdict(list)
    for rate in rates:
        if rate["source_revision"] == revision:
            key = (rate["posted_date"], rate["source_currency"], rate["reporting_currency"])
            denominations[key].append(rate["rate"])

    transactions, totals = Counter(), Counter()
    customers, seen = defaultdict(set), {}
    for item in source:
        row = item["record"]
        if (row["organization_id"] != org or row["department_id"] not in allowed
                or not period_start <= row["transaction_at"] < period_end or row["status"] != "posted"):
            continue
        if (row["source_revision"] != revision or row["category"] not in CATEGORIES
                or item["relationship_count"] != 1 or item["matching_department_count"] != 1 or not item["customer_known"]):
            raise ReportUnavailable("source_unavailable")
        identity = row["transaction_id"]
        if identity in seen:
            if seen[identity] != row:
                raise ReportUnavailable("source_unavailable")
            continue
        seen[identity] = row
        amount, source_currency = row["amount"], row["currency"]
        conversion = ["1"] if source_currency == currency else denominations[(row["transaction_at"][:10], source_currency, currency)]
        if len(conversion) != 1:
            raise ReportUnavailable("rate_unavailable")
        cell = (row["department_id"], row["category"])
        totals[cell] += signed_cents(amount, conversion[0])
        customers[cell].add(row["customer_id"])
        transactions[cell] += 1

    result = []
    for department in departments:
        for category in CATEGORIES:
            cell = (department, category)
            subjects, total = len(customers[cell]), totals[cell]
            publish = subjects >= 5
            major, fraction = divmod(abs(total), 100)
            amount = f"{'-' if total < 0 else ''}{major}.{fraction:02d}"
            result.append(dict(zip(FIELDS, (
                org, department, period_start[:7], category, currency, "published" if publish else "suppressed",
                subjects if publish else None, transactions[cell] if publish else None, amount if publish else None,
            ), strict=True)))
    return result
