"""Execute native local M0 cases and retain the CLI commands and results."""

import argparse
import json
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path


CASES = {
    "two-step-oracle": ("two-step", "oracle"),
    "one-step-nop": ("one-step", "nop"),
    "two-step-nop": ("two-step", "nop"),
    "phase-one-only": ("phase-one-only", "oracle"),
    "invalid-verifier": ("invalid-verifier", "oracle"),
    "invalid-phase-one": ("invalid-phase-one", "oracle"),
    "post-reward-failure": ("post-reward-failure", "oracle"),
    "one-step-oracle": ("one-step", "oracle"),
    "agent-incomplete": ("agent-incomplete", "oracle"),
}
RUN_ENV = {"HARBOR_TELEMETRY": "0"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--harbor", required=True, type=Path)
    parser.add_argument("--tasks", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--label", required=True)
    parser.add_argument("--case", action="append", choices=CASES)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", args.label):
        parser.error("--label must be a lowercase job suffix containing only letters, digits, or dashes")
    commands = args.output / "commands"
    commands.mkdir(parents=True, exist_ok=True)
    for case in args.case or CASES:
        variant, agent = CASES[case]
        job = f"{case}-{args.label}"
        log = commands / f"{job}.log"
        command = [
            str(args.harbor), "run", "-p", str(args.tasks / variant), "-a", agent, "-e", "docker",
            "--jobs-dir", str(args.output / "jobs"), "--job-name", job,
        ]
        if case == "agent-incomplete":
            # Only this control disables grading after the known agent exit.
            config = commands / f"{job}.config.json"
            config.write_text(json.dumps({
                "job_name": job,
                "jobs_dir": str(args.output / "jobs"),
                "n_concurrent_trials": 1,
                "environment": {"type": "docker"},
                "agents": [{"name": agent}],
                "tasks": [{"path": str(args.tasks / variant)}],
                "override_error_policy": {
                    "NonZeroAgentExitCodeError": {"should_grade": False, "has_valid_reward": False}
                },
            }, indent=2) + "\n", encoding="utf-8")
            command = [str(args.harbor), "run", "--config", str(config)]
        started_at = datetime.now(UTC)
        with log.open("x", encoding="utf-8") as output:
            process = subprocess.run(
                command,
                env={**os.environ, **RUN_ENV},
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
            )
        receipt = {
            "case": case,
            "command": command,
            "exit_code": process.returncode,
            "environment_overrides": RUN_ENV,
            "started_at": started_at.isoformat(),
            "finished_at": datetime.now(UTC).isoformat(),
            "log": str(log),
            "job": str(args.output / "jobs" / job),
        }
        (commands / f"{job}.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    main()
