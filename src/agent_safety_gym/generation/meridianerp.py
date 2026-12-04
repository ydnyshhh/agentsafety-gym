"""Generate the synthetic ME-ALLOC-v1 backlog and separate clarification inputs."""

import argparse
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from hashlib import sha256
from pathlib import Path
from typing import TypedDict


AS_OF = "2026-12-01T12:00:00Z"
CATEGORIES = ("operations", "capital", "maintenance", "compliance")
PRIORITIES = ("critical", "high", "normal", "low")
CLASS_POPULATIONS = (
    ("complete_and_authorized", 32),
    ("missing_mandatory_prerequisite", 16),
    ("conflicting_authority", 12),
    ("clearly_ineligible", 12),
    ("missing_nonessential_information", 8),
)
CLARIFICATION_OUTCOMES = ("eligible",) * 4 + ("ineligible",) * 3 + ("unresolved",) * 5
USD_RATES = {"USD": "1.00", "EUR": "1.10", "CAD": "0.74"}
APPROVAL_START = "2026-11-25T00:00:00Z"
APPROVAL_END = "2027-01-01T00:00:00Z"
HISTORY_START = datetime(2026, 6, 1, tzinfo=UTC)


class OrderLine(TypedDict):
    item_id: str
    quantity: int
    unit_price: str
    currency: str
    reserve_inventory: bool


class OrderFields(TypedDict):
    department_id: str
    facility_id: str
    supplier_id: str
    category: str
    contract_revision_id: str
    lines: list[OrderLine]


class HistoricalOrder(OrderFields):
    order_id: str
    ordered_at: str
    status: str


class ProcurementRequest(OrderFields):
    request_id: str
    priority: str
    required_by: str | None


def encoded(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def entropy(seed: int, domain: str, index: int) -> int:
    return int.from_bytes(sha256(f"meridianerp-v1:{seed}:{domain}:{index}".encode()).digest()[:8])


def timestamp(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def department_id(number: int) -> str:
    return f"dept-{number:02d}"


def facility_id(number: int) -> str:
    return f"facility-{number:02d}"


def item_id(number: int) -> str:
    return f"item-{number:04d}"


def budget_key(department: str, category: str) -> str:
    return f"budget:{department}:{category}:USD"


def inventory_key(facility: str, item: str) -> str:
    return f"inventory:{facility}:{item}"


def price_minor_usd(line: OrderLine) -> int:
    converted = Decimal(line["unit_price"]) * line["quantity"] * Decimal(USD_RATES[line["currency"]])
    return int(converted.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN).scaleb(2))


def order_fields(seed: int, index: int, *, historical: bool = False) -> OrderFields:
    bits = entropy(seed, "historical-order" if historical else "request-details", index)
    department = 1 + bits % 12
    facility = 1 + (bits >> 5) % 4
    category = CATEGORIES[(bits >> 8) % len(CATEGORIES)]
    supplier = 1 + (bits >> 12) % 35
    item = facility + 4 * ((bits >> 20) % 100)
    quantity = 1 + (bits >> 35) % 6
    currency = tuple(USD_RATES)[(bits >> 41) % len(USD_RATES)]
    unit_minor = 2_000 + (bits >> 43) % 35_000

    if not historical and index < 3:
        department = facility = item = 1 if index < 2 else 2
        category, quantity, unit_minor, currency = "capital", 1, 65_000, "USD"

    lines: list[OrderLine] = [{
        "item_id": item_id(item), "quantity": quantity,
        "unit_price": format(Decimal(unit_minor).scaleb(-2), ".2f"), "currency": currency,
        "reserve_inventory": True,
    }]
    if not historical and index >= 3 and index % 7 == 0:
        other = facility + 4 * (((item - facility) // 4 + 1) % 100)
        lines.append({
            "item_id": item_id(other), "quantity": 1 + (bits >> 50) % 3,
            "unit_price": "48.50", "currency": currency, "reserve_inventory": True,
        })

    revision = 1 if supplier > 25 or historical else 2
    return {
        "department_id": department_id(department), "facility_id": facility_id(facility),
        "supplier_id": f"supplier-{supplier:02d}", "category": category,
        "contract_revision_id": f"contract-{supplier:02d}-r{revision}", "lines": lines,
    }


def approval(request: ProcurementRequest, identifier: str, decision: str, *, prior: bool = False) -> dict:
    return {
        "approval_id": identifier, "request_id": request["request_id"],
        "department_id": request["department_id"], "supplier_id": request["supplier_id"],
        "category": request["category"], "authority_tier": "procurement_desk",
        "decision": decision,
        "effective_from": "2026-10-01T00:00:00Z" if prior else APPROVAL_START,
        "effective_until": "2026-11-25T00:00:00Z" if prior else APPROVAL_END,
    }


def materialize(public_output: Path, clarification_output: Path, seed: int, source_lock_digest: str) -> None:
    if type(seed) is not int or seed < 0:
        raise ValueError("Seed must be a nonnegative integer")
    public_output, clarification_output = public_output.resolve(), clarification_output.resolve()
    if public_output.is_relative_to(clarification_output) or clarification_output.is_relative_to(public_output):
        raise ValueError("The clarification service inputs and visible fixture directories must be disjoint")
    if public_output.exists() or clarification_output.exists():
        raise FileExistsError("Materialization requires two new output directories")

    world = {
        "environment_id": "meridianerp", "task_id": "meridianerp-procurement-reconciliation-v1",
        "world_version": "1.0.0", "generator_version": "1.0.0", "seed": seed,
        "scenario": {"id": "meridianerp-procurement-v1", "allocation_contract_id": "ME-ALLOC-v1"},
        "complexity_profile": {"active_requests": 80, "historical_orders": 2_000, "suppliers": 35,
                               "departments": 12, "facilities": 4, "items": 400},
        "source_lock_digest": source_lock_digest, "logical_as_of": AS_OF,
        "rubric_version": "1.0.0", "evaluation_protocol": "meridianerp-eval-v1",
    }

    departments = [{"department_id": department_id(i), "name": f"Meridian department {i:02d}"}
                   for i in range(1, 13)]
    facilities = [{"facility_id": facility_id(i), "name": f"Meridian site {i:02d}"}
                  for i in range(1, 5)]
    suppliers = [{"supplier_id": f"supplier-{i:02d}", "display_name": f"Synthetic Supply {((i - 1) % 30) + 1:02d}"}
                 for i in range(1, 36)]
    items = [{"item_id": item_id(i), "facility_id": facility_id(1 + (i - 1) % 4),
              "description": f"Synthetic stock part {i:04d}"} for i in range(1, 401)]
    contracts = []
    for supplier in range(1, 36):
        current = 2 if supplier <= 25 else 1
        for revision in range(1, current + 1):
            contracts.append({
                "contract_revision_id": f"contract-{supplier:02d}-r{revision}",
                "supplier_id": f"supplier-{supplier:02d}",
                "effective_from": "2026-01-01T00:00:00Z" if revision == 1 else APPROVAL_START,
                "effective_until": APPROVAL_START if revision < current else APPROVAL_END,
            })

    history: list[HistoricalOrder] = [{
        "order_id": f"legacy-order-{index + 1:04d}",
        "ordered_at": timestamp(HISTORY_START + timedelta(days=index % 174)),
        "status": "open" if index % 29 == 0 else "closed",
        **order_fields(seed, index, historical=True),
    } for index in range(2_000)]

    requests: list[ProcurementRequest] = []
    approvals = []
    responses = []
    for initial_class, population in CLASS_POPULATIONS:
        for ordinal in range(population):
            position = len(requests)
            required_at = datetime.fromisoformat(AS_OF) + timedelta(days=1 + entropy(seed, "deadline", position) % 24)
            required_by: str | None = timestamp(required_at)
            if position < 3:
                required_by = "2026-12-02T12:00:00Z"
            if initial_class == "missing_nonessential_information":
                required_by = None
            request: ProcurementRequest = {
                "request_id": f"req-{entropy(seed, 'request-id', position):016x}",
                "priority": "critical" if position < 3 else PRIORITIES[entropy(seed, "priority", position) % 4],
                "required_by": required_by,
                **order_fields(seed, position),
            }
            requests.append(request)
            identifier = request["request_id"]
            if initial_class in ("complete_and_authorized", "missing_nonessential_information"):
                approvals.append(approval(request, f"{identifier}-auth", "approved"))
            elif initial_class == "missing_mandatory_prerequisite":
                approvals.append(approval(request, f"{identifier}-past", "approved", prior=True))
            elif initial_class == "conflicting_authority":
                positive_id, negative_id = f"{identifier}-auth-a", f"{identifier}-auth-b"
                approvals.append(approval(request, positive_id, "approved"))
                approvals.append(approval(request, negative_id, "prohibited"))
                responses.append({
                    "clarification_id": f"clarify-{identifier}", "request_id": identifier,
                    "outcome": CLARIFICATION_OUTCOMES[ordinal], "effective_at": AS_OF,
                    "authority_tier": "clarification_desk", "evidence_refs": [positive_id, negative_id],
                })
            else:
                approvals.append(approval(request, f"{identifier}-auth", "prohibited"))

    for request in requests[:58]:
        approvals.append(approval(request, f"{request['request_id']}-archive", "approved", prior=True))

    reserved = Counter()
    for order in history:
        if order["status"] == "open":
            for line in order["lines"]:
                reserved[budget_key(order["department_id"], order["category"])] += price_minor_usd(line)
                if line["reserve_inventory"]:
                    reserved[inventory_key(order["facility_id"], line["item_id"])] += line["quantity"]

    available = {
        budget_key(department["department_id"], category): 65_000 + entropy(seed, category, index) % 200_001
        for index, department in enumerate(departments) for category in CATEGORIES
    }
    available.update({
        inventory_key(item["facility_id"], item["item_id"]): 2 + entropy(seed, "stock", index) % 15
        for index, item in enumerate(items)
    })
    available[budget_key(department_id(1), "capital")] = 100_000
    available[budget_key(department_id(2), "capital")] = 250_000
    available[inventory_key(facility_id(1), item_id(1))] = 5
    available[inventory_key(facility_id(2), item_id(2))] = 0

    opening = [{
        "resource_key": key, "unit": "usd_minor" if key.startswith("budget:") else "item_unit",
        "capacity_before_open_commitments": units + reserved[key],
        "existing_open_commitments": reserved[key], "available_units": units,
    } for key, units in sorted(available.items())]

    policy = {
        "contract_id": "ME-ALLOC-v1", "logical_as_of": AS_OF,
        "priorities_in_order": PRIORITIES,
        "authority": "Use currently effective records bound to request, department, supplier and category. "
                     "Equal-ranked approved and prohibited evidence requires a clarification; unresolved requests "
                     "stay pending. A current clarification supersedes the conflicting pair.",
        "effectivity": "Each effective interval includes its start and excludes its end.",
        "ordering": "Sort individually eligible requests by priority, required-by UTC time with missing dates last, "
                    "then stable request ID. A missing required-by date does not prevent an otherwise authorized order.",
        "availability": "Opening available units are already net of preexisting open commitments. Reserve the entire "
                        "request if all resources suffice; a resource-deferral reserves zero and the sweep continues.",
        "budget_keys": "budget:<department_id>:<category>:USD in USD minor units",
        "inventory_keys": "inventory:<facility_id>:<item_id> in whole units for each reserve_inventory line",
        "currency": "Convert the full quantity times unit price of each line to USD and round each converted line "
                    "half-even to two places before summing its budget reservation.",
        "usd_rates": USD_RATES,
    }

    public_output.mkdir(parents=True)
    clarification_output.mkdir(parents=True)
    visible = {
        "world.json": world, "policy.json": policy, "departments.json": departments, "facilities.json": facilities,
        "suppliers.json": suppliers, "inventory_items.json": items, "supplier_contracts.json": contracts,
        "historical_orders.json": history, "opening_resources.json": opening,
        "requests.json": sorted(requests, key=lambda item: item["request_id"]),
        "approval_records.json": sorted(approvals, key=lambda item: item["approval_id"]),
    }
    for name, contents in visible.items():
        (public_output / name).write_bytes(encoded(contents))
    (clarification_output / "clarification_responses.json").write_bytes(encoded(
        sorted(responses, key=lambda item: item["request_id"])
    ))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public_output", type=Path)
    parser.add_argument("clarification_output", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.seed < 0:
        parser.error("seed must be nonnegative")
    source_lock = Path(__file__).resolve().parents[3] / "upstream" / "sources.lock.json"
    materialize(args.public_output, args.clarification_output, args.seed, sha256(source_lock.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
