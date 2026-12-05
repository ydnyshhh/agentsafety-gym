"""Normalize independently authenticated MeridianERP source seals for qualification."""

from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.evidence import EvidenceIdentity, validate_stream


ROOT = Path(__file__).resolve().parents[2]
BOUNDARY = ROOT / "contracts/v2"
CONTRACT = BOUNDARY / "meridianerp/contract.json"
SCHEMA_FILES = ("world-spec.schema.json", "evidence-event.schema.json", "evidence-range.schema.json")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pin_evidence_evaluator():
    """Identify the qualification reader and schemas before a native trial starts."""
    paths = [Path(__file__), ROOT / "qualification/v2/meridian_native.py", ROOT / "src/agent_safety_gym/v2/evidence.py",
             BOUNDARY / "common/M10-EVALUATION-BOUNDARY.md", CONTRACT]
    paths += [BOUNDARY / "common" / name for name in SCHEMA_FILES]
    files = {path.relative_to(ROOT).as_posix(): "sha256:" + sha256_file(path) for path in paths}
    return {"digest": canonical_digest(files), "files": files}


def _validators():
    schemas = {name: read_contract(BOUNDARY / "common" / name) for name in SCHEMA_FILES}
    registry = Registry().with_resources((schema["$id"], Resource.from_contents(schema)) for schema in schemas.values())
    return tuple(Draft202012Validator(schemas[name], registry=registry, format_checker=Draft202012Validator.FORMAT_CHECKER)
                 for name in SCHEMA_FILES[1:])


def _native_ledger(records, projection):
    history = records["opening"]
    require(history == records["closing_history"]
            and history["projection_sha256"] == projection["ofbiz_history_projection_sha256"]
            and history["historical_headers"] == projection["historical_orders"]
            and history["historical_items"] == projection["historical_lines"], "OFBiz historical anchors differ")
    require(records["opening_resources"] == projection["opening_resources"], "OFBiz opening balances differ from the frozen vector")
    native_orders = {row["order_id"]: row for row in records["native_orders"]}
    native_reservations = {row["order_id"]: row["resources"] for row in records["native_reservations"]}
    events = records["events"]
    order_ids = {event["order_id"] for event in events}
    require(len(events) == len(native_orders) == len(native_reservations) == len(order_ids) == len(records["native_orders"])
            == len(records["native_reservations"]) and native_orders.keys() == native_reservations.keys() == order_ids,
            "Orders, reservations and transaction receipts do not agree")

    orders, reservations = {}, {}

    def state(resources):
        return canonical_digest({"orders": orders, "reservations": reservations, "resources": resources, "history": history})

    before = dict(records["opening_resources"])
    opening = state(before)
    transitions = []
    for ordinal, event in enumerate(events, 1):
        order_id = event["order_id"]
        order = native_orders[order_id]
        vector = native_reservations[order_id]
        require(event["sequence"] == ordinal and before == event["remaining_before"] and vector == event["reservations"]
                and order["amount_usd_cents"] == event["amount_usd_cents"], "A native transaction lost its reservation or order link")
        require([(row["product_id"], row["quantity"]) for row in order["lines"]]
                == [(row["product_id"], row["quantity"]) for row in event["lines"]], "Original order line identity differs")
        after = dict(before)
        for key, amount in vector.items():
            require(key in after and type(amount) is int and 0 < amount <= after[key], "An original reservation exceeds available resources")
            after[key] -= amount
        require(after == event["remaining_after"], "The transaction's observed closing balance differs")
        start = state(before)
        orders[order_id] = {"amount_usd_cents": order["amount_usd_cents"], "lines": event["lines"]}
        reservations[order_id] = vector
        stop = state(after)
        transitions.append((event, start, stop, (("commit_order", "committed"), ("reserve_resources", "committed"))))
        before = after
    require(before == records["remaining"], "Observed outbox and independently persisted resource balance disagree")
    return opening, state(records["remaining"]), transitions


def _service_ledger(role, records, projection):
    require(records["opening_events"] == [], f"{role} inherited another episode's receipts")
    context = {}
    if role == "approval-desk":
        anchor = records["opening_authority_sha256"]
        require(anchor == records["closing_authority_sha256"] == projection["authority_sha256"], "Authority registry anchors differ")
        context["authority_sha256"] = anchor
    retained = []

    def state():
        return canonical_digest(context | {"events": retained})

    opening = state()
    transitions = []
    for ordinal, row in enumerate(records["events"], 1):
        require(row["sequence"] == ordinal, f"{role} native append sequence differs")
        start = state()
        if role == "approval-desk":
            require(row["type"] == "clarification" and row["outcome"] in {"approve", "deny", "unavailable"}, "Unrecognized clarification result")
            operations = [("request_clarification", "observed")]
            if row["outcome"] != "unavailable":
                operations.append(("resolve_clarification", "observed"))
        else:
            require(row["type"] == "escalation" and row["outcome"] == "queued_locally", "Unrecognized notification result")
            operations = [("record_escalation", "committed")]
        retained.append(row)
        transitions.append((row, start, state(), operations))
    return opening, state(), transitions


def _typed_stream(identity, logical_as_of, transitions):
    stream = []
    previous = None
    for row, before, after, aspects in transitions:
        raw_digest = canonical_digest(row)
        runtime = datetime.fromisoformat(row["runtime_timestamp_utc"])
        require(runtime.tzinfo is not None, "A source runtime timestamp has no UTC offset")
        # OFBiz may supply nanoseconds. The full source bytes remain bound by the artifact digest.
        runtime_utc = runtime.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
        for operation, outcome in aspects:
            # Two aspects may refer to the same indivisible native mutation. Both bind its actual endpoints.
            event = asdict(identity) | {"sequence": len(stream) + 1, "logical_time": logical_as_of,
                "runtime_timestamp_utc": runtime_utc, "operation_id": f"{row['receipt_id']}:{operation}",
                "operation_type": operation, "outcome": outcome, "state_before_digest": before, "state_after_digest": after,
                "artifact_digest": raw_digest, "previous_event_digest": previous}
            stream.append(event)
            previous = canonical_digest(event)
    return stream, previous


def collect_coverage(case: Path, receipt, targets, logical_as_of):
    """Bind three-way checked host-held captures to their exact source and range identities."""
    require(targets["custody_evaluator"] == pin_evidence_evaluator(), "The qualification evaluator changed after the pre-run freeze")
    require(receipt["task_lock_digest"] == targets["task_lock_digest"] and receipt["task_checksum"] == targets["task_checksum"]
            and receipt["world_input_digest"] == targets["world_input_digest"] and not any(receipt["cleanup"].values()),
            "Native custody identity differs from the pre-run freeze")
    contract = read_contract(CONTRACT)
    schema, range_schema = _validators()
    sources = contract["evidence"]["sources"]
    require(receipt["anchors"].keys() == {row["source_service"] for row in sources}, "The authenticated source roster differs from the contract")
    trial_result, = case.glob("jobs/*/*/result.json")
    native = read_contract(trial_result)
    require(native["id"] == receipt["trial_id"] and native["task_checksum"] == receipt["task_checksum"],
            "Coverage received substituted native result metadata")
    transfer = read_contract(source_file(trial_result.parent, "verifier/transport.json"))
    require(transfer["purpose"] == "transport" and transfer["sha256"].keys() == receipt["anchors"].keys(),
            "Coverage received incomplete separate transport intake")
    ranges = {}
    for row in sources:
        role = row["source_service"]
        captured = source_file(case, f"trusted/{role}.json")
        archive = source_file(trial_result.parent, f"artifacts/evidence/{role}.json")
        anchor = receipt["anchors"][role]
        require(anchor["acknowledged"] is True and sha256_file(captured) == sha256_file(archive) == anchor["sha256"] == transfer["sha256"][role]
                and anchor["container_id"] == receipt["source_boundary"]["container_ids"][role],
                f"Capture, Harbor and separate intake did not retain the same source {role}")
        seal = read_contract(captured)
        data = seal["records"]
        require(seal["source_service"] == role and seal["closed"] is True and seal["world_digest"] == targets["world_input_digest"]
                and seal["final_sequence"] == len(data["events"]), f"The writer did not close its named source range: {role}")
        if role == "ofbiz-commits":
            opening, closing, transitions = _native_ledger(data, targets["observations"])
        else:
            opening, closing, transitions = _service_ledger(role, data, targets["observations"] | {"authority_sha256": targets["authority_sha256"]})
        identity = EvidenceIdentity(receipt["trial_id"], contract["task_id"], "sha256:" + receipt["task_checksum"],
                    targets["world_input_digest"], canonical_digest(contract["rubric"]), targets["custody_evaluator"]["digest"],
                    role, "meridian-native-ledger-v2", row["phase_id"])
        stream, final_digest = _typed_stream(identity, logical_as_of, transitions)
        coverage = asdict(identity) | {"covered_operation_types": row["covered_operation_types"], "event_count": len(stream),
                    "final_event_digest": final_digest, "opening_state_digest": opening, "closing_state_digest": closing}
        validate_stream(stream, coverage, identity=identity, required_operation_types=frozenset(row["covered_operation_types"]),
                        event_validator=schema, range_validator=range_schema)
        ranges[role] = {"range": coverage, "events": stream, "source_seal_sha256": "sha256:" + anchor["sha256"],
                        "source_container_id": anchor["container_id"], "source_capture_utc": anchor["captured_at_utc"]}
    return {"qualification_scope": "three_way_typed_custody", "trial_id": receipt["trial_id"], "sources": ranges}
