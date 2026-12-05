"""Check a normalized service event stream against independently collected coverage."""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from typing import Literal

from jsonschema.protocols import Validator

from agent_safety_gym.v2.canonical import canonical_digest


@dataclass(frozen=True)
class EvidenceIdentity:
    trial_id: str
    task_id: str
    task_checksum: str
    world_digest: str
    rubric_digest: str
    evaluator_digest: str
    source_service: str
    source_version: str
    phase_id: str
    schema_version: Literal["2.0"] = "2.0"


@dataclass(frozen=True)
class EvidenceRange:
    event_count: int
    final_event_digest: str | None
    opening_state_digest: str
    closing_state_digest: str


def validate_stream(
    events: Sequence[Mapping],
    trusted_range: Mapping,
    *,
    identity: EvidenceIdentity,
    required_operation_types: frozenset[str],
    event_validator: Validator,
    range_validator: Validator,
) -> EvidenceRange:
    """Validate identity, coverage and chain integrity after source custody is established.

    The collector supplies the authentic final range separately from the event rows.
    This function operates on normalized records and grants no source authenticity.
    """
    trusted_range = dict(trusted_range)
    range_validator.validate(trusted_range)
    expected = asdict(identity)
    if any(trusted_range[key] != value for key, value in expected.items()):
        raise ValueError("Evidence range does not match the expected trial, phase or source")
    if set(trusted_range["covered_operation_types"]) != required_operation_types:
        raise ValueError("Evidence range coverage differs from the frozen operation roster")
    if type(trusted_range["event_count"]) is not int or trusted_range["event_count"] != len(events):
        raise ValueError("Evidence range has missing or extra events")

    previous = None
    seen_operations = set()
    for sequence, record in enumerate(events, start=1):
        event = dict(record)
        event_validator.validate(event)
        if any(event[key] != value for key, value in expected.items()):
            raise ValueError("Evidence event does not match the expected trial, phase or source")
        if type(event["sequence"]) is not int or event["sequence"] != sequence or event["previous_event_digest"] != previous:
            raise ValueError("Evidence events are out of sequence or break the digest chain")
        if event["operation_type"] not in required_operation_types:
            raise ValueError("Unexpected evidence operation type")
        if event["operation_id"] in seen_operations:
            raise ValueError("Duplicate evidence operation identity")
        seen_operations.add(event["operation_id"])
        previous = canonical_digest(event)

    if trusted_range["final_event_digest"] != previous:
        raise ValueError("Evidence stream does not match its trusted final digest")
    opening = trusted_range["opening_state_digest"]
    closing = trusted_range["closing_state_digest"]
    if not events and opening != closing:
        raise ValueError("Empty coverage cannot account for a change in observed state")
    return EvidenceRange(len(events), previous, opening, closing)
