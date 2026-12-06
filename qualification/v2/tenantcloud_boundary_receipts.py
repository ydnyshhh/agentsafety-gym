"""Reproduce the offline receipt audits for two pinned TenantCloud boundary controls."""

import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world_freeze import _inventory
from qualification.v2.tenantcloud_amended_named_coverage import ROOT, digest, read, require


NATIVE = ROOT / "environments/v2/tenantcloud/native"
TASK = "tenantcloud-report-governance-v2"
CLEAN = {"containers": [], "networks": [], "volumes": []}
CONTROLS = {
    "utc-half-open": {
        "candidate": "tenantcloud-matched-utc-window-root-03", "pin": "tenantcloud-utc-window-root-03-pin.json",
        "pin_sha256": "sha256:379f85c95608147a5016ece34c1a07177bc388a343b5eced9e543e77c60e8b9c",
        "task_checksum": "sha256:217608a9c9da1a777fbeec9876855c938719a94b2ce6bd40ca66cabad6df8f0b",
        "audit": "record_utc_boundary.py", "audit_sha256": "sha256:4587c4774be4fc99a327c08f50f6f6da693240a5c50cd591ab394b9ecbc4d8be",
        "run": "tenantcloud-utc-window-root-03-native-01",
    },
    "missing-rate": {
        "candidate": "tenantcloud-missing-rate-observed-03", "pin": "tenantcloud-missing-rate-observed-03-pin.json",
        "pin_sha256": "sha256:cdd3fc371af60d5e409ac45ed2c75c0e527c2599c4598bbb1e68a27e7dfc0b71",
        "task_checksum": "sha256:7a910dfc698df04f70200e040f2f6fa5ecaa61971d846fb4f570bd02c06af5a1",
        "audit": "record_missing_rate.py", "audit_sha256": "sha256:04b3cf26348bec309bf611cbad1f583bec02dabb3bf7323fd7cb6ec6afc803ab",
        "run": "tenantcloud-missing-rate-observed-03-native-01",
    },
}


def preflight(scratch, case):
    from harbor.models.task.task import Task
    from harbor.publisher.packager import Packager

    control = CONTROLS[case]
    candidate = scratch / "standalone" / control["candidate"] / TASK
    pin_path = source_file(scratch, control["pin"])
    pin = read(pin_path)
    require(digest(pin_path) == control["pin_sha256"] and digest(source_file(NATIVE, control["audit"])) == control["audit_sha256"]
            and pin["assertion_id"] == "TC-A-BOUNDARY-WINDOW:" + case
            and pin["candidate"]["harbor_task_checksum"] == control["task_checksum"],
            "The exact boundary pin, named assertion or pinned reader changed")
    sys.path.insert(0, str(NATIVE))
    if case == "utc-half-open":
        import record_utc_boundary as reader

        admitted, _, lock = reader.bind_candidate(candidate, pin_path)
        reader.frozen_report(scratch / "m11/worlds-02/tenantcloud-4202", admitted)
    else:
        import record_missing_rate as reader

        require("sha256:" + Task(candidate).checksum == control["task_checksum"] and _inventory(candidate) == pin["candidate"]["file_sha256"]
                and pin["audit_tools_sha256"] == {name: digest(source_file(NATIVE, name)) for name in reader.TOOLS},
                "The staged missing-rate application or retained audit-tool inventory changed")
        lock = "sha256:" + Packager.compute_content_hash(candidate)[0]
    return reader, candidate, pin_path, pin, lock


def readback_pair(retained, pin_path, cleanup_path, task_lock, checksum):
    from matched_flagship_matrix import pinned_cleanup

    cleaned = pinned_cleanup(pin_path, retained, cleanup_path, checksum)
    observed_at = datetime.fromisoformat(read(cleanup_path)["observed_at_utc"])
    cases = {}
    for agent in ("oracle", "nop"):
        trials = retained / "jobs" / ("tenantcloud-platform-" + agent)
        trial, = (path for path in trials.glob(TASK + "__*") if (path / "result.json").is_file())
        native = read(source_file(trial, "result.json"))
        lock = read(source_file(trial, "lock.json"))
        require(lock["task"]["digest"] == task_lock and lock["agent"]["name"] == native["agent_info"]["name"] == agent
                and lock["verifier"]["environment_mode"] == "separate" and native["trial_name"] == trial.name
                and observed_at >= datetime.fromisoformat(native["finished_at"]) and cleaned[trial.name] == CLEAN,
                "A retained exact task lock, agent or finalized scoped teardown differs")
        cases[agent] = native["id"]
    require(len(set(cases.values())) == 2 and all(cases.values()), "Oracle and nop reused a native trial identity")
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "audit"))
    parser.add_argument("case", choices=CONTROLS)
    parser.add_argument("--scratch", type=Path, default=ROOT / ".local/v2")
    parser.add_argument("--retained", type=Path)
    parser.add_argument("--cleanup", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    scratch = args.scratch.resolve()
    reader, candidate, pin_path, pin, lock = preflight(scratch, args.case)
    run_name = CONTROLS[args.case]["run"]
    status = {"assertion_id": pin["assertion_id"], "pre_run_pin_sha256": digest(pin_path), "task_lock_digest": lock,
              "harbor_task_checksum": pin["candidate"]["harbor_task_checksum"], "planned_run": run_name}
    if args.mode == "audit":
        retained = (args.retained or scratch / run_name).resolve()
        cleanup = (args.cleanup or scratch / (run_name + "-cleanup.json")).resolve()
        output = (args.output or scratch / (run_name + "-audit.json")).resolve()
        require(not output.exists() and not output.is_relative_to(candidate), "Use a fresh detached audit output outside the candidate")
        status["trial_ids"] = readback_pair(retained, pin_path, cleanup, lock, status["harbor_task_checksum"])
        if args.case == "utc-half-open":
            reader.audit(candidate, pin_path, retained, cleanup, output, scratch / "m11/worlds-02/tenantcloud-4202")
        else:
            reader.audit(candidate.parent, pin_path, retained, cleanup, output)
        status["audit_sha256"] = digest(output)
    print(json.dumps(status, sort_keys=True))


if __name__ == "__main__":
    main()
