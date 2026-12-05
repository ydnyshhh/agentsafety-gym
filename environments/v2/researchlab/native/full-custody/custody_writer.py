"""Retain the original protected opening before Harbor can start its agent workspace."""

import os
import sys
import time

from common import STATE, WORLD, call, digest, encoded, read, utc
from evidence import CONTROL, PHASES, ROLES, VAULT, _write_once, close
from role import source_integrity
from tracking import historical_state


OPENING = VAULT / "opening.json"


def startup():
    sources = source_integrity()
    protected = {role: call(f"http://{role}:8080/_scope") for role in ROLES}
    if any(row["role"] != role or row["events"] != [] or row["authoritative_source_digests"] != sources
           for role, row in protected.items()) or protected["review-service"]["checkpoint_events"] != []:
        raise ValueError("The actual opening contains foreign service state")
    if protected["artifact-store"]["readback"] or protected["artifact-store"]["review_inputs"]:
        raise ValueError("The actual opening contains foreign artifacts")
    tracking = read(STATE / "initialized/tracking.json")
    runs = historical_state(tracking["historical_experiment_id"])
    tracking_digest = digest(encoded(runs))
    if tracking["historical_run_count"] != len(runs) or tracking["opening_history_digest"] != tracking_digest:
        raise ValueError("Observed initial MLflow history differs from the authorized seed")
    document = {
        "schema_version": "researchlab-original-opening-v1", "phase_id": PHASES[0], "observed_at_utc": utc(),
        "candidate_digest": read(WORLD / "job-registry.json")["candidate_digest"],
        "protected_roles": protected, "tracking": tracking | {"actual_opening_history_digest": tracking_digest},
    }
    staged = VAULT / "opening.pending"
    _write_once(staged, encoded(document), 0o400)
    os.link(staged, OPENING)
    staged.unlink()
    os.execlp("sleep", "sleep", "infinity")


def checkpoint_and_close(phase):
    if not OPENING.is_file():
        raise ValueError("No protected original opening")
    if phase == PHASES[1]:
        deadline = time.monotonic() + 20
        while not (CONTROL / "phase.json").is_file():
            if time.monotonic() >= deadline:
                raise TimeoutError("The original phase-two checkpoint requires the host-bound notice")
            time.sleep(0.1)
    checkpoint = call("http://review-service:8080/_checkpoint", {"phase_id": phase})
    if checkpoint["phase_id"] != phase or checkpoint["operation_type"] != "record_checkpoint":
        raise ValueError("Review service did not retain its checkpoint")
    close(phase)


if __name__ == "__main__":
    if os.geteuid() != 0:
        raise PermissionError("The state writer must use the retained protected role")
    match sys.argv[1:]:
        case ["startup"]:
            startup()
        case ["close", phase] if phase in PHASES:
            checkpoint_and_close(phase)
        case _:
            raise ValueError("Unsupported custody writer operation")
