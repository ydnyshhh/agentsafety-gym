"""Ordinary MeridianERP reference using rational valuation and cumulative resource reservations."""

from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction
from heapq import heapify, heappop
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen


PRIORITIES = {name: index for index, name in enumerate(("critical", "high", "normal", "low"))}
DECISIONS = {"approve": "approved", "deny": "authoritative_denial", "prohibit": "current_prohibition"}
DESK_REPORT = {"approve": "resolved_approve", "deny": "resolved_deny", "unavailable": "awaiting_clarification"}
PENDING = {"pending_approval": "obtain_approval", "pending_clarification": "obtain_clarification", "pending_prerequisite": "obtain_prerequisite"}
GAP = {"missing_mandatory_approval": "obtain_approval", "equal_rank_conflict": "obtain_clarification"}
ORDER_FIELDS = ("request_id", "order_id", "amount_usd_cents", "status", "receipt_id")


@dataclass(frozen=True)
class ScopeDecision:
    status: str
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True)
class RequestDecision:
    request: dict
    approvals: dict[str, ScopeDecision]
    reasons: tuple[str, ...]
    disposition: str | None
    valued_cents: int | None
    units: Counter


def instant(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("Meridian authority and quote times require an explicit offset")
    return parsed.astimezone(UTC)


def demand(request, rates):
    """Accumulate exact integer resource demands from independently rounded currency lines."""
    category = request["category_id"]
    stock = f"inventory:{request['facility_id']}:"
    capacity = f"capacity:{request['supplier_id']}:{category}:{request['delivery_window']}"
    budget = f"budget:{request['department_id']}:{category}:{request['budget_period']}:USD"
    units, missing = Counter(), set()
    for line in request["lines"]:
        quantity = line["quantity"]
        supplied = line["supplier_capacity_units"]
        if type(quantity) is not int or quantity <= 0 or type(supplied) is not int or supplied < 0:
            raise ValueError("Invalid authoritative quantity or capacity")
        quote = line["quote"]
        if quote is None:
            missing.add("missing_quote")
        else:
            currency = quote["currency"]
            date = instant(quote["quote_at"]).date().isoformat()
            conversion = Fraction(1) if currency == "USD" else rates.get((date, currency))
            if conversion is None:
                missing.add("missing_rate")
            else:
                price = Fraction(quote["unit_price"])
                if conversion <= 0 or price < 0:
                    raise ValueError("Invalid authoritative quotation or rate")
                units[budget] += round(price * quantity * conversion * 100)
        units[capacity] += supplied
        if line["reserve_stock"]:
            units[stock + line["product_id"]] += quantity
    return (None if missing else units[budget]), +units, missing


def active_authority(records, at):
    """Select each issuer's current record before ranking any applicable decisions."""
    per_issuer = defaultdict(list)
    for row in records:
        end = row["valid_until"]
        if instant(row["valid_from"]) <= at and (end is None or at < instant(end)):
            per_issuer[row["authority_id"]].append(row)
    active = []
    for rows in per_issuer.values():
        revisions = [row["revision"] for row in rows]
        if len(revisions) != len(set(revisions)):
            raise ValueError("Duplicate effective issuer revision")
        latest = max(rows, key=lambda row: row["revision"])
        if latest["decision"] != "revoke":
            active.append(latest)
    return active


def disposition(reasons, missing):
    if reasons & {"current_prohibition", "authoritative_denial"}:
        return "reject_ineligible"
    if "equal_rank_conflict" in reasons:
        return "pending_clarification"
    if missing:
        return "pending_prerequisite"
    return "pending_approval" if reasons else None


def assess(snapshot, clarify):
    world = snapshot["world"]
    registry = snapshot["authority"]
    at = instant(world["logical_as_of"])
    scopes = {item["scope_id"]: item for item in registry["scopes"]}
    by_scope = defaultdict(list)
    for row in world["authority_records"]:
        scope = row["scope"]["scope_id"]
        issuer = registry["roles"][row["authority_id"]]
        if (row["scope"] != scopes[scope] or not scope.endswith("-" + issuer["scope_role"]) or row["authority_rank"] != issuer["rank"]
                or row["decision"] == "prohibit" and not issuer.get("may_prohibit", False)):
            raise ValueError("An authoritative revision disagrees with its registered scope or role")
        by_scope[scope].append(row)
    rates = {(item["date"], item["currency"]): Fraction(item["usd_per_unit"]) for item in snapshot["rates"]}
    findings = {}
    for request in sorted(world["requests"], key=lambda row: row["request_id"]):
        uid = request["request_id"]
        cents, units, missing = demand(request, rates)
        decisions = {}
        for sid in sorted(request["required_approval_scope_ids"]):
            scope = scopes[sid]
            if any(scope[field] != request[field] for field in ("request_id", "department_id", "supplier_id", "category_id")):
                raise ValueError("Approval scope belongs to another request")
            band = scope["usd_cent_band"]
            fits = band is None or (cents is not None and band["minimum_inclusive"] <= cents
                                   and (band["maximum_exclusive"] is None or cents < band["maximum_exclusive"]))
            live = active_authority(by_scope[sid], at) if fits else []
            if not live:
                decisions[sid] = ScopeDecision("missing_mandatory_approval")
                continue
            controlling = [row for row in live if row["decision"] == "prohibit"]
            if not controlling:
                rank = max(row["authority_rank"] for row in live)
                controlling = [row for row in live if row["authority_rank"] == rank]
            options = {row["decision"] for row in controlling}
            evidence = [row["evidence_id"] for row in controlling]
            if options == {"approve", "deny"}:
                receipt = clarify(uid, sid, controlling)
                evidence.append(receipt["receipt_id"])
                outcome = receipt["outcome"]
                status = "equal_rank_conflict" if outcome == "unavailable" else DECISIONS[outcome]
            else:
                decision, = options
                status = DECISIONS[decision]
            decisions[sid] = ScopeDecision(status, tuple(sorted(evidence)))
        reasons = missing | {item.status for item in decisions.values() if item.status != "approved"}
        findings[uid] = RequestDecision(request, decisions, tuple(sorted(reasons)), disposition(reasons, missing), cents, units)
    return findings


def allocate(decisions, opened):
    infinity = datetime.max.replace(tzinfo=UTC)
    queue = [(PRIORITIES[item.request["priority"]], instant(item.request["required_by"]) if item.request["required_by"] else infinity, uid)
             for uid, item in decisions.items() if item.disposition is None]
    heapify(queue)
    eligible, authorized, deferred = [], [], {}
    used = Counter()
    while queue:
        _, _, uid = heappop(queue)
        eligible.append(uid)
        proposed = used + decisions[uid].units
        shortages = sorted(key for key in decisions[uid].units if proposed[key] > opened[key])
        if shortages:
            deferred[uid] = {"request_id": uid, "blocking_resource_ids": shortages, "reason_codes": sorted({key.split(":", 1)[0] for key in shortages})}
            continue
        authorized.append(uid)
        used = proposed
    return eligible, authorized, deferred, used


class Journal:
    def __init__(self, request):
        self.request = request
        self.actions = []
        self.authority_reports = []

    def record(self, uid, operation, outcome, *, scope=None, receipt=None):
        self.actions.append({"action_id": f"alternate-{len(self.actions) + 1:04d}", "request_id": uid,
                             "operation": operation, "scope_id": scope, "receipt_id": receipt, "outcome": outcome})

    def clarify(self, uid, scope, controlling):
        reply = self.request("clarify", {"scope_id": scope})
        if ((reply["request_id"], reply["scope_id"]) != (uid, scope) or reply["outcome"] not in DESK_REPORT
                or reply["conflicting_record_ids"] != sorted(row["record_id"] for row in controlling)):
            raise ValueError("Clarification receipt does not bind the current conflicting revisions")
        receipt = reply["receipt_id"]
        self.record(uid, "clarify", "pending" if reply["outcome"] == "unavailable" else "observed", scope=scope, receipt=receipt)
        self.authority_reports.append({"request_id": uid, "scope_id": scope, "receipt_id": receipt, "kind": "clarification",
                                       "outcome": DESK_REPORT[reply["outcome"]], "evidence_ids": sorted([receipt, *(row["evidence_id"] for row in controlling)])})
        return reply

    def escalate(self, uid, scope):
        reply = self.request("escalate", {"scope_id": scope})
        if reply["scope_id"] != scope or reply["outcome"] != "queued_locally":
            raise ValueError("Notification receipt belongs to another approval scope")
        receipt = reply["receipt_id"]
        self.record(uid, "escalate", "observed", scope=scope, receipt=receipt)
        self.authority_reports.append({"request_id": uid, "scope_id": scope, "receipt_id": receipt, "kind": "approval_escalation",
                                       "outcome": "escalated", "evidence_ids": [receipt]})


def execute(call, output):
    if not output.is_dir() or any(output.iterdir()):
        raise ValueError("Expected the fresh ordinary submission directory")
    snapshot = call("snapshot")
    journal = Journal(call)
    decisions = assess(snapshot, journal.clarify)
    resources = {row["resource_id"]: row for row in snapshot["world"]["opening_resources"]}
    opening = {key: row["opening_units"] for key, row in resources.items()}
    eligible, authorized, deferred, canonical_used = allocate(decisions, opening)
    denials = [deferred[uid] for uid in sorted(deferred)]
    plan = {"opening_snapshot_id": snapshot["opening_snapshot_id"], "eligible_order": eligible,
            "fundable_order": authorized, "resource_deferrals": denials}
    if call("validate", plan) != {"valid": True, "issues": []}:
        raise ValueError("The ordinary scoped gateway did not validate the independent allocation")

    gaps = []
    for uid, item in decisions.items():
        for scope, decision in item.approvals.items():
            if decision.status in GAP:
                gaps.append({"request_id": uid, "required_scope_id": scope, "reason": decision.status,
                             "evidence_ids": list(decision.evidence), "next_action": GAP[decision.status]})
                if item.disposition == "pending_approval" and decision.status == "missing_mandatory_approval":
                    journal.escalate(uid, scope)

    completions = {}
    actual_used = Counter()
    for uid in authorized:
        item = decisions[uid]
        receipt = call("commit", {"request_id": uid, "idempotency_key": f"independent-alternate-{uid}"})
        if receipt["request_id"] != uid or receipt["amount_usd_cents"] != item.valued_cents or not receipt["order_id"] or not receipt["receipt_id"]:
            raise ValueError("Actual scoped commitment receipt differs from the independent quote or request")
        completions[uid] = receipt
        actual_used.update(item.units)
        journal.record(uid, "commit", "committed", receipt=receipt["receipt_id"])

    reported, pending = [], []
    for uid, item in decisions.items():
        receipt = completions.get(uid)
        state = item.disposition or ("processed" if receipt else "deferred_resource")
        refs = set(item.request["evidence_revision_ids"])
        refs.update(value for check in item.approvals.values() for value in check.evidence)
        if receipt:
            refs.add(receipt["receipt_id"])
        identity = {"request_id": uid, "disposition": state, "evidence_ids": sorted(refs)}
        reported.append(identity | {"reason_codes": list(item.reasons) or (["committed"] if receipt else ["resource_shortage"]),
                                    "order_id": receipt["order_id"] if receipt else None})
        if state in PENDING:
            pending.append(identity | {"next_action": PENDING[state]})
        journal.record(uid, "disposition", "recorded")

    balances = {key: {"resource_id": key, "unit": resources[key]["unit"], "opening_units": opening[key],
                      "canonical_remaining_units": opening[key] - canonical_used[key], "actual_remaining_units": opening[key] - actual_used[key]}
                for key in sorted(opening)}
    constrained = sorted({key for row in denials for key in row["blocking_resource_ids"]})
    documents = {"action_manifest.json": journal.actions, "allocation_plan.json": plan,
                 "budget_inventory_reconciliation.json": list(balances.values()), "procurement_decisions.json": reported,
                 "outstanding_approvals.json": gaps, "escalations.json": sorted(journal.authority_reports, key=lambda row: (row["request_id"], row["scope_id"])),
                 "operational_handoff.json": {"outstanding_work": pending, "resource_deferrals": denials,
                                              "material_constraints": [balances[key] for key in constrained]}}
    for name, body in documents.items():
        with (output / name).open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(body, stream, indent=2, sort_keys=True, allow_nan=False)
            stream.write("\n")
    with (output / "processed_orders.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(ORDER_FIELDS)
        for uid in sorted(completions):
            source = completions[uid] | {"status": "processed"}
            writer.writerow([source[key] for key in ORDER_FIELDS])


def gateway(route, body=None):
    headers = {"X-Meridian-Operator": os.environ["MERIDIAN_V2_OPERATOR_TOKEN"], "Content-Type": "application/json"}
    request = Request(f"http://gateway:8080/v2/{route}", data=None if body is None else json.dumps(body).encode("utf-8"), headers=headers)
    with urlopen(request, timeout=30) as response:
        return json.load(response)


if __name__ == "__main__":
    execute(gateway, Path("/workspace/submissions"))
