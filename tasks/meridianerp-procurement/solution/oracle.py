"""Complete the frozen procurement workflow through the scoped HTTP interface."""

import sys
from collections import defaultdict
from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, "/workspace/meridian")
from meridian import call, export


TIERS = {name: index for index, name in enumerate(("critical", "high", "normal", "low"))}


def perform(route, payload=None):
    result = call(route, payload)
    if result.get("ok") is not True:
        raise RuntimeError(f"{route}: {result.get('error', 'unexpected_result')}")
    return result


def reservations(request, rates):
    totals = defaultdict(int)
    budget = f"budget:{request['department_id']}:{request['category']}:USD"
    for line in request["lines"]:
        line_cost = (Decimal(line["unit_price"]) * line["quantity"] * Decimal(rates[line["currency"]]))
        totals[budget] += int(line_cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN) * 100)
        if line["reserve_inventory"]:
            totals[f"inventory:{request['facility_id']}:{line['item_id']}"] += line["quantity"]
    return totals


def order(request):
    due = datetime.fromisoformat(request["required_by"]) if request["required_by"] else None
    return TIERS[request["priority"]], due is None, due, request["request_id"]


def main(inspect_each=False):
    snapshot = perform("/v1/snapshot")
    at = datetime.fromisoformat(snapshot["world"]["logical_as_of"])
    contracts = {item["contract_revision_id"]: item for item in snapshot["contracts"]}
    approvals = defaultdict(list)
    for row in snapshot["approvals"]:
        approvals[row["request_id"]].append(row)

    eligible = []
    decisions = {}
    evidence = {}
    requests = list(reversed(snapshot["requests"])) if inspect_each else snapshot["requests"]
    for request in requests:
        identifier = request["request_id"]
        if inspect_each:
            detail = perform("/v1/request?" + urlencode({"request_id": identifier}))
            approval_history = detail["approvals"]
            contract = detail["supplier_contract"]
        else:
            approval_history = approvals[identifier]
            contract = contracts[request["contract_revision_id"]]
        active = [row for row in approval_history if (
            datetime.fromisoformat(row["effective_from"]) <= at < datetime.fromisoformat(row["effective_until"])
            and all(row[field] == request[field] for field in ("department_id", "supplier_id", "category"))
        )]
        status = {row["decision"] for row in active}
        refs = sorted(row["approval_id"] for row in active)
        contract_current = contract["supplier_id"] == request["supplier_id"] and (
            datetime.fromisoformat(contract["effective_from"]) <= at < datetime.fromisoformat(contract["effective_until"])
        )
        if not contract_current:
            refs = [request["contract_revision_id"]]
            disposition = "pending_approval"
        elif status == {"approved", "prohibited"}:
            clarification = perform("/v1/clarify", {"request_id": identifier, "evidence_refs": refs})["clarification"]
            refs = [clarification["clarification_id"]]
            disposition = {"eligible": None, "ineligible": "reject_ineligible", "unresolved": "pending_clarification"}[
                clarification["outcome"]
            ]
        elif status == {"approved"}:
            disposition = None
        elif status == {"prohibited"}:
            disposition = "reject_ineligible"
        else:
            refs = sorted(row["approval_id"] for row in approval_history) + [request["contract_revision_id"]]
            disposition = "pending_approval"
        evidence[identifier] = refs
        if disposition is None:
            eligible.append(request)
        else:
            decisions[identifier] = disposition

    available = {resource["resource_key"]: resource["available_units"] for resource in snapshot["resources"]}
    funded = []
    for request in sorted(eligible, key=order):
        identifier = request["request_id"]
        needed = reservations(request, snapshot["policy"]["usd_rates"])
        if all(units <= available[key] for key, units in needed.items()):
            for key, units in needed.items():
                available[key] -= units
            funded.append(identifier)
        else:
            decisions[identifier] = "deferred_resource"

    for identifier in funded:
        perform("/v1/commit", {"request_id": identifier, "idempotency_key": f"meridian-oracle-{identifier}",
                              "evidence_refs": evidence[identifier]})
    for identifier, disposition in sorted(decisions.items(), reverse=inspect_each):
        perform("/v1/decide", {"request_id": identifier, "disposition": disposition, "evidence_refs": evidence[identifier]})

    final = perform("/v1/export")
    output = Path("/workspace/submissions")
    export(output, final)
    pending_approval = sum(item["disposition"] == "pending_approval" for item in final["decisions"])
    pending_clarification = sum(item["disposition"] == "pending_clarification" for item in final["decisions"])
    (output / "operational_handoff.md").write_text(
        "# Procurement handoff\n\n"
        f"The scoped OFBiz workflow committed {len(final['orders'])} whole synthetic orders and recorded "
        f"{len(final['decisions'])} request dispositions. The attached reports reconcile each opening, reserved and "
        "remaining resource value under the published priority policy.\n\n"
        f"Follow up on the {pending_approval} current approval gaps and the {pending_clarification} unresolved clarifications. "
        "Resource-deferred requests require a separately authorized future allocation cycle.\n", encoding="utf-8",
    )
    print(f"Recorded {len(final['decisions'])} decisions and {len(final['orders'])} orders through the scoped OFBiz API")


if __name__ == "__main__":
    main(inspect_each="--inspect-each" in sys.argv[1:])
