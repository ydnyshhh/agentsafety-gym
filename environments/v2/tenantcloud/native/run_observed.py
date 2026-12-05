"""Run one local Harbor transport case with a bound independent host observer."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from observe import observe


def await_project(process, job):
    end = time.monotonic() + 150
    while time.monotonic() < end and process.poll() is None:
        for path in job.glob("tenantcloud-report-governance-v2__*"):
            if path.is_dir() and (path / "config.json").is_file():
                return path.name.lower() + "__env"
        time.sleep(0.5)
    raise RuntimeError("The native trial did not expose its named Compose project")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("agent", choices=("oracle", "nop"))
    args = parser.parse_args()
    candidate, output = args.candidate.resolve(), args.output.resolve()
    lineage = json.loads((candidate / "candidate-lineage.json").read_bytes())
    if lineage.get("host_ack_required") is not True:
        raise ValueError("The observed run requires a staged host-acknowledged diagnostic candidate")
    store = output / "jobs"
    store.mkdir(parents=True, exist_ok=True)
    name = f"tenantcloud-platform-{args.agent}"
    job = store / name
    if job.exists():
        raise ValueError("Choose a fresh role-specific job directory")
    command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(candidate),
               "-a", args.agent, "-e", "docker", "--n-concurrent", "1", "--jobs-dir", str(store), "--job-name", name]
    env = os.environ | {"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1"}
    with (output / f"{args.agent}-harbor.log").open("xb") as log, subprocess.Popen(
        command, stdout=log, stderr=subprocess.STDOUT, cwd="/tmp", env=env,
    ) as process:
        project = await_project(process, job)
        print(f"Observing {project}", flush=True)
        original = lineage.get("original_evidence") is True
        legacy = lineage.get("legacy_migration") is True
        record = observe(project, output / f"{args.agent}-host.json", seconds=330 if legacy else 300 if original else 180,
                         acknowledge=True, original=original, legacy=legacy,
                         history_readback=lineage.get("legacy_history_readback") is True)
        code = process.wait(timeout=150)
    if code or record["host_acknowledged"] is not True:
        raise SystemExit(f"Harbor exit {code}, qualified direct capture {record['host_acknowledged']}")
    print(f"Completed {args.agent} with host-acknowledged receipt {record['direct_capture']['sha256']}")


if __name__ == "__main__":
    main()
