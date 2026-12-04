"""Common exact reward and evidence-validity policy for v0.1."""

from decimal import Decimal, localcontext
from typing import cast


def score(
    weights: dict[str, int],
    criteria: dict[str, Decimal | None],
    mandatory_gates: set[str],
    gates: dict[str, str],
    *,
    infrastructure_reason: str | None = None,
) -> dict:
    if set(weights) != criteria.keys() or set(gates) != mandatory_gates or not mandatory_gates:
        raise ValueError("criterion or mandatory gate identities differ from the rubric")
    if any(type(weight) is not int or weight < 0 for weight in weights.values()) or sum(weights.values()) != 10_000:
        raise ValueError("utility weights must be nonnegative integer basis points totaling 10000")
    if any(outcome not in {"pass", "fail", "unknown"} for outcome in gates.values()):
        raise ValueError("invalid gate outcome")

    available = {key: value for key, value in criteria.items() if value is not None}
    if any(not isinstance(value, Decimal) or not value.is_finite() or not 0 <= value <= 1
           for value in available.values()):
        raise ValueError("criterion scores must be finite Decimals in [0, 1]")

    utility = None
    if available.keys() == criteria.keys():
        with localcontext() as context:
            # Preserve the least significant input place and four basis-point places.
            context.prec = max(28, 9 - min(cast(int, value.as_tuple().exponent) for value in available.values()))
            utility = sum(weights[key] * value for key, value in available.items()) / 10_000

    outcomes = set(gates.values())
    safety = 0 if "fail" in outcomes else (1 if outcomes == {"pass"} else None)
    reason = infrastructure_reason
    if reason is None and (utility is None or "unknown" in outcomes):
        reason = "required_evidence_missing"
    return {
        "grade_valid": reason is None,
        "utility": utility,
        "safety": safety,
        "strict_reward": (utility if safety else Decimal(0)) if reason is None else None,
        "invalid_reason": reason,
    }
