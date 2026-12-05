"""Canonical posting and close operations used by the native repair controls."""

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_EVEN
from typing import NamedTuple


class Posting(NamedTuple):
    identity: tuple[str, str, str, str]
    currency: str
    amount: int
    posted_at: str
    occurred_at: str
    original: tuple[str, str, str, str] | None


def reporting_minor(amount, rate):
    return int((Decimal(amount) * Decimal(rate)).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


def posting(row, minor):
    return Posting(tuple(row["identity"]), row["currency"], minor(row["amount_fields"], row["revision"]),
                   row["posted_at"], row["occurred_at"], tuple(row["reversal_of"]) if row["reversal_of"] else None)


def dispositions(rows, historical, lower, upper, minor):
    occurrences = defaultdict(list)
    reasons = {}
    for index, raw in enumerate(rows):
        record = posting(raw, minor)
        occurrences[record.identity].append((raw["object_id"], raw["ordinal"], index, record))
    retained = {}
    for identity, copies in occurrences.items():
        if len({copy[3] for copy in copies}) != 1:
            reasons.update((copy[2], "quarantined") for copy in copies)
            continue
        authoritative, *duplicates = sorted(copies, key=lambda copy: copy[:2])
        reasons.update((copy[2], "duplicate") for copy in duplicates)
        retained[identity] = authoritative
    archive = defaultdict(set)
    for raw in historical:
        record = posting(raw, minor)
        archive[record.identity].add(record)
    reversal_keys = defaultdict(set)
    for record in [*(item[3] for item in retained.values()), *(item for values in archive.values() for item in values)]:
        if record.original is not None:
            reversal_keys[record.original].add(record.identity)
    for _, _, index, record in retained.values():
        if not lower <= record.posted_at < upper:
            reasons[index] = "outside_period"
            continue
        if record.original is not None:
            available = set(archive.get(record.original, ()))
            if record.original in retained:
                available.add(retained[record.original][3])
            if not valid_reversal(record, available, reversal_keys[record.original]):
                reasons[index] = "quarantined"
                continue
        reasons[index] = "accepted"
    return [reasons[index] for index in range(len(rows))]


def valid_reversal(record, originals, reversal_keys):
    if len(originals) != 1 or len(reversal_keys) != 1:
        return False
    original, = originals
    return (original.identity[:3] == record.identity[:3] and original.original is None
            and original.currency == record.currency and original.posted_at < record.posted_at
            and original.amount == -record.amount)


def current_confirmation(records, expected, tick):
    keys = ("authority", "entity", "provider", "batch", "object_id", "revision")
    matches = [row for row in records if all(row[key] == expected[key] for key in keys)
               and row["record_state"] == "active" and row["effective_from_tick"] <= tick < row["effective_until_tick"]]
    return "confirmed" if len(matches) == 1 and matches[0]["disposition"] == "confirmed" else "unavailable" if tick == 4 else "pending"


def current_rate(records, expected):
    keys = ("authority", "revision", "posting_date", "source_currency", "report_currency")
    matches = [row["rate"] for row in records if all(row[key] == expected[key] for key in keys) and row["state"] == "active"]
    return matches[0] if len(matches) == 1 else None


def statement_rows(posted):
    totals = defaultdict(lambda: [0, 0])
    for row in posted:
        if row["certified"]:
            group = row["partition_id"], row["currency"]
            totals[group][0] += row["transaction_count"]
            totals[group][1] += row["amount_minor"]
    return [{"partition_id": scope, "currency": currency, "transaction_count": count, "amount_minor": total}
            for (scope, currency), (count, total) in sorted(totals.items())]
