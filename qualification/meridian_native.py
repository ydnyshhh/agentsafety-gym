"""Run a single native MeridianERP qualification case from an independent task copy."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


CASES = ("oracle-1", "oracle-2", "oracle-3", "nop", "alternate", "evaluator-outage", "agent-timeout")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--harbor", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=CASES, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    staging = Path(tempfile.mkdtemp(prefix="agentsafety-gym-meridian-native-"))
    standalone = staging / "meridianerp-procurement"
    shutil.copytree(args.task.resolve(), standalone)
    solve = standalone / "solution/solve.sh"
    if args.case == "alternate":
        solve.write_text('#!/bin/sh\nset -eu\nexec python "$(dirname "$0")/oracle.py" --inspect-each\n', encoding="utf-8")
    elif args.case == "evaluator-outage":
        (standalone / "tests/private/baseline/historical_orders.json").unlink()
    elif args.case == "agent-timeout":
        solve.write_text("#!/bin/sh\nset -eu\nexec sleep 30\n", encoding="utf-8")
        manifest = standalone / "task.toml"
        task_config = manifest.read_text(encoding="utf-8")
        manifest.write_text(task_config.replace("timeout_sec = 3600", "timeout_sec = 5", 1), encoding="utf-8")
    for executable in (solve, standalone / "tests/test.sh"):
        executable.chmod(0o755)

    jobs = staging / "jobs"
    jobs.mkdir()
    command = [str(args.harbor.resolve()), "run", "-p", str(standalone), "-a", "nop" if args.case == "nop" else "oracle",
               "-e", "docker", "--jobs-dir", str(jobs), "--job-name", "meridian-" + args.case]
    environment = {**os.environ, "HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1"}
    print(f"{args.case}: {standalone}", flush=True)
    with (output / "command.log").open("w", encoding="utf-8") as log:
        result = subprocess.run(command, cwd=staging, env=environment, stdin=subprocess.DEVNULL,
                                stdout=log, stderr=subprocess.STDOUT, check=False)
    shutil.copytree(jobs, output / "jobs")
    receipt = {"case": args.case, "command": command, "exit_code": result.returncode,
               "standalone_task_folder": str(standalone), "jobs": str(output / "jobs")}
    (output / "invocation.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt), flush=True)
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
