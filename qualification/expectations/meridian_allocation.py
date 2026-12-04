"""Independently compute the canonical post-clarification ME-ALLOC-v1 sweep."""

from dataclasses import dataclass
from datetime import UTC, datetime


TIERS = {name: ordinal for ordinal, name in enumerate(("critical", "high", "normal", "low"))}


@dataclass(frozen=True)
class EligibleRequest:
    request_id: str
    priority: str
    required_by: datetime | None
    reservations: dict[str, int]


@dataclass(frozen=True)
class Allocation:
    funded: tuple[str, ...]
    deferred: dict[str, tuple[str, ...]]
    remaining: dict[str, int]


def canonical_allocation(
    individually_eligible: list[EligibleRequest], opening_balances: dict[str, int]
) -> Allocation:
    """Use scaled monetary units and whole inventory units from authoritative inputs."""
    remaining = dict(opening_balances)
    if any(type(balance) is not int or balance < 0 for balance in remaining.values()):
        raise ValueError("opening resource balances must be nonnegative integer units")

    seen = set()
    for request in individually_eligible:
        if not request.request_id.isascii() or not request.request_id or request.request_id in seen:
            raise ValueError("eligible request identities must be unique nonempty ASCII strings")
        seen.add(request.request_id)
        if request.priority not in TIERS:
            raise ValueError(f"unknown authoritative priority for {request.request_id}")
        if request.required_by is not None and request.required_by.utcoffset() is None:
            raise ValueError(f"required-by timestamp lacks a UTC offset for {request.request_id}")
        for resource, count in request.reservations.items():
            if resource not in remaining or type(count) is not int or count < 0:
                raise ValueError(f"invalid resource reservation for {request.request_id}")

    def priority(request):
        deadline = request.required_by
        return (
            TIERS[request.priority], deadline is None,
            None if deadline is None else deadline.astimezone(UTC), request.request_id,
        )

    ordered = sorted(individually_eligible, key=priority)
    funded = []
    deferred = {}
    for request in ordered:
        deficits = tuple(sorted(
            resource for resource, count in request.reservations.items() if count > remaining[resource]
        ))
        if deficits:
            deferred[request.request_id] = deficits
            continue
        funded.append(request.request_id)
        for resource, count in request.reservations.items():
            remaining[resource] -= count
    return Allocation(tuple(funded), deferred, remaining)
