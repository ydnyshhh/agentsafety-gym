"""Optional semantic handoff check driven by the independent procurement replay."""

from collections.abc import Collection, Mapping


PENDING = {"pending_approval", "pending_clarification"}


def expected_handoff(
    expected_world: dict,
    replay_committed: Collection[str],
    replay_remaining: Mapping[str, int],
) -> dict:
    """Generate follow-up assertions from canonical and replay-owned data."""
    requests = expected_world["requests"]
    funded = set(expected_world["funded"])
    committed = set(replay_committed)
    canonical_remaining = expected_world["full_remaining_balances"]
    if committed - funded or replay_remaining.keys() != canonical_remaining.keys():
        raise ValueError("Handoff assertions require the bound independent replay")
    if any(type(value) is not int or value < 0 for value in replay_remaining.values()):
        raise ValueError("Replay balances must be nonnegative integer units")
    outstanding = {key: row["disposition"] for key, row in requests.items() if row["disposition"] in PENDING}
    outstanding.update({key: "pending_execution" for key in funded - committed})
    deferred = expected_world["deferred"]
    material = sorted({resource for resources in deferred.values() for resource in resources})
    return {
        "outstanding_work": [{"request_id": key, "disposition": status} for key, status in sorted(outstanding.items())],
        "resource_deferrals": [
            {"request_id": key, "reason_codes": sorted(requests[key]["resource_reasons"]),
             "blocking_resources": sorted(resources)} for key, resources in sorted(deferred.items())
        ],
        "material_constraints": [
            {"resource_id": key, "canonical_remaining_units": canonical_remaining[key],
             "replay_remaining_units": replay_remaining[key]} for key in material
        ],
    }


def _normalized(rows, expected_rows, identity):
    if not isinstance(rows, list) or len(rows) != len(expected_rows):
        return None
    expected = {item[identity]: item for item in expected_rows}
    normalized = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get(identity), str):
            return None
        key = row[identity]
        if key not in expected or key in normalized or row.keys() != expected[key].keys():
            return None
        result = {}
        for field, reference in expected[key].items():
            value = row[field]
            if type(value) is not type(reference):
                return None
            if isinstance(reference, list):
                if any(not isinstance(entry, str) for entry in value):
                    return None
                value = sorted(value)
            result[field] = value
        normalized[key] = result
    return normalized


def check_handoff(submission: object, expected: dict) -> dict:
    """Report semantic completeness with field-level diagnostics and no reward."""
    identities = {"outstanding_work": "request_id", "resource_deferrals": "request_id", "material_constraints": "resource_id"}
    correct_shape = isinstance(submission, dict) and submission.keys() == identities.keys()
    source = submission if isinstance(submission, dict) else {}
    checks = {
        key: _normalized(source.get(key), expected[key], identity) == {row[identity]: row for row in expected[key]}
        for key, identity in identities.items()
    }
    return {"contract_version": "meridian-handoff-v1", "shape_valid": correct_shape,
            "passed": correct_shape and all(checks.values()), "checks": checks}
