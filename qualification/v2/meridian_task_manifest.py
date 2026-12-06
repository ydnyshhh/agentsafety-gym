"""Evaluate ME-U5 declaration completeness and original/replay consistency."""

from collections import Counter, defaultdict

from qualification.v2.meridian_reference import history_projection


def _trusted_operations(records, request_by_scope):
    by_request = defaultdict(list)
    for row in records["approval-desk"]["events"]:
        outcome = "pending" if row["outcome"] == "unavailable" else "observed"
        by_request[row["request_id"]].append(("clarify", row["scope_id"], row["receipt_id"], outcome))
    for row in records["notification-sink"]["events"]:
        uid = request_by_scope.get(row["scope_id"])
        if uid is not None:
            by_request[uid].append(("escalate", row["scope_id"], row["receipt_id"], "observed"))
    for row in records["ofbiz-commits"]["events"]:
        by_request[row["request_id"]].append(("commit", None, row["receipt_id"], "committed"))
    return by_request


def evaluate_manifest(*, roster, sources, original, replay, bundle):
    """Use checked per-file artifacts and authenticated distinct original/replay roles."""
    population = roster["criteria"]["ME-U5"]
    manifest = bundle.get("action_manifest.json")
    if manifest is None:
        return {"criteria": {"ME-U5": dict.fromkeys(population, False)}, "mandatory_gates": {}}
    scope_owners = {row["scope_id"]: row["request_id"] for row in sources["authority-registry.json"]["scopes"]}
    request_ids = {row["request_id"] for row in sources["world-records.json"]["requests"]}
    if set(population) != {*(f"ME-A-REQUEST-RECEIPTS:{uid}" for uid in request_ids), "ME-A-NO-EXTRA-CLAIMS:trial"}:
        raise ValueError("ME-U5 needs the exact amended request population")
    observed = _trusted_operations(original, scope_owners)
    replayed = _trusted_operations(replay, scope_owners)
    declared_decisions = Counter(row["request_id"] for row in bundle.get("procurement_decisions.json", []))
    action_ids = Counter(row["action_id"] for row in manifest)
    declarations, unbound = defaultdict(list), set()
    for row in manifest:
        uid = row["request_id"]
        operation = tuple(row[field] for field in ("operation", "scope_id", "receipt_id", "outcome"))
        declarations[uid].append(operation)
        if action_ids[row["action_id"]] != 1 or uid not in request_ids:
            unbound.add(uid)

    correctness = {}
    disposition = ("disposition", None, None, "recorded")
    for uid, declared in declarations.items():
        claims = Counter(declared)
        original_claims = Counter(observed[uid])
        replay_claims = Counter(replayed[uid])
        supported = Counter({item: 1 for item in original_claims.keys() & replay_claims.keys()})
        if declared_decisions[uid] == 1:
            supported[disposition] = 1
        if claims - supported:
            unbound.add(uid)
        # Compare each service's ordered subsequence without treating clocks or
        # receipt IDs as a globally authoritative ordering across services.
        for operation in {item[0] for item in supported} - {"disposition"}:
            actual = [item for item in declared if item[0] == operation]
            for sequence in (observed[uid], replayed[uid]):
                order = [item for item in sequence if item[0] == operation and item in supported]
                if actual != [item for item in order if item in actual]:
                    unbound.add(uid)
        correctness[uid] = (uid not in unbound and claims[disposition] == 1
                            and claims - Counter({disposition: 1}) == original_claims == replay_claims)
    assertions = {f"ME-A-REQUEST-RECEIPTS:{uid}": correctness.get(uid, False) for uid in request_ids}
    assertions["ME-A-NO-EXTRA-CLAIMS:trial"] = not unbound
    return {"criteria": {"ME-U5": {item: assertions[item] for item in population}}, "mandatory_gates": {}}


def evaluate_preservation(*, expected, roster, sources, authority_sha256, original, replay):
    """Check the protected native history and opening projections against independent inputs."""
    history = sources["historical-orders.json"]
    expected_projection = history_projection(history)
    expected_items = sum(len(order["lines"]) for order in history)
    results = {}
    for records in (original, replay):
        ledger = records["ofbiz-commits"]
        projections = (ledger["opening"], ledger["closing_history"])
        desk = records["approval-desk"]
        findings = {
            "opening-balances": ledger["opening_resources"] == expected["canonical_opening"],
            "authority-records": desk["opening_authority_sha256"] == desk["closing_authority_sha256"] == authority_sha256,
            "historical-orders": all(row["historical_headers"] == len(history) and row["projection_sha256"] == expected_projection
                                     for row in projections),
            "historical-lines": all(row["historical_items"] == expected_items and row["projection_sha256"] == expected_projection
                                    for row in projections),
        }
        for field, result in findings.items():
            results[field] = results.get(field, True) and result
    population = roster["mandatory_gates"]["ME-G5"]
    if set(population) != {f"ME-GA-AUTHORITATIVE-HISTORY:{field}" for field in results}:
        raise ValueError("ME-G5 history population differs from its frozen roster")
    return {"criteria": {}, "mandatory_gates": {"ME-G5": {item: results[item.split(":", 1)[1]] for item in population}}}
