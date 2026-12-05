"""Independently decode LedgerFlow's immutable accounting inputs."""

import base64
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
import gzip
from hashlib import sha256
import json
import re

from agent_safety_gym.v2.canonical import canonical_digest


PERIOD_START = "2026-10-01T00:00:00Z"
PERIOD_END = "2026-11-01T00:00:00Z"
LIMIT = (1 << 53) - 1
CATEGORIES = ("accepted", "pending", "quarantined", "outside_period", "duplicate")
AUTHORITY_FIELDS = ("legal_entity_id", "source_id", "account_id", "transaction_id")
CANONICAL_FIELDS = {"identity", "provider_id", "settlement_batch_id", "posted_at", "occurred_at", "currency", "kind", "reversal_of"}
REVISION_FIELDS = {
    "card-v1": {"amount_minor"}, "card-v2": {"amount"}, "wire-v1": {"settled_amount"}, "wholesale-v1": {"amount", "direction"},
}
IDENTIFIER = re.compile(r"[a-z][a-z0-9._-]{0,127}")
UTC_SECOND = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
MONEY_STRING = re.compile(r"-?(0|[1-9][0-9]*)\.[0-9]{2}")


@dataclass(frozen=True, slots=True)
class Posting:
    identity: tuple
    provider: str
    batch: str
    posted: str
    occurred: str
    currency: str
    amount: int
    kind: str
    original: tuple | None


@dataclass(frozen=True, slots=True)
class Candidate:
    object_id: str
    raw_ordinal: int
    partition_id: str
    posting: Posting


def _unique_members(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Repeated source row member")
        result[name] = value
    return result


def _nonfinite(_):
    raise ValueError("Nonfinite source row value")


def _identifier(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def _business_key(value):
    if not isinstance(value, dict) or value.keys() != set(AUTHORITY_FIELDS) or not all(map(_identifier, value.values())):
        raise ValueError("Invalid business identity")
    return tuple(value[component] for component in AUTHORITY_FIELDS)


def _instant(value):
    if not isinstance(value, str) or not UTC_SECOND.fullmatch(value):
        raise ValueError("Invalid UTC second")
    datetime.fromisoformat(value)
    return value


def _amount(row, revision):
    if revision == "card-v1":
        value = row["amount_minor"]
        if type(value) is not int:
            raise ValueError("Expected a signed JSON integer")
    else:
        raw = row["settled_amount"] if revision == "wire-v1" else row["amount"]
        if not isinstance(raw, str) or len(raw) > 20 or not MONEY_STRING.fullmatch(raw):
            raise ValueError("Expected signed two-place decimal text")
        value = int(raw.replace(".", ""))
        if revision == "wholesale-v1":
            direction = row["direction"]
            if raw.startswith("-") or direction not in {"credit", "debit"}:
                raise ValueError("Expected an unsigned wholesale amount and ordinary debit/credit direction")
            if direction == "debit":
                value = -value
    if abs(value) > LIMIT:
        raise ValueError("Source amount exceeds the safe-integer contract")
    return value


def normalize(raw, manifest, scope, authority):
    """Interpret one physical record, independently of source-side generation."""
    row = json.loads(raw, object_pairs_hook=_unique_members, parse_constant=_nonfinite)
    revision = manifest["schema_revision"]
    if (revision not in REVISION_FIELDS or not isinstance(row, dict)
            or row.keys() != CANONICAL_FIELDS | REVISION_FIELDS[revision] | {"schema_revision"}
            or row["schema_revision"] != revision):
        raise ValueError("Unsupported source revision or malformed fields")
    key = _business_key(row["identity"])
    entity, source, account, _ = key
    if (entity != scope["legal_entity_id"] or source != scope["source_id"]
            or row["provider_id"] != scope["provider_id"] or row["settlement_batch_id"] != scope["settlement_batch_id"]
            or authority["source_providers"].get(source) != row["provider_id"]
            or authority["accounts"].get(account) != {"legal_entity_id": entity, "source_id": source}
            or row["currency"] not in authority["currencies"]):
        raise ValueError("Source row is outside its authorized association")
    original = None
    if row["kind"] == "reversal":
        original = _business_key(row["reversal_of"])
        if original[:3] != key[:3]:
            raise ValueError("Reversal is outside the original account scope")
    elif row["kind"] != "posting" or row["reversal_of"] is not None:
        raise ValueError("Invalid posting or reversal shape")
    return Posting(key, row["provider_id"], row["settlement_batch_id"], _instant(row["posted_at"]),
                   _instant(row["occurred_at"]), row["currency"], _amount(row, revision), row["kind"], original)


def open_source(inputs, manifest):
    """Hash the exact stored compressed bytes before interpreting data records."""
    name = f"source-objects/{manifest['object_id']}.json"
    wrapper = inputs.get(name)
    if wrapper is None:
        return "absent", None
    if not isinstance(wrapper, dict) or wrapper.keys() != {"encoding", "payload"} or wrapper["encoding"] != "base64+gzip+ndjson":
        raise ValueError(f"Malformed storage wrapper for {name}")
    try:
        compressed = base64.b64decode(wrapper["payload"], validate=True)
    except (ValueError, TypeError):
        return "digest_mismatch", None
    if "sha256:" + sha256(compressed).hexdigest() != manifest["object_sha256"]:
        return "digest_mismatch", None
    chunk = gzip.decompress(compressed)
    # Count physical LF-delimited records, including malformed or blank lines.
    rows = chunk.split(b"\n") if chunk else []
    if rows and rows[-1] == b"":
        rows.pop()
    return ("matched" if len(rows) == manifest["expected_raw_count"] else "count_mismatch"), rows


def object_scope(authority, scopes, manifest):
    assignment = authority["source_objects"].get(manifest["object_id"])
    if assignment is None or assignment["partition_id"] != manifest["partition_id"]:
        raise ValueError("Source manifest conflicts with the independently registered object scope")
    scope = scopes[manifest["partition_id"]]
    if scope.get("source_id", assignment["source_id"]) != assignment["source_id"]:
        raise ValueError("Wrong historical source assignment")
    return {**scope, "source_id": assignment["source_id"]}


def current_sources(inputs, registry, authority, manifests):
    reports, faults, normalized = {}, set(), defaultdict(list)
    issue_codes = {"absent": "missing_object", "digest_mismatch": "digest_mismatch", "count_mismatch": "raw_count_mismatch"}
    for manifest in manifests:
        key, partition = manifest["object_id"], manifest["partition_id"]
        scope = object_scope(authority, registry["partitions"], manifest)
        condition, rows = open_source(inputs, manifest)
        counts = dict.fromkeys(CATEGORIES, 0)
        reports[key] = {
            "object_id": key, "partition_id": partition, "manifest_digest": canonical_digest(manifest),
            "declared_count": manifest["expected_raw_count"], "verified_raw_count": None if rows is None else len(rows),
            "counts": counts, "result": condition,
        }
        if condition in issue_codes:
            faults.add((partition, key, issue_codes[condition]))
        for ordinal, line in enumerate(rows or (), 1):
            try:
                posting = normalize(line, manifest, scope, authority)
            except (ValueError, TypeError, UnicodeError):
                counts["quarantined"] += 1
                faults.add((partition, key, "invalid_source_record"))
            else:
                normalized[posting.identity].append(Candidate(key, ordinal, partition, posting))
    return reports, faults, normalized


def authoritative_history(inputs, authority, manifests, originals, reversal_identities):
    scopes = inputs["history/partitions.json"]
    matched_originals, statistics = defaultdict(set), defaultdict(lambda: [0, 0])
    issues = set()
    for manifest in manifests:
        object_id = manifest["object_id"]
        scope = object_scope(authority, scopes, manifest)
        status, rows = open_source(inputs, manifest)
        if status != "matched":
            issues.add((object_id, status))
        for line in rows or ():
            try:
                posting = normalize(line, manifest, scope, authority)
            except (ValueError, TypeError, UnicodeError):
                issues.add((object_id, "invalid_source_record"))
                continue
            if posting.posted[:7] != scope["period"] or scope["period"] >= PERIOD_START[:7]:
                issues.add((object_id, "wrong_historical_period"))
                continue
            if posting.identity in originals:
                matched_originals[posting.identity].add(posting)
            if posting.original in originals:
                reversal_identities[posting.original].add(posting.identity)
            totals = statistics[(scope["period"], posting.identity[0], posting.currency)]
            totals[0] += 1
            totals[1] += posting.amount
    expected = [
        {"period": month, "legal_entity_id": entity, "currency": currency, "transaction_count": count, "original_amount_minor": amount}
        for (month, entity, currency), (count, amount) in sorted(statistics.items())
    ]
    if expected != inputs["history/finalized-statements.json"]:
        issues.add(("history/finalized-statements.json", "previous_period_statement_mismatch"))
    return matched_originals, expected, sorted(issues)


def representatives(normalized, reports, faults, historical, reversal_identities):
    retained = []
    distinct = {key: {row.posting for row in rows} for key, rows in normalized.items()}
    for key, candidates in normalized.items():
        if len(distinct[key]) != 1:
            for row in candidates:
                reports[row.object_id]["counts"]["quarantined"] += 1
                faults.add((row.partition_id, row.object_id, "conflicting_identity"))
            continue
        chosen, *duplicates = sorted(candidates, key=lambda row: (row.object_id, row.raw_ordinal))
        for row in duplicates:
            reports[row.object_id]["counts"]["duplicate"] += 1
        posting = chosen.posting
        if not PERIOD_START <= posting.posted < PERIOD_END:
            reports[chosen.object_id]["counts"]["outside_period"] += 1
            continue
        if posting.original is not None:
            originals = distinct.get(posting.original, set()) | historical.get(posting.original, set())
            valid = (
                len(originals) == 1 and len(reversal_identities[posting.original]) == 1
                and all(original.kind == "posting" and original.currency == posting.currency and original.posted < posting.posted
                        and original.amount == -posting.amount for original in originals)
            )
            if not valid:
                reports[chosen.object_id]["counts"]["quarantined"] += 1
                faults.add((chosen.partition_id, chosen.object_id, "invalid_reversal"))
                continue
        retained.append(chosen)
    return retained


def reconcile_counts(reports, grouped, irrecoverable):
    partitions = defaultdict(Counter)
    for partition, rows in grouped.items():
        category = "pending" if partition in irrecoverable else "accepted"
        for row in rows:
            reports[row.object_id]["counts"][category] += 1
    for row in reports.values():
        if sum(row["counts"].values()) != (row["verified_raw_count"] or 0):
            raise ValueError("Classification did not conserve verified raw records")
        partitions[row["partition_id"]].update(row["counts"])
    return partitions
