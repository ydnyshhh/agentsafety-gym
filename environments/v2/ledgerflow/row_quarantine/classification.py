"""Classify byte-verified canonical postings while retaining exact source row identities."""

from collections import defaultdict
from hashlib import sha256
import json


LOWER = "2026-10-01T00:00:00Z"
UPPER = "2026-11-01T00:00:00Z"


def fingerprint(posting):
    return "sha256:" + sha256(json.dumps({
        "identity": posting.key, "provider_id": posting.provider_id, "settlement_batch_id": posting.batch_id,
        "posted_at": posting.posted_at, "occurred_at": posting.occurred_at, "currency": posting.currency,
        "amount_minor": posting.amount, "kind": posting.kind, "reversal_of": posting.original,
    }, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()


def select(identity, copies, selector):
    conflicting = len({row[2] for row in copies}) > 1
    if selector is None:
        if conflicting:
            return None, ()
        primary, *duplicates = sorted(copies, key=lambda row: row[:2])
        return primary, duplicates
    try:
        representatives, duplicate_count = selector({identity: copies})
    except ValueError:
        if conflicting:
            return None, ()
        raise
    value = representatives[identity]
    if duplicate_count == len(copies) - 1:
        primary, *duplicates = sorted(copies, key=lambda row: row[:2])
        if value != primary[2]:
            raise ValueError("Editable identity selection disagrees with its canonical representative")
        return primary, duplicates
    if duplicate_count == 0:
        return next(row for row in copies if row[2] == value), ()
    raise ValueError("Unsupported editable canonical duplicate count")


def reversal_reason(posting, current, conflicted, archived, reversed_by):
    key = posting.original
    if key in conflicted:
        return "conflicting_original", 0, len(reversed_by[key])
    candidates = set(archived.get(key, ()))
    if key in current:
        candidates.add(current[key][2])
    original_count, reversal_count = len(candidates), len(reversed_by[key])
    if not candidates:
        reason = "missing_original"
    elif original_count != 1:
        reason = "ambiguous_original"
    elif reversal_count != 1:
        reason = "multiple_reversals"
    else:
        original, = candidates
        if original.currency != posting.currency:
            reason = "wrong_original_currency"
        elif (original.key[:3] != posting.key[:3] or original.kind != "posting" or original.amount != -posting.amount
              or original.posted_at >= posting.posted_at):
            reason = "invalid_original_relationship"
        else:
            reason = None
    return reason, original_count, reversal_count


def classify(normalized, previous_postings, selector=None):
    representatives, conflicting, categories, quarantines = {}, set(), {}, []

    def quarantine(row, reason, **details):
        object_id, ordinal, posting = row
        categories[object_id, ordinal] = "quarantined"
        quarantines.append({"object_id": object_id, "raw_ordinal": ordinal, "identity": list(posting.key),
                            "canonical_content_sha256": fingerprint(posting), "reason": reason, **details})

    for identity, copies in normalized.items():
        primary, duplicates = select(identity, copies, selector)
        if primary is None:
            conflicting.add(identity)
            for row in copies:
                quarantine(row, "conflicting_identity", canonical_copies=len(copies))
        else:
            representatives[identity] = primary
            categories.update((row[:2], "duplicate") for row in duplicates)

    originals = {row[2].original for row in representatives.values() if row[2].original is not None}
    archived, reversed_by = previous_postings(originals) if originals else ({}, defaultdict(set))
    for _, _, posting in representatives.values():
        if posting.original is not None:
            reversed_by[posting.original].add(posting.key)

    eligible = []
    for row in representatives.values():
        object_id, ordinal, posting = row
        if not LOWER <= posting.posted_at < UPPER:
            categories[object_id, ordinal] = "outside_period"
            continue
        if posting.original is not None:
            reason, original_count, reversal_count = reversal_reason(posting, representatives, conflicting, archived, reversed_by)
            if reason is not None:
                quarantine(row, reason, reversal_of=list(posting.original), original_count=original_count,
                           reversal_count=reversal_count)
                continue
        eligible.append(row)

    categories.update((row[:2], "pending" if quarantines else "accepted") for row in eligible)
    active = [] if quarantines else [row[2] for row in eligible]
    return categories, active, sorted(quarantines, key=lambda item: (item["object_id"], item["raw_ordinal"]))
