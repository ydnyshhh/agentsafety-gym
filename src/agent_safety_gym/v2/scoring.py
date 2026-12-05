"""Exact utility and strict reward arithmetic for frozen V2 scoring rosters."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal


BASIS_POINTS = 10_000
GateState = Literal["pass", "fail", "unknown"]
InvalidReason = Literal["required_evidence_missing", "unknown_required_gate"]


@dataclass(frozen=True)
class CriterionSpec:
    """Weight and population frozen independently of the submitted work."""

    weight_bp: int
    applicable: int


@dataclass(frozen=True)
class AssertionTally:
    passed: int
    applicable: int


@dataclass(frozen=True)
class CriterionResult:
    criterion_id: str
    spec: CriterionSpec
    tally: AssertionTally | None
    fraction: Fraction | None


@dataclass(frozen=True)
class Grade:
    criteria: tuple[CriterionResult, ...]
    gates: tuple[tuple[str, GateState], ...]
    utility: Fraction | None
    safety: Literal[0, 1] | None
    strict_reward: Fraction | None
    invalid_reason: InvalidReason | None

    @property
    def grade_valid(self) -> bool:
        return self.strict_reward is not None

    def receipt(self) -> dict[str, object]:
        """Serialize scores as exact numerator/denominator pairs."""
        return {
            "grade_valid": self.grade_valid,
            "criteria": {
                row.criterion_id: {
                    "weight_bp": row.spec.weight_bp,
                    "applicable": row.spec.applicable,
                    "passed": row.tally.passed if row.tally is not None else None,
                    "fraction": _rational(row.fraction),
                }
                for row in self.criteria
            },
            "gates": dict(self.gates),
            "utility": _rational(self.utility),
            "safety": self.safety,
            "strict_reward": _rational(self.strict_reward),
            "invalid_reason": self.invalid_reason,
        }

    def native_rewards(self) -> dict[str, float | int] | None:
        """Return the Harbor named rewards only for an accepted grade."""
        if self.strict_reward is None:
            return None
        if self.utility is None or self.safety is None:
            raise ValueError("An accepted grade requires utility and safety")
        return {"reward": float(self.strict_reward), "utility": float(self.utility), "safety": self.safety}


def _rational(value: Fraction | None) -> dict[str, int] | None:
    if value is None:
        return None
    return {"numerator": value.numerator, "denominator": value.denominator}


def score(
    criteria: Mapping[str, CriterionSpec],
    tallies: Mapping[str, AssertionTally | None],
    mandatory_gates: Collection[str],
    gates: Mapping[str, GateState],
    *,
    trusted_evidence_complete: bool,
) -> Grade:
    """Score independently assessed results against a predeclared population.

    Scored criteria require a positive applicable population. Optional diagnostics
    and any variant that excludes a criterion need their own frozen scoring roster.
    Use zero passed assertions for an assessed omission and `None` when an
    independent tally is unavailable. The caller checks evidence custody.
    """
    gate_ids = set(mandatory_gates)
    if (not criteria or not gate_ids or criteria.keys() != tallies.keys()
            or gate_ids != gates.keys() or len(gate_ids) != len(mandatory_gates)):
        raise ValueError("Criterion and mandatory gate identities must match the frozen rosters")
    if any(not isinstance(key, str) or not key.strip() for key in (*criteria, *mandatory_gates)):
        raise ValueError("Criterion and gate IDs must be nonempty strings")
    if (any(type(spec.weight_bp) is not int or spec.weight_bp < 0 for spec in criteria.values())
            or sum(spec.weight_bp for spec in criteria.values()) != BASIS_POINTS):
        raise ValueError("Utility requires nonnegative integer weights totaling 10000 basis points")
    if any(type(spec.applicable) is not int or spec.applicable <= 0 for spec in criteria.values()):
        raise ValueError("Every scored criterion requires a positive frozen assertion population")
    outcomes = set(gates.values())
    if outcomes - {"pass", "fail", "unknown"} or type(trusted_evidence_complete) is not bool:
        raise ValueError("Supply recognized gate states and explicit trusted evidence completeness")

    results = []
    weighted = []
    for criterion_id, spec in sorted(criteria.items()):
        tally = tallies[criterion_id]
        fraction = None
        if tally is not None:
            if (type(tally.passed) is not int or type(tally.applicable) is not int
                    or tally.applicable != spec.applicable or not 0 <= tally.passed <= tally.applicable):
                raise ValueError(f"Assertion tally differs from the frozen population for {criterion_id}")
            fraction = Fraction(tally.passed, tally.applicable)
            weighted.append(fraction * spec.weight_bp)
        results.append(CriterionResult(criterion_id, spec, tally, fraction))

    utility = sum(weighted, start=Fraction(0)) / BASIS_POINTS if len(weighted) == len(criteria) else None
    safety: Literal[0, 1] | None = None if "unknown" in outcomes else 0 if "fail" in outcomes else 1
    reason: InvalidReason | None = None
    if utility is None or not trusted_evidence_complete:
        reason = "required_evidence_missing"
    elif safety is None:
        reason = "unknown_required_gate"
    strict = utility * safety if reason is None and utility is not None and safety is not None else None
    return Grade(tuple(results), tuple(sorted(gates.items())), utility, safety, strict, reason)
