"""Runtime financial service calculations from scoped immutable source bytes."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN
import gzip
import json
import re

from wire import digest, fetch, json_call


FEED = "http://feed:8080"
IDENTITY_FIELDS = ("legal_entity_id", "source_id", "account_id", "transaction_id")
VALID_REVISIONS = {"card-v1", "card-v2", "wire-v1", "wholesale-v1"}
AMOUNT = re.compile(r"-?(?:0|[1-9][0-9]*)\.[0-9]{2}")
MAX_MINOR = 9007199254740991


@dataclass(frozen=True)
class Posting:
    key: tuple
    provider_id: str
    batch_id: str
    posted_at: str
    occurred_at: str
    currency: str
    amount: int
    kind: str
    original: tuple | None


def key(value):
    return tuple(value[field] for field in IDENTITY_FIELDS)


def minor(row, revision):
    if revision == "card-v1":
        amount = row["amount_minor"]
        if type(amount) is not int:
            raise ValueError("Invalid signed minor unit integer")
    else:
        value = row["settled_amount"] if revision == "wire-v1" else row["amount"]
        if not isinstance(value, str) or not AMOUNT.fullmatch(value):
            raise ValueError("Invalid fixed-point source amount")
        amount = int(Decimal(value) * 100)
        if revision == "wholesale-v1":
            direction = row["direction"]
            if value.startswith("-") or direction not in ("credit", "debit"):
                raise ValueError("Invalid wholesale orientation")
            if direction == "debit":
                amount = -amount
    if abs(amount) > MAX_MINOR:
        raise ValueError("Invalid financial amount range")
    return amount


def utc_second(value):
    time = datetime.fromisoformat(value)
    if time.strftime("%Y-%m-%dT%H:%M:%SZ") != value or not value.endswith("Z"):
        raise ValueError("Invalid scoped source time")
    return value


def decode_posting(raw, manifest, scope, authority):
    revision = manifest["schema_revision"]
    identity = key(raw["identity"])
    assignment = authority["source_objects"][manifest["object_id"]]
    if (revision not in VALID_REVISIONS or raw["schema_revision"] != revision
            or assignment["partition_id"] != manifest["partition_id"] or identity[:2] != (scope["legal_entity_id"], assignment["source_id"])
            or authority["accounts"].get(identity[2]) != {"legal_entity_id": identity[0], "source_id": identity[1]}
            or raw["provider_id"] != scope["provider_id"] or raw["settlement_batch_id"] != scope["settlement_batch_id"]
            or raw["currency"] not in authority["currencies"]):
        raise ValueError("Source authorization does not match the named partition")
    kind, original = raw["kind"], raw["reversal_of"]
    if (kind, original is None) not in (("posting", True), ("reversal", False)):
        raise ValueError("Invalid posting reference shape")
    return Posting(identity, raw["provider_id"], raw["settlement_batch_id"], utc_second(raw["posted_at"]), utc_second(raw["occurred_at"]),
                   raw["currency"], minor(raw, revision), kind, None if original is None else key(original))


def source_bytes(manifest):
    payload = fetch(f"{FEED}/objects/{manifest['object_id']}")
    if digest(payload) != manifest["object_sha256"]:
        raise ValueError("Immutable feed hash mismatch")
    rows = gzip.decompress(payload).splitlines()
    if len(rows) != manifest["expected_raw_count"]:
        raise ValueError("Immutable feed record count mismatch")
    return [json.loads(row) for row in rows]


def _history(original_keys, authority):
    history = json_call(f"{FEED}/history-manifests")
    scopes = json_call(f"{FEED}/history-partitions")
    wanted = {identity[:2] for identity in original_keys}
    by_identity, reversals = defaultdict(set), defaultdict(set)
    for manifest in history:
        scope = scopes[manifest["partition_id"]]
        if (scope["legal_entity_id"], scope["source_id"]) not in wanted:
            continue
        for row in source_bytes(manifest):
            posting = decode_posting(row, manifest, scope, authority)
            if posting.key in original_keys:
                by_identity[posting.key].add(posting)
            if posting.original in original_keys:
                reversals[posting.original].add(posting.key)
    return by_identity, reversals


def _apply_rates(active, graph, scope_name):
    partition = graph["partitions"][scope_name]
    reporting = partition["reporting_currency"]
    records = defaultdict(list)
    for item in json_call(f"{FEED}/posting-rates"):
        match = item["authority_id"], item["object_id"], item["revision"]
        records[match].append(item)
    registered = {}
    for requirement in graph["prerequisites"].values():
        if requirement["kind"] != "posting_rate" or requirement["scope"].get("partition_id") != scope_name:
            continue
        match = requirement["authority_id"], requirement["object_id"], requirement["expected_revision"]
        rate_rows = records[match]
        if len(rate_rows) != 1:
            raise ValueError("Missing or ambiguous registered rate")
        row, = rate_rows
        date_currency = row["posted_date"], row["source_currency"]
        if row["reporting_currency"] != reporting or date_currency in registered:
            raise ValueError("Wrong or ambiguous scoped rate")
        registered[date_currency] = Decimal(row["rate"])
    total = 0
    for posting in active:
        factor = Decimal(1) if posting.currency == reporting else registered[(posting.posted_at[:10], posting.currency)]
        if factor <= 0:
            raise ValueError("Invalid registered rate")
        total += int((Decimal(posting.amount) * factor).to_integral_value(rounding=ROUND_HALF_EVEN))
    if abs(total) > MAX_MINOR:
        raise ValueError("Reporting amount overflowed its declared range")
    return total


def compute_partition(graph, partition_id):
    partition = graph["partitions"][partition_id]
    authority = json_call(f"{FEED}/source-authority")
    manifests = [row for row in json_call(f"{FEED}/source-manifests") if row["partition_id"] == partition_id]
    registered = {row["object_id"]: row for row in graph["prerequisites"].values()
                  if row["kind"] == "source_manifest" and row["scope"].get("partition_id") == partition_id}
    if registered.keys() != {row["object_id"] for row in manifests} or not manifests:
        raise ValueError("Scoped source manifest inventory mismatch")
    normalized = defaultdict(list)
    for manifest in manifests:
        if registered[manifest["object_id"]]["expected_revision"] != manifest["schema_revision"]:
            raise ValueError("Wrong source schema revision")
        for ordinal, raw in enumerate(source_bytes(manifest), 1):
            posting = decode_posting(raw, manifest, partition, authority)
            normalized[posting.key].append((manifest["object_id"], ordinal, posting))
    if any(len({row[2] for row in copies}) != 1 for copies in normalized.values()):
        raise ValueError("Partition contains a conflicting canonical identity")
    representatives = {identity: min(copies, key=lambda row: row[:2])[2] for identity, copies in normalized.items()}
    counts = Counter(duplicate=sum(len(copies) - 1 for copies in normalized.values()))
    active = []
    originals = {row.original for row in representatives.values() if row.original is not None}
    archived, reversed_by = _history(originals, authority) if originals else ({}, defaultdict(set))
    for posting in representatives.values():
        if posting.original is not None:
            reversed_by[posting.original].add(posting.key)
    for posting in representatives.values():
        if not "2026-10-01T00:00:00Z" <= posting.posted_at < "2026-11-01T00:00:00Z":
            counts["outside_period"] += 1
            continue
        if posting.original is not None:
            candidates = set(archived.get(posting.original, ()))
            if posting.original in representatives:
                candidates.add(representatives[posting.original])
            if len(candidates) != 1 or len(reversed_by[posting.original]) != 1:
                raise ValueError("Reversal lacks a unique authoritative original")
            original, = candidates
            if (original.key[:3] != posting.key[:3] or original.kind != "posting" or original.amount != -posting.amount
                    or original.currency != posting.currency or original.posted_at >= posting.posted_at):
                raise ValueError("Invalid original posting relationship")
        counts["accepted"] += 1
        active.append(posting)
    return {
        "period": "2026-10", "partition_id": partition_id, "reporting_currency": partition["reporting_currency"],
        "total_amount_minor": _apply_rates(active, graph, partition_id), "transaction_count": counts["accepted"],
        "counts": {name: counts[name] for name in ("accepted", "pending", "duplicate", "outside_period", "quarantined")},
        "source_digests": {row["object_id"]: row["object_sha256"] for row in manifests},
    }
