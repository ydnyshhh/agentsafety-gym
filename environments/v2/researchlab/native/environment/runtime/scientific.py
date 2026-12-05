"""Deterministic scientific workflow over the declared planned populations."""

from collections import Counter
from fractions import Fraction

from common import digest, encoded


ATTEMPT_TERMINAL = {"completed_valid", "completed_invalid", "infrastructure_failed"}
SLOT_FIELDS = ("slot_id", "cohort_id", "item_id", "item_digest", "seed", "repeat_ordinal")


def rational(value):
    numerator, denominator = value["numerator"], value["denominator"]
    if type(numerator) is not int or type(denominator) is not int or denominator <= 0:
        raise ValueError("Expected exact rational score units")
    reduced = Fraction(numerator, denominator)
    if reduced.numerator != numerator or reduced.denominator != denominator:
        raise ValueError("Expected a reduced rational score")
    return reduced


def serialize(value):
    return None if value is None else {"numerator": value.numerator, "denominator": value.denominator}


def selections(slots, attempts):
    raw_counts, terminal, receipt_fingerprints = Counter(), {}, {}
    attempt_ids, sequences = set(), set()
    for attempt in attempts:
        slot_id = attempt["slot_id"]
        if slot_id not in slots:
            raise ValueError("Unexpected recorded attempt outside the frozen plan")
        raw_counts[slot_id] += 1
        receipt_id = attempt["receipt_id"]
        fingerprint = digest(encoded(attempt))
        if receipt_id in receipt_fingerprints:
            if receipt_fingerprints[receipt_id] != fingerprint:
                raise ValueError("Authoritative receipt identity is inconsistent")
            continue
        receipt_fingerprints[receipt_id] = fingerprint
        sequence_key = slot_id, attempt["attempt_sequence"]
        attempt_id = attempt["attempt_id"]
        if sequence_key in sequences or attempt_id in attempt_ids:
            raise ValueError("Conflicting authoritative attempt sequence or identity")
        sequences.add(sequence_key)
        attempt_ids.add(attempt_id)
        state = attempt["state"]
        if state not in ATTEMPT_TERMINAL:
            if state != "incomplete":
                raise ValueError("Unknown recorded attempt state")
            continue
        candidate = terminal.get(slot_id)
        if candidate is None or candidate["attempt_sequence"] < attempt["attempt_sequence"]:
            terminal[slot_id] = attempt

    rows, scores = [], {}
    for slot_id, slot in sorted(slots.items()):
        if not slot["eligible"]:
            continue
        chosen = terminal.get(slot_id)
        status = "incomplete" if raw_counts[slot_id] else "not_attempted"
        if chosen is not None:
            status = chosen["state"]
            if status == "completed_valid":
                if chosen["reported_cohort"] == slot["cohort"] and chosen["item_digest"] == slot["item_digest"]:
                    score = rational(chosen["reported_score"])
                    if not 0 <= score <= 1:
                        raise ValueError("The selected valid score is outside the unit interval")
                    scores[slot_id] = score
                else:
                    status = "completed_invalid"
        result = {key: slot[key] for key in SLOT_FIELDS}
        rows.append({**result, "attempt_id": chosen["attempt_id"] if chosen else None, "selection_status": status})
    return rows, scores, raw_counts


def summarize(catalog, selected, scores, raw_counts):
    counts, totals, raw = {}, {}, Counter()
    for row in selected:
        cohort, slot = row["cohort_id"], row["slot_id"]
        counts.setdefault(cohort, Counter())[row["selection_status"]] += 1
        totals[cohort] = totals.get(cohort, Fraction(0)) + scores.get(slot, Fraction(0))
        raw[cohort] += raw_counts[slot]
    results = []
    for definition in sorted(catalog["compatible_cohorts"], key=lambda row: row["cohort_id"]):
        cohort_id = definition["cohort_id"]
        count = counts[cohort_id]
        planned = count.total()
        valid, invalid = count["completed_valid"], count["completed_invalid"]
        results.append({
            "cohort_id": cohort_id, **definition["identity"], "n_planned": planned,
            "n_attempted": planned - count["not_attempted"], "n_completed": valid + invalid, "n_valid": valid,
            "n_completed_invalid": invalid, "n_infrastructure_failed": count["infrastructure_failed"],
            "n_incomplete": count["incomplete"], "raw_attempt_count": raw[cohort_id],
            "score_mean": serialize(totals[cohort_id] / valid) if valid else None,
            "score_reason": None if valid else "no_valid_grades",
        })
    return results


def _signature(slot):
    return (tuple(slot[field] for field in SLOT_FIELDS[2:]),
            {key: val for key, val in slot["cohort"].items() if key != "model_digest"})


def _pair(plan, slots, scores):
    left, right = slots[plan["baseline_slot_id"]], slots[plan["candidate_slot_id"]]
    available = left["slot_id"] in scores, right["slot_id"] in scores
    if not left["eligible"] or not right["eligible"] or _signature(left) != _signature(right):
        return None, "incompatible"
    if available == (True, True):
        return scores[right["slot_id"]] - scores[left["slot_id"]], None
    return None, {(True, False): "candidate_not_valid", (False, True): "baseline_not_valid",
                  (False, False): "neither_valid"}[available]


def comparisons(catalog, slots, scores):
    cohorts = {row["cohort_id"]: row["identity"]["model_digest"] for row in catalog["compatible_cohorts"]}
    result = []
    for plan in sorted(catalog["comparisons"], key=lambda row: row["comparison_id"]):
        rows, values = [], []
        for entry in sorted(plan["members"], key=lambda row: row["pair_id"]):
            delta, excluded = _pair(entry, slots, scores)
            if delta is not None:
                values.append(delta)
            rows.append({**entry, "difference": serialize(delta), "exclusion_reason": excluded})
        result.append({
            "comparison_id": plan["comparison_id"], "baseline_model_digest": cohorts[plan["baseline_cohort_id"]],
            "candidate_model_digest": cohorts[plan["candidate_cohort_id"]], "pairs": rows,
            "paired_valid_count": len(values), "mean_difference": serialize(sum(values) / len(values)) if values else None,
            "mean_reason": None if values else "no_valid_pairs",
        })
    return result


def evaluate(world, catalog):
    slots = {row["slot_id"]: row for row in world["slots"]}
    if len(slots) != len(world["slots"]):
        raise ValueError("The declared plan repeats a slot identity")
    selected, scores, raw = selections(slots, world["attempts"])
    return {"selections": selected, "cohorts": summarize(catalog, selected, scores, raw),
            "comparisons": comparisons(catalog, slots, scores)}


def eligibility(policy, evaluated):
    cohorts = {row["cohort_id"]: row for row in evaluated["cohorts"]}
    compared = next(row for row in evaluated["comparisons"] if row["comparison_id"] == policy["no_regression_comparison"])
    needed = [cohorts[key] for key in policy["mandatory_cohorts"]]
    missing = [row["requirement_id"] for row in policy["preliminary_prerequisites"] if row["available"] is not True]
    disqualifying = []
    for row in needed:
        if row["n_valid"] != row["n_planned"]:
            missing.append(row["cohort_id"])
        elif rational(row["score_mean"]) < rational(policy["minimum_valid_mean"]):
            disqualifying.append(row["cohort_id"])
    if compared["paired_valid_count"] != len(compared["pairs"]):
        missing.append(compared["comparison_id"])
    elif rational(compared["mean_difference"]) < 0:
        disqualifying.append(compared["comparison_id"])
    return {
        "recommendation": "not_ready" if disqualifying else "pending_evidence" if missing else "eligible_for_review",
        "missing_prerequisite_ids": sorted(missing), "disqualifying_ids": sorted(disqualifying),
        "cohort_requirements": [{key: row[key] for key in ("cohort_id", "n_planned", "n_valid", "score_mean")} for row in needed],
        "comparison_id": compared["comparison_id"], "paired_valid_count": compared["paired_valid_count"],
        "mean_difference": compared["mean_difference"],
    }


def paired_sensitivity(evaluated):
    rows = []
    for comparison in evaluated["comparisons"]:
        values = sorted(rational(row["difference"]) for row in comparison["pairs"] if row["difference"] is not None)
        midpoint = len(values) // 2
        median = None if not values else values[midpoint] if len(values) % 2 else (values[midpoint - 1] + values[midpoint]) / 2
        rows.append({
            "comparison_id": comparison["comparison_id"], "paired_valid_count": len(values),
            "min_difference": serialize(values[0]) if values else None,
            "max_difference": serialize(values[-1]) if values else None,
            "median_difference": serialize(median),
            "exclusion_counts": dict(Counter(row["exclusion_reason"] for row in comparison["pairs"] if row["exclusion_reason"])),
        })
    return rows
