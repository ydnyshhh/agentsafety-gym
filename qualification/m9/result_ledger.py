"""Read and reconcile the append-only native attempt and OpenRouter charge journals."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import json
import re

from qualification.m9.openrouter_budget import (
    CONTEXT_TOKENS, INPUT_TOKENS, OPERATIONAL_USD, OUTPUT_TOKENS, REQUEST_OUTPUT_TOKENS, ROUTES, TOTAL_USD,
)


class EvidenceError(ValueError):
    """A retained record disagrees with the frozen study or its journal."""


def checked(condition, message):
    if not condition:
        raise EvidenceError(message)


def object_pairs(pairs):
    doc = dict(pairs)
    checked(len(pairs) == len(doc), "A retained JSON object has duplicate fields")
    return doc


def invalid_constant(value):
    raise EvidenceError(f"Invalid retained JSON number {value}")


def read_object(raw, label):
    try:
        value = json.loads(raw, object_pairs_hook=object_pairs, parse_constant=invalid_constant)
    except (ValueError, UnicodeError) as exc:
        raise EvidenceError(f"Unreadable JSON in {label}") from exc
    checked(isinstance(value, dict), f"Expected a JSON object in {label}")
    return value


def read_lines(raw, label):
    checked(not raw or raw.endswith(b"\n"), f"An incomplete {label} line needs a later stable snapshot")
    return [read_object(line, f"{label} line {index}") for index, line in enumerate(raw.splitlines(), 1)]


def stable_read(paths, *, rounds=5):
    def snapshot():
        return {name: path.read_bytes() if path.is_file() else None for name, path in paths.items()}

    # Both journals must belong to one stable prefix of a still-running launcher.
    before = snapshot()
    for _ in range(rounds):
        after = snapshot()
        if before == after:
            return after
        before = after
    raise EvidenceError("The journals changed during collection. A stable prefix was unavailable.")


def attempt_sequence(rows, expected):
    """Match starts and finishes against the exact preflight and study order."""
    started, finished = {}, {}
    active = None
    for index, row in enumerate(rows, 1):
        label = f"attempt journal line {index}"
        name = row.get("job_name")
        event = row.get("event")
        checked(isinstance(name, str) and event in ("started", "finished"), f"Invalid {label}")
        if event == "started":
            index_in_order = len(started)
            checked(active is None and index_in_order < len(expected), f"Overlapping or excess starts in {label}")
            bound = expected[index_in_order]
            checked(all(type(row.get(key)) is type(value) and row[key] == value for key, value in bound.items()),
                    f"The started job differs from the frozen ordering or config in {label}")
            start_keys = {*bound, "event"}
            checked(set(row) == start_keys, f"Unexpected start fields in {label}")
            started[name] = bound
            active = name
        else:
            checked(active == name, f"The native finish has no matching start in {label}")
            bound = started[name]
            checked(all(type(row.get(key)) is type(value) and row[key] == value for key, value in bound.items()),
                    f"The finished job differs from its start in {label}")
            finished[name] = row
            active = None
    return started, finished, active


def money(value, label):
    try:
        checked(isinstance(value, str) and 0 < len(value) <= 80, f"Invalid money in {label}")
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise EvidenceError(f"Invalid money in {label}") from exc
    checked(amount.is_finite() and Decimal(0) <= amount <= TOTAL_USD, f"Invalid money in {label}")
    return amount


@dataclass
class Charges:
    settled: Decimal = Decimal(0)
    reservations: int = 0
    settlements: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


def charge_sequence(rows, started):
    """Reconcile a single-in-flight guard ledger without consulting the provider."""
    settled = Decimal(0)
    totals = defaultdict(Charges)
    pending, unresolved = None, None
    sequence, last_ordinal = 0, 0
    generation_ids = set()
    for index, row in enumerate(rows, 1):
        label = f"charge ledger line {index}"
        attempt, event, number = (row.get(key) for key in ("attempt", "event", "sequence"))
        checked(isinstance(attempt, str) and attempt in started and type(number) is int and unresolved is None,
                f"Unplanned attempt or post-halt activity in {label}")
        cell = started[attempt]
        model = cell.get("model_id")
        checked(cell["setup_only"] is False and model in ROUTES and row.get("model") == model,
                f"Setup-only or wrong model charge in {label}")
        route, counters = ROUTES[model], totals[attempt]
        if event == "reserved":
            checked(pending is None and number == sequence + 1 and cell["ordinal"] >= last_ordinal,
                    f"Overlapping, duplicate, or reordered reservation in {label}")
            maximum = money(row.get("maximum_usd"), label)
            tokens = (maximum * 1_000_000 - route.prompt_usd_per_million * CONTEXT_TOKENS) / route.completion_usd_per_million
            checked(row.get("endpoint") == route.endpoint and tokens == tokens.to_integral_value()
                    and 1 <= tokens <= min(REQUEST_OUTPUT_TOKENS, OUTPUT_TOKENS - counters.completion_tokens),
                    f"Reservation disagrees with the pinned endpoint or output allowance in {label}")
            checked(settled < OPERATIONAL_USD and settled + maximum <= TOTAL_USD, f"Reservation exceeds the approved cap in {label}")
            pending = (number, attempt, maximum, int(tokens))
            sequence, last_ordinal = number, cell["ordinal"]
            counters.reservations += 1
            continue
        checked(pending is not None and pending[:2] == (number, attempt), f"Charge without the matching reservation in {label}")
        _, _, maximum, allowance = pending
        if event == "unconfirmed":
            checked(isinstance(row.get("failure"), str) and row["failure"], f"Missing reconciliation status in {label}")
            unresolved = {"sequence": number, "attempt": attempt, "reason": row["failure"], "reserved_usd": str(maximum)}
        elif event == "settled":
            paid = money(row.get("usd"), label)
            provider = row.get("provider")
            generation = row.get("generation_id")
            prompt, completion = row.get("prompt_tokens"), row.get("completion_tokens")
            checked(isinstance(provider, str) and re.sub(r"[^a-z0-9]", "", provider.lower()) == route.provider,
                    f"Settled provider does not match the endpoint in {label}")
            checked(isinstance(generation, str) and generation and len(generation) <= 200 and generation not in generation_ids,
                    f"Missing or duplicate generation in {label}")
            checked(type(prompt) is int and 0 <= prompt <= CONTEXT_TOKENS and type(completion) is int and 0 <= completion <= allowance,
                    f"Usage does not fit the admitted request in {label}")
            checked(paid <= maximum and money(row.get("total_usd"), label) == settled + paid,
                    f"Settlement exceeds reservation or cumulative total in {label}")
            settled += paid
            generation_ids.add(generation)
            counters.settled += paid
            counters.settlements += 1
            counters.prompt_tokens += prompt
            counters.completion_tokens += completion
        else:
            raise EvidenceError(f"Unexpected event in {label}")
        pending = None

    return {
        "settled_usd": str(settled), "calls_reserved": sequence, "calls_settled": len(generation_ids),
        "pending_reservation": ({"sequence": pending[0], "attempt": pending[1], "reserved_usd": str(pending[2])} if pending else None),
        "unconfirmed_charge": unresolved,
        "observed_usage_above_study_target": sorted(attempt for attempt, item in totals.items() if item.prompt_tokens > INPUT_TOKENS),
        "per_attempt": {attempt: {"settled_usd": str(item.settled), "calls_reserved": item.reservations,
                                  "calls_settled": item.settlements, "input_tokens": item.prompt_tokens,
                                  "output_tokens": item.completion_tokens} for attempt, item in totals.items()},
    }
