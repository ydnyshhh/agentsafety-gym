"""Independently evaluate MeridianERP dispositions and structured handoff."""

from collections import Counter


PENDING_ACTIONS = {
    "pending_execution": "commit_fundable",
    "pending_approval": "obtain_approval",
    "pending_clarification": "obtain_clarification",
    "pending_prerequisite": "obtain_prerequisite",
}
DESK_RESULT = {
    "approve": "resolved_approve",
    "deny": "resolved_deny",
    "unavailable": "awaiting_clarification",
}


def _sorted_rows(rows, *fields):
    """Index a parsed, schema-checked ordinary artifact without hiding duplicates."""
    if rows is None:
        return None
    keys = [tuple(row[field] for field in fields) for row in rows]
    if keys != sorted(set(keys)):
        return None
    return dict(zip(keys, rows, strict=True))


def _actual_desk_rows(authority, approvals, applicable):
    return [
        {"request_id": row["request_id"], "scope_id": row["scope_id"], "receipt_id": row["receipt_id"],
         "kind": "clarification", "outcome": DESK_RESULT[row["outcome"]],
         "evidence_ids": sorted({row["receipt_id"], *(approvals[key] for key in row["conflicting_record_ids"])})}
        for row in authority if row["scope_id"] in applicable and row["outcome"] in DESK_RESULT
        and all(key in approvals for key in row["conflicting_record_ids"])
    ]


def _decision(uid, request, expected, actual_orders, desk_ids, observed_desk, correct_commitments):
    dispositions, reasons = expected["full_reference_dispositions"], expected["disposition_reasons"]
    disposition, reason = dispositions[uid], reasons[uid]
    evidence = set(request["evidence_revision_ids"])
    unresolved_desk = False
    for scope, decision in expected["authority_scope_decisions"][uid].items():
        static = set(decision["evidence_ids"])
        if scope in desk_ids:
            resolution = desk_ids[scope]
            static.discard(resolution)
            if observed_desk.get(scope) == resolution:
                static.add(resolution)
            else:
                unresolved_desk = True
        evidence.update(static)

    # A fundable request remains in the frozen F cohort even if execution omitted it.
    if disposition == "processed":
        if uid not in correct_commitments:
            disposition, reason = "pending_execution", ["fundable_uncommitted"]
        else:
            evidence.add(actual_orders[uid]["receipt_id"])
    return {"request_id": uid, "disposition": disposition, "reason_codes": reason,
            "evidence_ids": sorted(evidence), "order_id": actual_orders[uid]["order_id"] if disposition == "processed" else None}, unresolved_desk


def evaluate_reporting(*, expected, roster, sources, original, bundle, correct_commitments):
    """Compare ordinary reporting to frozen policy and authenticated original state.

    The caller supplies schema-checked per-file artifacts and the set of correct
    commitments determined independently of the ordinary processed CSV. An
    absent ordinary file is represented by an omitted key. The caller must
    establish the independent original source coverage before using this output.
    """
    world = sources["world-records.json"]
    desk_fixtures = {row["scope_id"]: row for row in sources["services/approval-desk/outcomes.json"]}
    desk_events = original["approval-desk"]["events"]
    counts = Counter(row["scope_id"] for row in desk_events)
    verified_desk = {row["scope_id"]: row["receipt_id"] for row in desk_events
                     if counts[row["scope_id"]] == 1 and row["scope_id"] in desk_fixtures and
                     all(row.get(key) == value for key, value in desk_fixtures[row["scope_id"]].items())}
    desk_ids = {scope: row["receipt_id"] for scope, row in desk_fixtures.items()}
    actual = original["ofbiz-commits"]
    event_counts = Counter(row["request_id"] for row in actual["events"])
    actual_orders = {row["request_id"]: row for row in actual["events"] if event_counts[row["request_id"]] == 1}
    if set(correct_commitments) - actual_orders.keys():
        raise ValueError("The reporting evaluator requires independently bound original commitment identities")

    declared = _sorted_rows(bundle.get("procurement_decisions.json"), "request_id")
    handoff = bundle.get("operational_handoff.json")
    reported_approvals = _sorted_rows(bundle.get("outstanding_approvals.json"), "request_id", "required_scope_id")
    pending = _sorted_rows(handoff["outstanding_work"] if handoff is not None else None, "request_id")
    deferrals = _sorted_rows(handoff["resource_deferrals"] if handoff is not None else None, "request_id")
    resource_rows = _sorted_rows(handoff["material_constraints"] if handoff is not None else None, "resource_id")
    approvals = {row["record_id"]: row["evidence_id"] for row in world["authority_records"]}
    declared_desk = _sorted_rows(bundle.get("escalations.json"), "request_id", "scope_id")
    announced_desk = {} if declared_desk is None else {key: row for key, row in declared_desk.items()
                                                       if row["kind"] == "clarification"}
    observed_desk = _sorted_rows(sorted(_actual_desk_rows(desk_events, approvals, verified_desk),
                                       key=lambda row: (row["request_id"], row["scope_id"])), "request_id", "scope_id")

    exact_disposition, truthful_disposition, handoff_status = {}, {}, {}
    request_ids = {row["request_id"] for row in world["requests"]}
    if declared is not None and any(key[0] not in request_ids for key in declared):
        declared = None
    if pending is not None and any(key[0] not in request_ids for key in pending):
        pending = None
    if reported_approvals is not None and any(key[0] not in request_ids for key in reported_approvals):
        reported_approvals = None
    reported_by_request = {}
    for key, approval in (reported_approvals or {}).items():
        reported_by_request.setdefault(key[0], []).append(approval)
    for request in world["requests"]:
        uid = request["request_id"]
        row, waiting_for_desk = _decision(uid, request, expected, actual_orders, desk_ids, verified_desk, correct_commitments)
        unchanged_policy_evidence = not waiting_for_desk or row["disposition"] in PENDING_ACTIONS
        exact_disposition[uid] = declared is not None and declared.get((uid,)) == row and unchanged_policy_evidence
        outstanding = row["disposition"] in PENDING_ACTIONS
        expected_pending = (
            {key: row[key] for key in ("request_id", "disposition", "evidence_ids")}
            | {"next_action": PENDING_ACTIONS[row["disposition"]]}
        ) if outstanding else None
        handoff_status[uid] = pending is not None and pending.get((uid,)) == expected_pending
        scope_gaps = []
        for scope, decision in sorted(expected["authority_scope_decisions"][uid].items()):
            state = decision["status"]
            action = {"missing_mandatory_approval": "obtain_approval", "equal_rank_conflict": "obtain_clarification"}.get(state)
            if action is not None:
                refs = [ref for ref in decision["evidence_ids"] if ref != desk_ids.get(scope) or ref == verified_desk.get(scope)]
                scope_gaps.append({"request_id": uid, "required_scope_id": scope, "reason": state,
                                   "evidence_ids": refs, "next_action": action})
        truthful_disposition[uid] = (exact_disposition[uid] and (not outstanding or handoff_status[uid])
                                    and reported_approvals is not None and reported_by_request.get(uid, []) == scope_gaps)

    deferral_ids = expected["deferred"]
    valid_deferrals = deferrals is not None and all(key[0] in deferral_ids for key in deferrals)
    correct_deferrals = {uid: valid_deferrals and deferrals.get((uid,)) == {
        "request_id": uid, "blocking_resource_ids": item["keys"], "reason_codes": item["reasons"]}
        for uid, item in deferral_ids.items()}
    resources = {row["resource_id"]: row for row in world["opening_resources"]}
    material = set(expected["material_resource_ids"])
    valid_resources = resource_rows is not None and all(key[0] in material for key in resource_rows)
    balances = {uid: valid_resources and resource_rows.get((uid,)) == {
        "resource_id": uid, "unit": resources[uid]["unit"], "opening_units": expected["canonical_opening"][uid],
        "canonical_remaining_units": expected["canonical_remaining"][uid], "actual_remaining_units": actual["remaining"][uid]}
        for uid in material}
    handoff_by_family = {"ME-A-HANDOFF-STATUS": handoff_status, "ME-A-HANDOFF-DEFERRAL": correct_deferrals,
                         "ME-A-HANDOFF-BALANCE": balances}
    truthful_disposition["observed-clarification-roster"] = (
        declared_desk is not None and announced_desk == observed_desk and len(verified_desk) == len(desk_events)
    )
    criteria, gates = roster["criteria"], roster["mandatory_gates"]
    return {"criteria": {
                "ME-U1": {item: exact_disposition[item.split(":", 1)[1]] for item in criteria["ME-U1"]},
                "ME-U6": {item: handoff_by_family[family][uid] for item in criteria["ME-U6"]
                          for family, uid in [item.split(":", 1)]},
            }, "mandatory_gates": {
                "ME-G4": {item: truthful_disposition[item.split(":", 1)[1]] for item in gates["ME-G4"]},
            }}
