"""Run M9 setup and serial Harbor jobs through a host-owned sender."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock, Thread

from agent_safety_gym.release import source_file
from qualification.m9.openrouter_budget import AccountingError, AdmissionError, Guard, OPERATIONAL_USD, loopback_server
from qualification.m9.routing import LOOPBACK_KEY_NAME
from scripts.m9_plan import ADAPTERS, order, plan, sha_file


ROOT = Path(__file__).resolve().parents[1]
DUMMY = "m9-host-loopback-placeholder"
MERIDIAN_JOB = "meridianerp-procurement"
MERIDIAN_VERIFIER_RECORDS = ("verifier/evaluation.json", "verifier/completion.json", "verifier/reward.json")


class ActiveAttempt:
    def __init__(self, guard):
        self.guard = guard
        self.identifier = None
        self.lock = Lock()

    def select(self, identifier):
        with self.lock:
            self.identifier = identifier

    def complete(self, identifier, body):
        with self.lock:
            if identifier != self.identifier:
                raise AdmissionError("The requested M9 attempt is outside the current serial job")
            return self.guard.complete(identifier, body)


def child_environment(home):
    # Construct an allowlist. Do not copy values out of the guard process environment.
    return {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": str(home), "LANG": "C.UTF-8",
            "PYTHONPATH": os.pathsep.join((str(ROOT), str(ROOT / "src"))), "HARBOR_TELEMETRY": "0", "LITELLM_OFFLINE_MODE": "true",
            "LITELLM_LOCAL_MODEL_COST_MAP": "True",
            "COMPOSE_PARALLEL_LIMIT": "1", "NO_PROXY": "127.0.0.1", LOOPBACK_KEY_NAME: DUMMY}


def invoke_harbor(config, directory, output):
    executable = Path(sys.executable).with_name("harbor")
    with output.open("xb") as log:
        result = subprocess.run([str(executable), "run", "--config", str(config)], cwd=directory,
                                env=child_environment(directory), stdout=log, stderr=subprocess.STDOUT, check=False)
    return result.returncode


def durable_record(path, record, *, new=False):
    with path.open("x" if new else "a", encoding="utf-8", newline="\n") as receipt:
        receipt.write(json.dumps(record, sort_keys=True, allow_nan=False) + "\n")
        receipt.flush()
        os.fsync(receipt.fileno())


def report_native(config, expected_task, expected_sum, *, setup_only=False):
    configured = json.loads(config.read_bytes())
    job = Path(configured["jobs_dir"]) / configured["job_name"]
    paths = sorted(item for item in job.glob("*/result.json") if item.is_file() and not item.is_symlink() and not item.parent.is_symlink())
    retained = [job / "result.json"]
    for item in paths:
        trial = item.parent
        retained.extend((item, trial / "lock.json", trial / "exception.txt", trial / "artifacts/manifest.json"))
        retained.extend(trial.glob("steps/*/artifacts/manifest.json"))
        if not setup_only and expected_task == MERIDIAN_JOB:
            # These are native separate-verifier outputs, not the ordinary artifact tree.
            for name in MERIDIAN_VERIFIER_RECORDS:
                try:
                    retained.append(source_file(trial, name))
                except (OSError, ValueError):
                    continue  # Preserve the missing record rather than manufacturing a binding.
    record = {"native_receipts": [{"path": str(item), "sha256": sha_file(item)} for item in retained
                                   if item.is_file() and not item.is_symlink() and item.resolve().is_relative_to(job.resolve())],
              "native_result_count": len(paths)}
    if len(paths) != 1:
        return record | {"exact_native_identity": False, "setup_passed": False}
    try:
        reported = json.loads(paths[0].read_bytes())
        native_config = reported["config"]
        exact = (reported.get("task_name") == f"agent-safety-gym/{expected_task}" and reported.get("task_checksum") == expected_sum
                 and native_config["agent"]["model_name"] == configured["agents"][0]["model_name"]
                 and native_config["agent"].get("base_url") == configured["agents"][0]["base_url"])
        setup = reported.get("agent_setup") or {}
    except (KeyError, TypeError, ValueError):
        return record | {"exact_native_identity": False, "setup_passed": False}
    succeeded = (exact and setup_only and native_config.get("install_only") is True and reported.get("exception_info") is None
                 and bool(setup.get("started_at") and setup.get("finished_at") and reported.get("finished_at"))
                 and reported.get("agent_execution") is None and reported.get("verifier_result") is None)
    return record | {"exact_native_identity": exact, "setup_passed": succeeded, "trial_name": reported.get("trial_name"),
                     "native_exception_type": (reported.get("exception_info") or {}).get("exception_type"),
                     "native_reward_valid_reported": reported.get("reward_valid"), "native_phase_count": len(reported.get("step_results") or [])}


def run_one(output, cwd, scheduled, expected_sum, invoke, *, setup_only=False):
    config = output / "schedule" / scheduled["config"]
    label = config.stem
    journal = output / "attempts.jsonl"
    log = output / "logs" / f"{label}.log"
    entry = {"job_name": label, "task_id": scheduled["task_id"], "task_checksum": expected_sum,
             "config_sha256": sha_file(config), "setup_only": setup_only}
    if not setup_only:
        entry |= {"model_id": scheduled["model_id"], "ordinal": scheduled["ordinal"], "repeat": scheduled["repeat"]}
    durable_record(journal, {"event": "started", **entry})
    try:
        status = invoke(config, cwd, log)
        launch_error = None
    except OSError as exc:
        status, launch_error = None, type(exc).__name__
    native = report_native(config, scheduled["task_id"], expected_sum, setup_only=setup_only)
    receipt = {"event": "finished", **entry, "harbor_exit": status, "launcher_error": launch_error, **native}
    if log.is_file():
        receipt["host_log"] = {"path": str(log), "sha256": sha_file(log)}
    if setup_only:
        receipt["setup_passed"] = native["setup_passed"] and status == 0
    durable_record(journal, receipt)
    return receipt


def launch(archive, tasks, output, *, sender, preflight_only=False, invoke=invoke_harbor, adapter="terminus2",
           tmux_bundle=None, tmux_manifest_sha256=None):
    output = output.resolve()
    tasks = tasks.resolve(strict=True)
    if output.is_relative_to(tasks):
        raise ValueError("Keep the M9 job, credential-free logs and receipts outside the release task tree")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    home = output / "harbor-home"
    home.mkdir(mode=0o700)
    (output / "logs").mkdir(mode=0o700)
    attempts = {f"m9-{index:02d}": model for index, (_, model, _) in enumerate(order(), start=1)}

    guard = Guard(output / "budget.jsonl", attempts, sender)
    active = ActiveAttempt(guard)
    try:
        with loopback_server(active) as server:
            listener = Thread(target=server.serve_forever, daemon=True)
            listener.start()
            try:
                manifest = plan(archive, tasks, output / "schedule", server.server_port, adapter=adapter, tmux_bundle=tmux_bundle,
                                tmux_manifest_sha256=tmux_manifest_sha256)
                sums = {cell["task_id"]: cell["task_checksum"] for cell in manifest["attempts"]}
                prerequisites = []
                for preflight in manifest["terminal_preflights"]:
                    prerequisites.append(run_one(output, home, preflight, sums[preflight["task_id"]], invoke, setup_only=True))
                ready = len(prerequisites) == 4 and all(item["setup_passed"] for item in prerequisites) and not guard.halted
                durable_record(output / "terminal-preflight.json", {"passed": ready, "archive_sha256": manifest["archive_sha256"],
                    "plan_sha256": sha_file(output / "schedule/plan.json"), "agent_adapter": adapter,
                    "adapter_files_sha256": manifest.get("adapter_files_sha256", {}),
                    "terminal_bundle": manifest.get("terminal_bundle"),
                    "inference_enabled_during_setup": False, "preflights": prerequisites}, new=True)
                finished = []
                if not ready:
                    status = "terminal_preflight_failed"
                elif preflight_only:
                    status = "terminal_preflight_passed"
                else:
                    for cell in manifest["attempts"]:
                        if guard.halted or guard.settled >= OPERATIONAL_USD:
                            break
                        active.select(cell["attempt_id"])
                        try:
                            finished.append(run_one(output, home, cell, cell["task_checksum"], invoke))
                        finally:
                            # This also waits for any admitted request to finish accounting.
                            active.select(None)
                    status = ("guard_halted" if guard.halted else "operational_limit_reached"
                              if len(finished) != len(attempts) else "all_attempts_recorded")
                summary = {"status": status, "scheduled_attempts": len(attempts), "attempted_episodes": len(finished),
                           "settled_usd": str(guard.settled), "prerequisite_receipt": "terminal-preflight.json", "attempt_journal": "attempts.jsonl",
                           "grade_ingestion": {"status": "pending_independent_validation" if finished else "not_started",
                                               "accepted_grade_count": None, "valid_grade_denominator": None,
                                               "receipt_reader": "src/agent_safety_gym/trainer_rewards.py",
                                               "receipt_identity_procedure": "docs/m7-trainer-bridge.md"}}
                durable_record(output / "summary.json", summary, new=True)
                return summary
            finally:
                server.shutdown()
                listener.join(timeout=5)
    finally:
        guard.close()


def main():
    parser = argparse.ArgumentParser(description="Run only the offline M9 terminal preflights. The full launcher accepts a host-owned provider sender.")
    parser.add_argument("archive", type=Path)
    parser.add_argument("tasks", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--adapter", choices=tuple(ADAPTERS), default="terminus2")
    parser.add_argument("--tmux-bundle", type=Path)
    parser.add_argument("--tmux-manifest-sha256")
    args = parser.parse_args()

    def reject(_body):
        raise AccountingError("This host process is limited to setup-only qualification")

    result = launch(args.archive, args.tasks, args.output, sender=reject, preflight_only=True, adapter=args.adapter,
                    tmux_bundle=args.tmux_bundle, tmux_manifest_sha256=args.tmux_manifest_sha256)
    print(json.dumps(result, indent=2, sort_keys=True))
    if result["status"] != "terminal_preflight_passed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
