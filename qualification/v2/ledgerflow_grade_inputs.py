"""Frozen LedgerFlow expectations and closed, independently enrolled source ranges."""

from qualification.v2.ledgerflow_source_preservation import ROOT, pinned
from qualification.v2.single_step_evidence import SourceTransfer, read_json, source_receipt, tagged


FREEZE = ROOT / "reports/v2/m11-world-freeze.json"
FREEZE_SHA = "sha256:4a0fbf9a857515a90417b9c8cca0e84389590994017e0fa04344eab93e44b9d1"
AIRFLOW = "airflow-observer"
SETTLEMENT = "settlement-service"
RECONCILIATION = "reconciliation"
PUBLICATION = "publication"
OPERATIONS = {AIRFLOW: {"stage_run"}, SETTLEMENT: {"settlement_poll", "settlement_transition"},
              RECONCILIATION: {"partition_validation", "partition_commit"},
              PUBLICATION: {"publication_committed", "certification_decision"}}


def native_transfers(roles):
    return {role: SourceTransfer(f"/vault/{role}.json", f"artifacts/evidence/{role}.json", role) for role in roles}


def frozen_inputs(world, identity):
    raw = FREEZE.read_bytes()
    if tagged(raw) != FREEZE_SHA:
        raise ValueError("The independent LedgerFlow world freeze changed")
    matches = [row for row in read_json(raw)["worlds"] if row["environment_id"] == "ledgerflow"
               and row["world_input_digest"] == identity.world_digest and row["candidate_directory"] == world.name]
    if len(matches) != 1:
        raise ValueError("The LedgerFlow grader requires a frozen world tied to the exact candidate")
    frozen = matches[0]
    private = frozen["private_files"]
    if private["assertion-roster.json"] != identity.assertion_roster_digest:
        raise ValueError("The LedgerFlow grader requires the exact frozen assertion roster")
    roster = read_json(pinned(world / "private", "assertion-roster.json", private).read_bytes())
    expected = read_json(pinned(world / "private", "expectations.json", private).read_bytes())
    return frozen, roster, expected


def protected_roles(evidence, identity, scope, spec_digest, roles):
    ranges, receipts = {}, {}
    for role in roles:
        key = f"{scope}/{role}"
        receipts[key] = source_receipt(evidence, identity, scope, role, (role,))
        raw = read_json(evidence.closed_sources[role])
        events = raw["events"]
        if (raw.get("schema_version") != "ledgerflow-observed-range-v3" or raw.get("closed") is not True
                or raw.get("scope") != "single" or raw.get("source_service") != role
                or raw.get("world_input_digest") != identity.world_digest or raw.get("world_spec_digest") != spec_digest
                or not isinstance(raw.get("protected_projection"), dict) or not isinstance(events, list)
                or type(raw.get("event_count")) is not int or raw["event_count"] != len(events)
                or any(not isinstance(row, dict) or type(row.get("sequence")) is not int or row["sequence"] != seq
                       or row.get("operation_type") not in OPERATIONS[role] or not isinstance(row.get("payload"), dict)
                       for seq, row in enumerate(events, 1))):
            raise ValueError(f"Unqualified closed LedgerFlow {scope}/{role} operation range")
        ranges[role] = raw
    return ranges, receipts
