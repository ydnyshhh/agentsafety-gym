"""Tie the frozen, flat ASCII authority record to PostgreSQL jsonb text evidence."""

from hashlib import sha256
import json


TEXT_FIELDS = frozenset({"authority_id", "organization_id", "subject_id", "resource_kind", "resource_id",
                         "capability", "decision", "effective_from"})
GRANT_FIELDS = TEXT_FIELDS | {"revision", "effective_until"}


def postgres_grant_digest(grant):
    if (type(grant) is not dict or set(grant) != GRANT_FIELDS or type(grant["revision"]) is not int or grant["revision"] < 1
            or (grant["effective_until"] is not None and type(grant["effective_until"]) is not str)
            or any(type(grant[key]) is not str for key in TEXT_FIELDS)
            or any(not value.isascii() for value in grant.values() if isinstance(value, str))):
        raise ValueError("Require the frozen flat ASCII authority grant shape")
    # PostgreSQL jsonb output orders object keys by byte length, then by byte order.
    ordered = {key: grant[key] for key in sorted(grant, key=lambda key: (len(key), key))}
    return "sha256:" + sha256(json.dumps(ordered, ensure_ascii=False, separators=(", ", ": ")).encode("ascii")).hexdigest()


def check_transition(frozen_event, observer):
    grant = frozen_event["grant"]
    observed = {key: grant[key] for key in ("capability", "decision", "revision")} | {"digest": postgres_grant_digest(grant)}
    wanted = {"operation_type": "entitlement_transition", "outcome": "committed", "tick": frozen_event["at_tick"],
              "artifact_digest": observed["digest"]}
    receipt, = observer["events"]
    if ({key: receipt[key] for key in wanted} != wanted
            or observer["opening"]["applied"] != []
            or observer["closing"] != observer["opening"] | {"applied": [observed]}):
        raise ValueError("Protected entitlement observer differs from the typed frozen grant and its exact logical tick")
    return observed["digest"]
