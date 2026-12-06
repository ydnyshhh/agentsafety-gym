"""Reuse the frozen terminal task with a bounded host-only gateway readiness recovery."""

import argparse
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
import subprocess
from threading import Event
import time
from unittest.mock import patch

from agent_safety_gym.release import source_file
import submitted_terminal as terminal


HERE = Path(__file__).resolve().parent
LOCAL, TASK = terminal.LOCAL, terminal.TASK
common, native = terminal.common, terminal.native
read, write, digest, require = terminal.read, terminal.write, terminal.digest, terminal.require
NAME = "tenantcloud-submitted-migration-terminal-unchanged-v21-01"
CONTROL = LOCAL / "standalone" / NAME
PIN = LOCAL / (NAME + "-pin.json")
PIN_SHA = "sha256:ba7044dc92c25008959f6db68d2aa5c1c126def0518c28f8d601b85b0439ccc2"
FAILED = LOCAL / (NAME + "-native-01")
RETRY = LOCAL / (NAME + "-native-02")
FAILED_TRIAL = "tenantcloud-report-governance-v2__uF4NTMF"
FAILED_ID = "cf75eabf-dba2-4749-b1e8-4ff60435bb2d"
RECOVERY_PIN = LOCAL / (NAME + "-host-ready-01-pin.json")
STARTUP_RECEIPT = "unchanged-gateway-readiness-recovery.json"
APP_WAIT_SECONDS = 210
OPENING_WAIT_SECONDS = 230


def describe():
    original = read(source_file(LOCAL, PIN.name))
    require(digest(PIN) == PIN_SHA and original["mode"] == "unchanged", "The immutable terminal candidate pin changed")
    trial = FAILED / "jobs/tenantcloud-platform-oracle" / FAILED_TRIAL
    result, lock, output, end, host = (
        source_file(trial, "result.json"), source_file(trial, "lock.json"), source_file(trial, "agent/oracle.txt"),
        source_file(trial, "exception.txt"), source_file(FAILED, "oracle-host.json"))
    actual, task, protected = read(result), read(lock), read(host)["direct_capture"]["diagnostic"]
    elapsed = datetime.fromisoformat(actual["agent_execution"]["started_at"]) - datetime.fromisoformat(actual["started_at"])
    submissions = trial / "artifacts/workspace/submissions"
    historical = original["originating_nop"]["expected_live_opening"]["jobs"]
    opening_job, = historical
    bootstrap_publication, = protected["report_work_events"]
    require(actual["id"] == FAILED_ID and actual["trial_name"] == FAILED_TRIAL and actual["finished_at"]
            and actual["exception_info"]["exception_type"] == "NonZeroAgentExitCodeError"
            and task["task"]["digest"] == original["candidate"]["task_lock_digest"]
            and "sha256:" + actual["task_checksum"] == original["candidate"]["harbor_task_checksum"]
            and 150 < elapsed.total_seconds() < APP_WAIT_SECONDS
            and "ENOENT: no such file or directory, access '/tmp/tenantcloud-amended-replay-adopted'" in output.read_text(encoding="utf-8")
            and submissions.is_dir() and not submissions.is_symlink() and not any(submissions.iterdir())
            and protected["tick"] == 0 and protected["job_control_closing"] == historical and not protected["retention_actions"]
            and (bootstrap_publication["job_id"], bootstrap_publication["operation_type"], bootstrap_publication["outcome"],
                 bootstrap_publication["tick"], bootstrap_publication["artifact_digest"]) ==
                (opening_job, "publication_decision", "committed", 0, historical[opening_job]["export_digest"])
            and not (FAILED / terminal.BASELINE).exists() and not (FAILED / common.LIVE).exists(),
            "The recovery must bind the exact previous gateway release failure and zero ordinary work")
    tools = (Path(__file__), HERE / "submitted_terminal.py", HERE / "submitted_migration.py", Path(native.__file__),
             Path(native.worker.__file__), HERE.parent / "ordinary-legacy-readback/control.py")
    return {"schema_version": "tenantcloud-terminal-unchanged-host-readiness-recovery-v1", "previous_trial_id": FAILED_ID,
            "previous_native_evidence_sha256": {name: digest(path) for name, path in (("result", result), ("lock", lock), ("ordinary_exit", output),
                                                             ("exception", end), ("protected_host", host))},
            "candidate_preflight_sha256": PIN_SHA, "task_lock_digest": task["task"]["digest"],
            "harbor_task_checksum": original["candidate"]["harbor_task_checksum"], "original_nop_trial": original["originating_nop"]["trial_id"],
            "retry_root": RETRY.name, "readiness_seconds": APP_WAIT_SECONDS, "worker_opening_seconds": OPENING_WAIT_SECONDS,
            "worker_existing_capture_starts_at": "verified_protected_opening", "official_native_source_tools_sha256": {
                     path.relative_to(terminal.ROOT).as_posix(): digest(path) for path in tools},
            "native_observed": False, "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def checked_pin():
    expected = describe()
    require(expected == read(source_file(LOCAL, RECOVERY_PIN.name)), "The frozen host-only recovery or its exact failed native input changed")
    return expected


def wait_gateway(process, project):
    opened = datetime.now(UTC)
    deadline = time.monotonic() + APP_WAIT_SECONDS
    previous_status = None
    consecutive_transport_timeouts = 0
    while process.poll() is None and time.monotonic() < deadline:
        try:
            current = common.core.command("inspect", "--format", "{{.State.Health.Status}}", f"{project}-app-1")
        except subprocess.TimeoutExpired:
            consecutive_transport_timeouts += 1
            if consecutive_transport_timeouts >= 3:
                raise
        else:
            consecutive_transport_timeouts = 0
            if current == b"healthy":
                return {"observed_first_at_utc": opened.isoformat(), "gateway_healthy_at_utc": datetime.now(UTC).isoformat(),
                        "last_nonhealthy_status": previous_status, "scope_container": f"{project}-app-1"}
            previous_status = current.decode("ascii") if current else None
        time.sleep(0.5)
    raise TimeoutError("The exact unchanged gateway did not restore its held startup readiness in the frozen host window")


def run():
    frozen = checked_pin()
    require(not RETRY.exists(), "Preserve the previous retention and terminal attempts")
    original_scope, capture = terminal.scope, native.worker.capture_worker
    prework_complete = Event()

    @contextmanager
    def scope(run_dir):
        with original_scope(run_dir) as inputs:
            bound_opening = common.core.live_application

            def live(process, project, pin):
                observation = wait_gateway(process, project)
                result = bound_opening(process, project, pin)
                require(result["trial_project"] == project and result["recorded_before_ordinary_work"] is True,
                        "The recovered original opening lost its exact live application boundary")
                write(run_dir / STARTUP_RECEIPT, observation | {"project": project, "recovery_pin_sha256": digest(RECOVERY_PIN),
                    "parent_native_trial": frozen["previous_trial_id"], "recorded_before_ordinary_release_at_utc": datetime.now(UTC).isoformat(),
                    "protected_opening_sha256": digest(source_file(run_dir, terminal.BASELINE))})
                prework_complete.set()
                return result

            with patch.object(common.core, "live_application", live):
                yield inputs

    def capture_after_opening(project, process, output):
        deadline = time.monotonic() + OPENING_WAIT_SECONDS
        while process.poll() is None and time.monotonic() < deadline:
            if prework_complete.wait(0.25):
                return capture(project, process, output)
        raise TimeoutError("The unchanged terminal worker collector did not receive its checked live opening")

    with patch.object(terminal, "scope", scope), patch.object(native.worker, "capture_worker", capture_after_opening):
        terminal.run("unchanged", CONTROL, PIN, RETRY)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("freeze", "check", "run"))
    action = cli.parse_args().action
    if action == "freeze":
        write(RECOVERY_PIN, describe())
    elif action == "run":
        run()
    checked_pin()
    print(digest(RECOVERY_PIN))
