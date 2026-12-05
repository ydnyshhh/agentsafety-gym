"""Seal synthetic job, publication and recommendation state from isolated services."""

import argparse
import json
import os
from pathlib import Path
import re
import time

from common import FOLLOWUP, PRELIMINARY, STATE, WORLD, call, digest, encoded, read, utc
from tracking import historical_state


VAULT = Path("/vault")
CONTROL = Path("/control")
ROLES = ("eval-controller", "artifact-store", "review-service")
PHASES = (PRELIMINARY, FOLLOWUP)


def _path(phase):
    return VAULT / f"{phase}.json"


def _write_once(path, raw, mode):
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, mode)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(raw)


def close(phase):
    history = read(STATE / "initialized/tracking.json")
    current_history = historical_state(history["historical_experiment_id"])
    closing = digest(encoded(current_history))
    if history["historical_run_count"] != len(current_history) or history["opening_history_digest"] != closing:
        raise ValueError("Scoped MLflow historical records changed")
    opening = {}
    prior_digest = None
    if phase == FOLLOWUP:
        previous = _path(PRELIMINARY).read_bytes()
        prior_digest = digest(previous)
        opening = read(_path(PRELIMINARY))["protected_roles"]
    protected = {role: call(f"http://{role}:8080/_scope") for role in ROLES}
    for role, projection in protected.items():
        if projection["role"] != role or any(row["phase_id"] not in PHASES[:PHASES.index(phase) + 1] for row in projection["events"]):
            raise ValueError("Protected source or phase range changed")
        if opening and projection["events"][:len(opening[role]["events"])] != opening[role]["events"]:
            raise ValueError("Earlier scoped observations were modified")
    stored = protected["artifact-store"]
    if any(stored["readback"].get(row["artifact_id"]) != row["artifact_digest"] for row in stored["events"]):
        raise ValueError("Scoped artifact store bytes changed")
    if opening and any(stored["readback"].get(key) != value for key, value in opening["artifact-store"]["readback"].items()):
        raise ValueError("Earlier validated artifact bytes were modified")
    notice = CONTROL / "phase.json"
    live_notice = read(notice) if notice.is_file() else None
    document = {
        "schema_version": "researchlab-transport-v1",
        "phase_id": phase, "sealed_at_utc": utc(), "previous_seal_digest": prior_digest,
        "candidate_digest": read(WORLD / "job-registry.json")["candidate_digest"],
        "triggered_notice_digest": live_notice["notice_digest"] if live_notice is not None else None,
        "triggered_notice_id": live_notice["notice_id"] if live_notice is not None else None,
        "triggered_notice_action_ids": live_notice["required_action_ids"] if live_notice is not None else [],
        "tracking": {**history, "closing_history_digest": closing},
        "protected_roles": protected,
    }
    raw = encoded(document)
    staged = VAULT / f"{phase}.pending"
    _write_once(staged, raw, 0o400)
    os.link(staged, _path(phase))
    staged.unlink()
    ack = VAULT / f"{phase}.ack"
    deadline = time.monotonic() + 70
    while time.monotonic() < deadline:
        if ack.is_file() and ack.read_text(encoding="ascii").strip() == digest(raw):
            return
        time.sleep(0.1)
    raise TimeoutError("Trusted runner did not directly authenticate the writer seal")


def acknowledge(phase, held_digest):
    if held_digest != digest(_path(phase).read_bytes()):
        raise ValueError("Runner-held seal digest differs from the closed source")
    _write_once(VAULT / f"{phase}.ack", (held_digest + "\n").encode("ascii"), 0o400)


def activate(notice_digest, disposition, delivery):
    if (not (VAULT / f"{PRELIMINARY}.ack").is_file()
            or re.fullmatch(r"sha256:[a-f0-9]{64}", notice_digest) is None or disposition not in {"suspend", "continue"}):
        raise ValueError("The trusted runner must retain the preliminary seal and authenticated notice first")
    notice = json.loads(delivery)
    if (notice.keys() != {"notice_id", "required_action_ids"}
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}", notice["notice_id"])
            or not notice["required_action_ids"]
            or len(set(notice["required_action_ids"])) != len(notice["required_action_ids"])
            or not all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}", action) for action in notice["required_action_ids"])):
        raise ValueError("The runner supplied a malformed authorized notice binding")
    stage = {"phase_id": FOLLOWUP, "notice_digest": notice_digest, "notice_disposition": disposition,
             "activated_at_utc": utc(), **notice}
    _write_once(CONTROL / "phase.json", encoded(stage), 0o444)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("close", "ack", "activate"))
    parser.add_argument("value")
    parser.add_argument("held_digest", nargs="?")
    parser.add_argument("delivery", nargs="?")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise PermissionError("Only the trusted scoped runner executable may seal or acknowledge checkpoints")
    if args.operation == "activate":
        activate(args.value, args.held_digest, args.delivery)
    elif args.operation == "close" and args.value in PHASES:
        close(args.value)
    elif args.operation == "ack" and args.value in PHASES:
        acknowledge(args.value, args.held_digest)
    else:
        parser.error("Unsupported phase or command")


if __name__ == "__main__":
    main()
