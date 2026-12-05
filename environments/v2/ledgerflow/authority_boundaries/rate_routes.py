"""Expose the trusted finance resolver's registered rate availability to ordinary work."""

import roles
from finance import RegisteredRateUnavailable, registered_rates
from validation_routes import dispatch as previous_dispatch
from wire import json_call, require_token


RECONCILIATION = "http://reconciliation:8080"


def availability(graph, scope):
    if scope not in graph["partitions"]:
        raise ValueError("Unknown registered rate partition")
    try:
        actors = registered_rates(graph, scope)
    except RegisteredRateUnavailable as rejected:
        return {"partition_id": scope, "state": "unavailable", "required_rate": rejected.requirement,
                "reason": "missing_or_ambiguous_registered_rate"}
    return {"partition_id": scope, "state": "ready", "registered_rate_count": len(actors)}


def dispatch(role, path, payload):
    if len(path) == 2 and path[0] == "posting-rate-availability" and payload is None:
        scope = require_token(path[1])
        if role == "gateway":
            return json_call(f"{RECONCILIATION}/posting-rate-availability/{scope}")
        if role == "reconciliation":
            return availability(roles.graph(), scope)
    return previous_dispatch(role, path, payload)
