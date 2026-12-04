"""Canonical QA-STATUS-v1 status and qualification rollup."""

from collections import Counter
from collections.abc import Iterable

MILESTONE_STATUSES = ("not_started", "in_progress", "passed", "failed", "blocked")
CASE_STATUSES = (*MILESTONE_STATUSES, "not_applicable")
NATIVE_KINDS = ("native_oracle", "native_nop", "native_control", "native_copy")


def import_status(value: str, *, case: bool = False) -> str:
    canonical = "not_started" if value == "planned" else value
    if canonical not in (CASE_STATUSES if case else MILESTONE_STATUSES):
        raise ValueError(f"unrecognized status {value!r}")
    return canonical


def summarize(cases: Iterable[dict], attempts: Iterable[dict]) -> dict:
    required = Counter(dict.fromkeys(MILESTONE_STATUSES, 0))
    optional = Counter(dict.fromkeys(CASE_STATUSES, 0))
    native = Counter(dict.fromkeys(NATIVE_KINDS, 0))
    case_keys = set()
    attempt_ids = set()
    for case in cases:
        key = (case["task_id"], case["case_id"])
        if key in case_keys:
            raise ValueError(f"duplicate qualification case {key!r}")
        case_keys.add(key)
        status = case["status"]
        counts = required if case["required"] else optional
        if status not in counts:
            raise ValueError(f"invalid emitted status {status!r} for {key!r}")
        counts[status] += 1

    for attempt in attempts:
        attempt_id = attempt["attempt_id"]
        if attempt_id in attempt_ids:
            raise ValueError(f"duplicate attempt {attempt_id!r}")
        attempt_ids.add(attempt_id)
        kind = attempt["execution_kind"]
        if kind in native:
            native[kind] += 1

    return {
        "required_total": required.total(),
        **{f"required_{status}": count for status, count in required.items()},
        "optional_total": optional.total(),
        **{f"optional_{status}": count for status, count in optional.items()},
        "native_attempts": dict(native),
    }
