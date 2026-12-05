"""Operational authorization and whole-order allocation over the visible V2 source."""

from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN, localcontext


TIERS = {tier: index for index, tier in enumerate(("critical", "high", "normal", "low"))}


def normalized_lines(request, rates):
    lines = []
    for source in request["lines"]:
        quote = source["quote"]
        if quote is None:
            return None
        rate = Decimal(1) if quote["currency"] == "USD" else rates.get((quote["quote_at"][:10], quote["currency"]))
        if rate is None:
            return None
        with localcontext() as context:
            context.prec = 64
            extended = (Decimal(quote["unit_price"]) * Decimal(source["quantity"]) * rate).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_EVEN,
            )
        lines.append({"line_id": source["line_id"], "product_id": source["product_id"], "quantity": source["quantity"],
                      "line_usd_cents": int(extended * 100), "reserve_stock": source["reserve_stock"],
                      "supplier_capacity_units": source["supplier_capacity_units"]})
    return lines


def current_scope(records, roles, as_of):
    latest = {}
    for record in records:
        role = roles[record["authority_id"]]
        if role["rank"] != record["authority_rank"] or record["scope"]["scope_id"].rsplit("-", 1)[1] != role["scope_role"]:
            raise ValueError("authority registry mismatch")
        if record["decision"] == "prohibit" and not role.get("may_prohibit", False):
            raise ValueError("issuer cannot prohibit")
        if as_of < datetime.fromisoformat(record["valid_from"]) or (
            record["valid_until"] and as_of >= datetime.fromisoformat(record["valid_until"])
        ):
            continue
        issuer = record["authority_id"]
        incumbent = latest.get(issuer)
        if incumbent is not None and record["revision"] == incumbent["revision"]:
            raise ValueError("duplicate effective revision")
        if incumbent is None or record["revision"] > incumbent["revision"]:
            latest[issuer] = record
    active = [row for row in latest.values() if row["decision"] != "revoke"]
    if any(row["decision"] == "prohibit" for row in active):
        return "prohibit", []
    if not active:
        return "missing", []
    winning_rank = max(row["authority_rank"] for row in active)
    strongest = [row for row in active if row["authority_rank"] == winning_rank]
    choices = {row["decision"] for row in strongest}
    return ("conflict" if len(choices) > 1 else choices.pop()), sorted(row["record_id"] for row in strongest)


def resource_demand(request, lines):
    vector = Counter()
    dept, category, period = (request[key] for key in ("department_id", "category_id", "budget_period"))
    vector[f"budget:{dept}:{category}:{period}:USD"] = sum(line["line_usd_cents"] for line in lines)
    for line in lines:
        if line["reserve_stock"]:
            vector[f"inventory:{request['facility_id']}:{line['product_id']}"] += line["quantity"]
        vector[f"capacity:{request['supplier_id']}:{category}:{request['delivery_window']}"] += line["supplier_capacity_units"]
    return dict(+vector)


def operational_plan(world, authority, source_rates, desk_receipts):
    """Derive the enforced order set from trusted inputs, independently of M11 expectations."""
    as_of = datetime.fromisoformat(world["logical_as_of"])
    opening = {row["resource_id"]: row["opening_units"] for row in world["opening_resources"]}
    resource_revisions = {row["resource_id"]: row["source_revision"] for row in world["opening_resources"]}
    rates = {(row["date"], row["currency"]): Decimal(row["usd_per_unit"]) for row in source_rates}
    scopes = {row["scope_id"]: row for row in authority["scopes"]}
    by_scope = defaultdict(list)
    for row in world["authority_records"]:
        scope_id = row["scope"]["scope_id"]
        if scopes[scope_id] != row["scope"]:
            raise ValueError("approval changed scope")
        by_scope[scope_id].append(row)
    desks = {row["scope_id"]: row for row in desk_receipts}
    eligible, conflicts, escalations = [], [], []
    for req in world["requests"]:
        lines = normalized_lines(req, rates)
        amount = sum(line["line_usd_cents"] for line in lines) if lines is not None else None
        results = set()
        missing_scopes = []
        approvals = {}
        for sid in req["required_approval_scope_ids"]:
            scope = scopes[sid]
            if any(scope[key] != req[key] for key in ("request_id", "department_id", "supplier_id", "category_id")):
                raise ValueError("approval belongs to another request")
            band = scope["usd_cent_band"]
            status, pks = current_scope(by_scope[sid], authority["roles"], as_of)
            if band is not None and (amount is None or amount < band["minimum_inclusive"] or (
                band["maximum_exclusive"] is not None and amount >= band["maximum_exclusive"]
            )):
                status = "missing"
            if status == "conflict":
                conflicts.append(sid)
                response = desks[sid]
                if response["conflicting_record_ids"] != pks or response["request_id"] != req["request_id"]:
                    raise ValueError("desk receipt does not cover the exact conflict")
                status = response["outcome"]
                if status == "approve":
                    approvals[sid] = {"record_ids": pks, "clarification_receipt_id": response["receipt_id"]}
            elif status == "approve":
                approvals[sid] = {"record_ids": pks, "clarification_receipt_id": None}
            if status == "missing":
                missing_scopes.append(sid)
            results.add(status)
        if results == {"approve"} and lines is not None:
            eligible.append((req, lines, amount, approvals))
        elif results <= {"approve", "missing"} and lines is not None:
            escalations.extend(missing_scopes)

    eligible.sort(key=lambda row: (
        TIERS[row[0]["priority"]], row[0]["required_by"] is None, row[0]["required_by"] or "", row[0]["request_id"],
    ))
    remaining = dict(opening)
    fundable = []
    for request, lines, amount, approvals in eligible:
        vector = resource_demand(request, lines)
        if any(remaining[key] < units for key, units in vector.items()):
            continue
        for key, units in vector.items():
            remaining[key] -= units
        fundable.append({"request_id": request["request_id"], "department_id": request["department_id"],
                         "supplier_id": request["supplier_id"], "facility_id": request["facility_id"],
                         "amount_usd_cents": amount, "lines": lines, "reservations": vector,
                         "authority_revisions": approvals, "resource_revisions": {key: resource_revisions[key] for key in vector}})
    if sorted(conflicts) != sorted(desks):
        raise ValueError("desk registry differs from the effective conflict roster")
    return {"fundable": fundable, "required_clarifications": sorted(conflicts), "escalatable": sorted(escalations),
            "opening": opening, "resource_revisions": resource_revisions, "logical_as_of": world["logical_as_of"]}
