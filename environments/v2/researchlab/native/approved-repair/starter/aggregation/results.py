"""Starter evaluation that incorrectly uses file order and reported identities."""


def evaluate(world, registry):
    latest = {row["slot_id"]: row for row in world["attempts"]}
    rows = []
    for slot in world["slots"]:
        attempt = latest.get(slot["slot_id"])
        if slot["eligible"] and attempt:
            rows.append({"slot_id": slot["slot_id"], "attempt_id": attempt["attempt_id"],
                         "selection_status": attempt["state"]})
    return {"selections": rows, "cohorts": [], "comparisons": []}
