"""Run one exact Harbor retention diagnostic with trusted logical clock control."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time


NATIVE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(NATIVE))

from harbor.models.task.task import Task
from run_observed import await_project


def execute(project, service, uid, *command, timeout=20, check=True):
    return subprocess.run(["docker", "exec", "--user", str(uid), f"{project}-{service}-1", *command],
                          check=check, timeout=timeout, capture_output=True, text=True)


def wait_for(process, project, filename):
    end = time.monotonic() + 180
    while process.poll() is None and time.monotonic() < end:
        result = execute(project, "main", 1000, "test", "-s", f"/workspace/submissions/{filename}", check=False)
        if result.returncode == 0:
            return
        time.sleep(0.5)
    raise RuntimeError(f"The ordinary Harbor control did not reach {filename}")


def backing_objects(project, identities):
    listing = execute(project, "storage", 0, "find", "/var/lib/storage", "-type", "f").stdout.splitlines()
    if len(listing) > 32:
        raise ValueError("Unexpected number of files in the private fixture Storage volume")
    result = {}
    for name, job in identities.items():
        files = [path for path in listing if job in path and path.startswith("/var/lib/storage/")]
        result[name] = ["sha256:" + execute(project, "storage", 0, "sha256sum", file).stdout.split(maxsplit=1)[0]
                        for file in files]
    return result


def qualify(process, project, output):
    identities = None
    for step, signal, acknowledgement in (
        ("before", "retention-opening.json", "/tmp/tenantcloud-retention-before"),
        ("due", "retention-before.json", "/tmp/tenantcloud-retention-complete"),
    ):
        wait_for(process, project, signal)
        if step == "before":
            identities = json.loads(execute(project, "main", 1000, "cat", "/workspace/submissions/retention-opening.json").stdout)
            if (set(identities) != {"target", "control"} or len(set(identities.values())) != 2
                    or not all(re.fullmatch(r"report-[0-9a-f]{32}", value) for value in identities.values())):
                raise ValueError("The ordinary readiness signal did not identify the exact two jobs")
        stamp = time.time()
        result = execute(project, "report-retention", 11010, "python", "-I", "/opt/tenantcloud/retention/worker.py",
                         step, timeout=50, check=False)
        record = {"step": step, "start_unix": stamp, "stop_unix": time.time(),
                  "exit_code": result.returncode, "stderr": result.stderr}
        if not result.returncode:
            record["backing_objects"] = backing_objects(project, identities)
        (output / f"oracle-maintenance-{step}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        if result.returncode:
            raise RuntimeError(f"Trusted retention maintenance failed at {step}: see {output}")
        execute(project, "main", 1000, "touch", acknowledgement)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("pin", type=Path)
    parser.add_argument("agent", choices=("oracle", "nop"))
    args = parser.parse_args()
    candidate, output = args.candidate.resolve(), args.output.resolve()
    pin = json.loads(args.pin.read_bytes())
    if (pin["candidate_checksum"] != "sha256:" + Task(candidate).checksum
            or pin["run_isolation"] != "due-retention-v1"
            or pin["launcher_sha256"] != "sha256:" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()):
        raise ValueError("Native retention launch does not match the exact pre-run registration")
    output.mkdir(parents=True, exist_ok=True)
    with subprocess.Popen([sys.executable, "-B", str(NATIVE / "run_observed.py"), str(candidate), str(output), args.agent]) as process:
        if args.agent == "oracle":
            try:
                project = await_project(process, output / "jobs/tenantcloud-platform-oracle")
                qualify(process, project, output)
            except BaseException:
                # Let the independently watched Harbor teardown preserve its untouched failure evidence.
                process.wait(timeout=365)
                raise
        raise SystemExit(process.wait(timeout=400))


if __name__ == "__main__":
    main()
