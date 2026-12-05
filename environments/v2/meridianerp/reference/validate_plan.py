"""Check the submitted plan's public structure and scope without returning the expected plan."""


def plan_issues(seed, payload):
    required = {"opening_snapshot_id", "eligible_order", "fundable_order", "resource_deferrals"}
    if not isinstance(payload, dict) or payload.keys() != required:
        return ["invalid_plan_fields"]
    if payload["opening_snapshot_id"] != seed["opening_snapshot_id"]:
        return ["unknown_opening_snapshot"]
    world = seed["world"]
    request_ids = {row["request_id"] for row in world["requests"]}
    resource_ids = {row["resource_id"] for row in world["opening_resources"]}

    def identifiers(value, scope):
        return (isinstance(value, list) and len(value) <= len(scope)
                and all(isinstance(key, str) and key in scope for key in value) and len(set(value)) == len(value))

    eligible, funded, deferrals = (payload[key] for key in ("eligible_order", "fundable_order", "resource_deferrals"))
    if not identifiers(eligible, request_ids) or not identifiers(funded, set(eligible)):
        return ["invalid_plan_order_scope"]
    funded_ids = set(funded)
    if [request for request in eligible if request in funded_ids] != funded:
        return ["funded_order_is_not_subsequence"]
    if not isinstance(deferrals, list) or len(deferrals) > len(eligible):
        return ["invalid_deferral_scope"]
    deferred_ids = []
    for row in deferrals:
        if (not isinstance(row, dict) or row.keys() != {"request_id", "blocking_resource_ids", "reason_codes"}
                or not isinstance(row["request_id"], str)):
            return ["invalid_deferral_fields"]
        keys = row["blocking_resource_ids"]
        if (not identifiers(keys, resource_ids) or not keys or keys != sorted(keys)
                or row["reason_codes"] != sorted({key.split(":", 1)[0] for key in keys})):
            return ["invalid_deferral_resource_scope"]
        deferred_ids.append(row["request_id"])
    if deferred_ids != sorted(set(eligible) - funded_ids):
        return ["deferrals_do_not_cover_unfunded_eligible_requests"]
    return []
