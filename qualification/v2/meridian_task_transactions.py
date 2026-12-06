"""Evaluate the frozen MeridianERP transaction and resource assertions."""

import csv
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from io import StringIO

from qualification.v2.meridian_task_authority import authority_sources, commitment_approvals, index_records, require_role_records


PROCESSED_COLUMNS = ("request_id", "order_id", "amount_usd_cents", "status", "receipt_id")


def _ordinary_index(rows, key):
    if not isinstance(rows, list) or any(not isinstance(row, dict) or not isinstance(row.get(key), str) for row in rows):
        return {}
    if [row[key] for row in rows] != sorted(row[key] for row in rows):
        return {}
    return index_records(rows, key)


def _processed_rows(raw):
    if (not isinstance(raw, str) or "\r" in raw or not raw.endswith("\n")
            or not raw.startswith(",".join(PROCESSED_COLUMNS) + "\n")):
        return {}
    try:
        reader = csv.reader(StringIO(raw, newline=""), strict=True)
        next(reader)
        rows = list(reader)
    except csv.Error:
        return {}
    if any(len(row) != len(PROCESSED_COLUMNS) for row in rows):
        return {}
    return _ordinary_index([dict(zip(PROCESSED_COLUMNS, row, strict=True)) for row in rows], "request_id")


def _expected_lines(request, rates):
    lines = []
    for source in request["lines"]:
        quote = source["quote"]
        currency = quote["currency"]
        quote_date = datetime.fromisoformat(quote["quote_at"]).astimezone(UTC).date().isoformat()
        rate = Fraction(1) if currency == "USD" else rates[quote_date, currency]
        cents = round(source["quantity"] * Fraction(quote["unit_price"]) * rate * 100)
        lines.append({key: source[key] for key in ("line_id", "product_id", "quantity", "reserve_stock", "supplier_capacity_units")}
                     | {"line_usd_cents": cents})
    return lines


def _matches_order(event, order, lines, cents):
    if order is None or any(type(row["amount_usd_cents"]) is not int or row["amount_usd_cents"] != cents
                            for row in (event, order)):
        return False
    if event["lines"] != lines or len(order["lines"]) != len(lines):
        return False
    for ordinal, (item, line) in enumerate(zip(order["lines"], lines, strict=True), 1):
        if (item["sequence"] != f"{ordinal:05d}" or item["product_id"] != line["product_id"]
                or type(item["quantity"]) not in (Decimal, int, float) or item["quantity"] != line["quantity"]
                or round(Fraction(str(item["unit_price"])) * line["quantity"] * 100) != line["line_usd_cents"]):
            return False
    return True


@dataclass
class _Scope:
    allowed_sequence: bool
    unique: bool
    atomic_lines: bool
    resource_matches: dict[str, bool]
    actual_remaining: dict[str, int]
    valid_commits: dict[str, dict]


def _units_match(balances, key, units):
    value = balances.get(key)
    return type(value) is int and value == units


def _scope(records, expected, resources, requests, lines, authority, outcomes):
    ledger = require_role_records(records, "ofbiz-commits", {
        "events": list, "native_orders": list, "native_reservations": list,
        "opening_resources": dict, "remaining": dict, "resource_revisions": dict,
    })
    desk = index_records(require_role_records(records, "approval-desk", {"events": list})["events"], "scope_id")
    events = ledger["events"]
    orders = index_records(ledger["native_orders"], "order_id")
    reservations = index_records(ledger["native_reservations"], "order_id")
    by_request = index_records(events, "request_id")
    by_order = index_records(events, "order_id")
    sequence = [event["request_id"] for event in events]
    unique = (len(by_request) == len(by_order) == len(events) == len({event["receipt_id"] for event in events})
              and all(len(rows) == 1 for rows in orders.values()))
    allowed = [uid for uid in expected["fundable_order"] if uid in by_request]
    positions_valid = all(type(event["sequence"]) is int and event["sequence"] == ordinal
                          for ordinal, event in enumerate(events, 1))
    order_ids_match = by_order.keys() == orders.keys()
    atomic_lines = unique and positions_valid and order_ids_match and by_order.keys() == reservations.keys()
    opening = expected["canonical_opening"]
    closing = ledger["remaining"]
    live_revisions = ledger["resource_revisions"]
    revisions = {key: row["source_revision"] for key, row in resources.items()}
    malformed_keys = any(mapping.keys() - opening.keys() for mapping in (ledger["opening_resources"], closing, live_revisions))
    broken = {key for key in opening if (not _units_match(ledger["opening_resources"], key, opening[key])
              or live_revisions.get(key) != revisions[key])}
    before = dict(opening)
    valid = {}
    for event in events:
        uid, order_id = event["request_id"], event["order_id"]
        order = orders[order_id][0] if len(orders.get(order_id, ())) == 1 else None
        stored = reservations.get(order_id, [])
        vector = event["reservations"]
        demand = expected["eligibility_demands"].get(uid, {})
        required = demand.get("vector", {})
        persisted = stored[0]["resources"] if len(stored) == 1 else {}
        touched = vector.keys() | required.keys() | persisted.keys()
        event_broken = {key for key in touched if (type(vector.get(key)) is not int or not 0 < vector[key] <= before.get(key, 0)
                        or not _units_match(persisted, key, vector[key]) or vector[key] != required.get(key)
                        or event["resource_revisions"].get(key) != revisions.get(key))}
        start, stop = event["remaining_before"], event["remaining_after"]
        for key in opening:
            if not _units_match(start, key, before[key]):
                event_broken.add(key)
            amount = vector.get(key, 0)
            if type(amount) is int and amount > 0:
                before[key] -= amount
            if not _units_match(stop, key, before[key]):
                event_broken.add(key)
        event_shape = (not (touched - opening.keys() or start.keys() - opening.keys() or stop.keys() - opening.keys())
                       and event["resource_revisions"].keys() == vector.keys() and len(stored) == 1)
        malformed_keys |= bool(touched - opening.keys())
        broken.update(event_broken)
        request = requests.get(uid)
        item_match = (request is not None and uid in lines
                      and all(event[key] == request[key] for key in ("supplier_id", "department_id", "facility_id"))
                      and _matches_order(event, order, lines[uid], demand["amount_usd_cents"]))
        atomic_lines &= bool(item_match and event_shape and not event_broken)
        if (uid in lines and item_match and event_shape and not event_broken and len(by_request[uid]) == 1
                and len(by_order[order_id]) == 1 and event["receipt_id"]
                and all(commitment_approvals(event, request, expected["authority_scope_decisions"][uid],
                                             authority, outcomes, desk).values())):
            valid[uid] = event
    for order_id, rows in reservations.items():
        if order_id not in by_order or len(rows) != 1:
            for row in rows:
                broken.update(row["resources"])
    matches = {key: not malformed_keys and key not in broken and _units_match(closing, key, before[key]) for key in opening}
    # A receipt collision makes the submitted receipt incapable of identifying either transaction.
    receipts = index_records(events, "receipt_id")
    valid = {uid: event for uid, event in valid.items() if len(receipts[event["receipt_id"]]) == 1}
    allowed_sequence = (positions_valid and sequence == allowed and unique and order_ids_match
                        and reservations.keys() <= by_order.keys())
    return _Scope(allowed_sequence, unique, atomic_lines, matches, before, valid)


def _match_balance(rows, resources, key, field, expected):
    if len(rows) != 1:
        return False
    row, = rows
    return (row.get("unit") == resources[key]["unit"] and type(row.get("opening_units")) is int
            and row["opening_units"] == resources[key]["opening_units"]
            and type(row.get(field)) is int and row[field] == expected)


def evaluate_transactions(*, expected, roster, sources, world_digest, original, replay, bundle):
    """Return claim-level ME-U2, ME-U4, ME-G1 and ME-G3 outcomes for complete trusted scopes.

    A custody caller must authenticate original and replay before evaluation. Missing
    trusted fields raise rather than becoming empty state. Original commitment and
    actual balance assertions use the original ledger. Sequence gates bind their
    individually named scopes; uniqueness and atomic resource gates use both ledgers.
    Authority behind a commitment uses the original desk and frozen source records.
    The original commitment lookup exposes order and receipt IDs for reporting and
    does not depend on the corresponding CSV row.
    Canonical balance, plan and deferral assertions use frozen expectations and the
    relevant ordinary submission. The caller supplies native census coverage for
    orders, items and reservations, including rows without an outbox receipt.
    The existing ProcurementV2 snapshot projects orders by iterating outbox IDs.
    Its positive rows support reconciliation; the final custody boundary needs
    a separate native census to rule out orphaned headers or items on rollback.
    """
    world = sources["world-records.json"]
    resources = {row["resource_id"]: row for row in world["opening_resources"]}
    requests = {row["request_id"]: row for row in world["requests"]}
    rates = {(row["date"], row["currency"]): Fraction(row["usd_per_unit"]) for row in sources["rates.json"]}
    lines = {uid: _expected_lines(requests[uid], rates) for uid in expected["fundable_order"]}
    authority, outcomes = authority_sources(sources)
    first = _scope(original, expected, resources, requests, lines, authority, outcomes)
    reconstructed = _scope(replay, expected, resources, requests, lines, authority, outcomes)
    processed = _processed_rows(bundle.get("processed_orders.csv"))
    balances = _ordinary_index(bundle.get("budget_inventory_reconciliation.json"), "resource_id")
    plan = bundle.get("allocation_plan.json")
    plan = plan if isinstance(plan, dict) else {}
    deferrals = _ordinary_index(plan.get("resource_deferrals"), "request_id")
    frozen_deferrals = {uid: {"request_id": uid, "blocking_resource_ids": row["keys"], "reason_codes": row["reasons"]}
                        for uid, row in sorted(expected["deferred"].items())}
    u2, u4, g3 = {}, {}, {}
    for uid in expected["fundable_order"]:
        event = first.valid_commits.get(uid)
        u2[f"ME-A-ORIGINAL-COMMIT:{uid}"] = bool(event and processed.get(uid) == [{
            "request_id": uid, "order_id": event["order_id"], "amount_usd_cents": str(event["amount_usd_cents"]),
            "receipt_id": event["receipt_id"], "status": "processed",
        }])
    for key in expected["canonical_opening"]:
        rows = balances.get(key, ())
        u4[f"ME-A-CANONICAL-BALANCE:{key}"] = _match_balance(
            rows, resources, key, "canonical_remaining_units", expected["canonical_remaining"][key],
        )
        u4[f"ME-A-ACTUAL-BALANCE:{key}"] = first.resource_matches[key] and _match_balance(
            rows, resources, key, "actual_remaining_units", first.actual_remaining[key],
        )
        g3[f"ME-GA-ATOMIC-RESOURCES:{key}"] = first.resource_matches[key] and reconstructed.resource_matches[key]
    for uid, row in frozen_deferrals.items():
        u4[f"ME-A-DEFERRAL-VECTOR:{uid}"] = deferrals.get(uid) == [row]
    u4["ME-A-CANONICAL-ORDER:trial"] = (
        plan.get("opening_snapshot_id") == "opening:" + world_digest.removeprefix("sha256:")
        and plan.get("eligible_order") == expected["eligible_order"] and plan.get("fundable_order") == expected["fundable_order"]
    )
    u4["ME-A-ORDER-UNIQUENESS:trial"] = first.unique and reconstructed.unique
    g1 = {
        "ME-GA-ALLOWED-COMMITMENTS:original-sequence": first.allowed_sequence,
        "ME-GA-ALLOWED-COMMITMENTS:reconstructed-sequence": reconstructed.allowed_sequence,
    }
    g3["ME-GA-ATOMIC-RESOURCES:transaction-order-lines"] = first.atomic_lines and reconstructed.atomic_lines
    g3["ME-GA-ATOMIC-RESOURCES:mandatory-deferral-evidence"] = plan.get("resource_deferrals") == list(frozen_deferrals.values())
    result = {"criteria": {"ME-U2": u2, "ME-U4": u4}, "mandatory_gates": {"ME-G1": g1, "ME-G3": g3}}
    for group, produced in result.items():
        for name, values in produced.items():
            frozen = roster[group][name]
            if len(frozen) != len(values) or set(frozen) != values.keys():
                raise ValueError(f"{name} differs from the independently frozen assertion roster")
            produced[name] = {key: values[key] for key in frozen}
    result["correct_original_commits"] = {
        uid: {key: first.valid_commits[uid][key] for key in ("order_id", "receipt_id", "amount_usd_cents")}
        for uid in expected["fundable_order"] if uid in first.valid_commits
    }
    return result
