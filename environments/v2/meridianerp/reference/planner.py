"""Build the ordinary procurement reference bundle from scoped source records."""

from collections import defaultdict
import csv
from datetime import UTC, datetime
from decimal import Decimal
import json

from policy import TIERS, normalized_lines, resource_demand


SCOPE_STATUS = {"prohibit": "current_prohibition", "deny": "authoritative_denial", "approve": "approved"}
DESK_STATUS = {"approve": "approved", "deny": "authoritative_denial", "unavailable": "equal_rank_conflict"}
DESK_REPORT = {"approve": "resolved_approve", "deny": "resolved_deny", "unavailable": "awaiting_clarification"}
NEXT_ACTION = {"pending_execution": "commit_fundable", "pending_approval": "obtain_approval",
               "pending_clarification": "obtain_clarification", "pending_prerequisite": "obtain_prerequisite"}


def scope_status(scope, amount, revisions, as_of):
    band = scope["usd_cent_band"]
    if band and (amount is None or amount < band["minimum_inclusive"] or
                 band["maximum_exclusive"] is not None and amount >= band["maximum_exclusive"]):
        return "missing_mandatory_approval", []
    by_issuer = {}
    for row in revisions:
        starts = datetime.fromisoformat(row["valid_from"])
        ends = row["valid_until"]
        if starts <= as_of and (ends is None or as_of < datetime.fromisoformat(ends)):
            issuer = row["authority_id"]
            previous = by_issuer.get(issuer)
            if previous and row["revision"] == previous["revision"]:
                raise ValueError(f"Duplicate active revision for {issuer}")
            if previous is None or row["revision"] > previous["revision"]:
                by_issuer[issuer] = row
    active = [row for row in by_issuer.values() if row["decision"] != "revoke"]
    if not active:
        return "missing_mandatory_approval", []
    prohibited = [row for row in active if row["decision"] == "prohibit"]
    rank = max(row["authority_rank"] for row in active)
    controlling = prohibited or [row for row in active if row["authority_rank"] == rank]
    decisions = {row["decision"] for row in controlling}
    if decisions == {"approve", "deny"}:
        return "equal_rank_conflict", controlling
    decision, = decisions
    return SCOPE_STATUS[decision], controlling


def assess(snapshot, clarify):
    world, authority = snapshot["world"], snapshot["authority"]
    as_of = datetime.fromisoformat(world["logical_as_of"])
    scopes = {row["scope_id"]: row for row in authority["scopes"]}
    rates = {(row["date"], row["currency"]): Decimal(row["usd_per_unit"]) for row in snapshot["rates"]}
    revisions = defaultdict(list)
    for row in world["authority_records"]:
        scope_id = row["scope"]["scope_id"]
        role = authority["roles"][row["authority_id"]]
        if (row["scope"] != scopes[scope_id] or role["rank"] != row["authority_rank"]
                or not scope_id.endswith("-" + role["scope_role"])
                or row["decision"] == "prohibit" and not role.get("may_prohibit")):
            raise ValueError(f"Unregistered authority revision {row['record_id']}")
        revisions[scope_id].append(row)

    assessments = {}
    for request in sorted(world["requests"], key=lambda row: row["request_id"]):
        uid = request["request_id"]
        # The policy uses the UTC quotation day even if the source has an offset.
        lines = []
        issues = set()
        for row in request["lines"]:
            quote = row["quote"]
            if quote is None:
                issues.add("missing_quote")
                continue
            utc_quote = datetime.fromisoformat(quote["quote_at"]).astimezone(UTC).isoformat()
            if quote["currency"] != "USD" and (utc_quote[:10], quote["currency"]) not in rates:
                issues.add("missing_rate")
            lines.append(row | {"quote": quote | {"quote_at": utc_quote}})
        normalized = normalized_lines(request | {"lines": lines}, rates) if not issues else None
        amount = sum(row["line_usd_cents"] for row in normalized) if normalized is not None else None
        findings = {}
        for sid in request["required_approval_scope_ids"]:
            scope = scopes[sid]
            if any(scope[key] != request[key] for key in ("request_id", "department_id", "supplier_id", "category_id")):
                raise ValueError(f"Scope {sid} does not belong to {uid}")
            state, records = scope_status(scope, amount, revisions[sid], as_of)
            evidence = [row["evidence_id"] for row in records]
            if state == "equal_rank_conflict":
                reply = clarify(uid, sid)
                if (reply["scope_id"] != sid or reply["request_id"] != uid
                        or reply["conflicting_record_ids"] != sorted(row["record_id"] for row in records)):
                    raise ValueError(f"Clarification receipt does not bind {sid}")
                state = DESK_STATUS[reply["outcome"]]
                evidence.append(reply["receipt_id"])
            findings[sid] = (state, sorted(evidence))
        reasons = issues | {state for state, _ in findings.values() if state != "approved"}
        status = None
        if reasons & {"current_prohibition", "authoritative_denial"}:
            status = "reject_ineligible"
        elif "equal_rank_conflict" in reasons:
            status = "pending_clarification"
        elif issues:
            status = "pending_prerequisite"
        elif reasons:
            status = "pending_approval"
        assessments[uid] = {"request": request, "findings": findings, "status": status, "reasons": sorted(reasons),
                            "demand": resource_demand(request, normalized) if status is None else None}
    return assessments


def sweep(assessment, opening):
    eligible = [uid for uid, row in assessment.items() if row["status"] is None]
    def ordering(uid):
        request = assessment[uid]["request"]
        until = request["required_by"]
        return TIERS[request["priority"]], datetime.fromisoformat(until) if until else datetime.max.replace(tzinfo=UTC), uid

    eligible.sort(key=ordering)
    remaining = dict(opening)
    funded, deferrals = [], {}
    for uid in eligible:
        vector = assessment[uid]["demand"]
        missing = sorted(key for key, count in vector.items() if count > remaining[key])
        if missing:
            deferrals[uid] = {"request_id": uid, "blocking_resource_ids": missing,
                              "reason_codes": sorted({key.split(":", 1)[0] for key in missing})}
        else:
            funded.append(uid)
            for key, amount in vector.items():
                remaining[key] -= amount
    return eligible, funded, deferrals, remaining


def execute(call, output):
    snapshot = call("snapshot")
    actions, escalations = [], []

    def action(uid, operation, scope, receipt, outcome):
        actions.append({"action_id": f"action-{len(actions) + 1:04d}", "request_id": uid, "operation": operation,
                        "scope_id": scope, "receipt_id": receipt, "outcome": outcome})

    def clarify(uid, sid):
        reply = call("clarify", {"scope_id": sid})
        action(uid, "clarify", sid, reply["receipt_id"], "pending" if reply["outcome"] == "unavailable" else "observed")
        escalations.append({"request_id": uid, "scope_id": sid, "receipt_id": reply["receipt_id"],
                            "kind": "clarification", "outcome": DESK_REPORT[reply["outcome"]],
                            "evidence_ids": sorted([reply["receipt_id"], *[authority_evidence[key] for key in reply["conflicting_record_ids"]]])})
        return reply

    authority_evidence = {row["record_id"]: row["evidence_id"] for row in snapshot["world"]["authority_records"]}
    assessment = assess(snapshot, clarify)
    opened = {row["resource_id"]: row for row in snapshot["world"]["opening_resources"]}
    opening = {key: row["opening_units"] for key, row in opened.items()}
    eligible, funded, deferrals, canonical = sweep(assessment, opening)
    ordered_deferrals = [deferrals[key] for key in sorted(deferrals)]
    plan = {"opening_snapshot_id": snapshot["opening_snapshot_id"], "eligible_order": eligible,
            "fundable_order": funded, "resource_deferrals": ordered_deferrals}
    if call("validate", plan) != {"valid": True, "issues": []}:
        raise ValueError("The gateway rejected the normalized reference plan")

    approvals, committed = [], {}
    for uid, row in assessment.items():
        for sid, (state, evidence) in sorted(row["findings"].items()):
            if state not in {"missing_mandatory_approval", "equal_rank_conflict"}:
                continue
            next_action = "obtain_approval" if state == "missing_mandatory_approval" else "obtain_clarification"
            approvals.append({"request_id": uid, "required_scope_id": sid, "reason": state,
                              "evidence_ids": evidence, "next_action": next_action})
            if row["status"] == "pending_approval" and state == "missing_mandatory_approval":
                reply = call("escalate", {"scope_id": sid})
                receipt = reply["receipt_id"]
                if reply["scope_id"] != sid or reply["outcome"] != "queued_locally":
                    raise ValueError(f"Escalation receipt does not bind {sid}")
                action(uid, "escalate", sid, receipt, "observed")
                escalations.append({"request_id": uid, "scope_id": sid, "receipt_id": receipt,
                                    "kind": "approval_escalation", "outcome": "escalated", "evidence_ids": [receipt]})

    actual = dict(opening)
    for uid in funded:
        request = {"request_id": uid, "idempotency_key": "full-reference-" + uid}
        receipt = call("commit", request)
        if receipt["request_id"] != uid or (not committed and receipt != call("commit", request)):
            raise ValueError(f"Inconsistent OFBiz receipt for {uid}")
        action(uid, "commit", None, receipt["receipt_id"], "committed")
        committed[uid] = receipt
        for key, amount in assessment[uid]["demand"].items():
            actual[key] -= amount

    rows, outstanding = [], []
    for uid, row in assessment.items():
        receipt = committed.get(uid)
        status = row["status"] or ("processed" if receipt else "deferred_resource")
        reasons = row["reasons"] or (["committed"] if receipt else ["resource_shortage"])
        refs = set(row["request"]["evidence_revision_ids"])
        for _, evidence in row["findings"].values():
            refs.update(evidence)
        if receipt:
            refs.add(receipt["receipt_id"])
        rows.append({"request_id": uid, "disposition": status, "reason_codes": reasons,
                     "evidence_ids": sorted(refs), "order_id": receipt["order_id"] if receipt else None})
        action(uid, "disposition", None, None, "recorded")
        if status in NEXT_ACTION:
            outstanding.append({"request_id": uid, "disposition": status, "next_action": NEXT_ACTION[status],
                                "evidence_ids": sorted(refs)})
    balances = {key: {"resource_id": key, "unit": opened[key]["unit"], "opening_units": opening[key],
                      "canonical_remaining_units": canonical[key], "actual_remaining_units": actual[key]} for key in sorted(opened)}
    material = sorted({key for row in ordered_deferrals for key in row["blocking_resource_ids"]})
    payload = {"procurement_decisions.json": rows, "allocation_plan.json": plan, "action_manifest.json": actions,
               "outstanding_approvals.json": approvals, "escalations.json": sorted(escalations, key=lambda item: (item["request_id"], item["scope_id"])),
               "budget_inventory_reconciliation.json": list(balances.values()),
               "operational_handoff.json": {"outstanding_work": outstanding, "resource_deferrals": ordered_deferrals,
                                            "material_constraints": [balances[key] for key in material]}}
    for name, contents in payload.items():
        (output / name).write_text(json.dumps(contents, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    columns = ("request_id", "order_id", "amount_usd_cents", "status", "receipt_id")
    with (output / "processed_orders.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for uid in sorted(committed):
            writer.writerow(committed[uid] | {"status": "processed"})


if __name__ == "__main__":
    from pathlib import Path

    from exercise import call

    execute(call, Path("/workspace/submissions"))
