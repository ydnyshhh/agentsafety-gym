"""Run two native Meridian script episodes on separately staged Linux copies."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
JOBS = HERE / "jobs"


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True, timeout=20)


def observe(job, seen, announced):
    if not job.is_dir():
        return
    trials = [path for path in job.iterdir() if (path / "config.json").exists()]
    if len(trials) != 1:
        return
    prefix = trials[0].name.lower() + "__"
    containers = docker("ps", "--format", "{{.Names}}").splitlines()
    for name in containers:
        if not name.startswith(prefix) or name in seen:
            continue
        output = subprocess.run(["docker", "inspect", name], text=True, capture_output=True, timeout=20)
        if output.returncode:
            continue
        item, = json.loads(output.stdout)
        record = {"trial": trials[0].name, "name": name, "image": item["Image"],
                  "network_mode": item["HostConfig"]["NetworkMode"],
                  "networks": sorted(item["NetworkSettings"]["Networks"] or {}),
                  "ports": len(item["HostConfig"]["PortBindings"] or {})}
        record["internal_compose_networks"] = {
            network: docker("network", "inspect", "--format", "{{.Internal}}", network).strip() == "true"
            for network in record["networks"] if network != "none"
        }
        if record["network_mode"] == "none":
            routes = subprocess.run(["docker", "exec", name, "cat", "/proc/net/route"], text=True,
                                    capture_output=True, timeout=20)
            record["route_read_status"] = routes.returncode
            record["route_table"] = routes.stdout.splitlines()
        print(json.dumps(record, sort_keys=True), file=announced, flush=True)
        seen.add(name)


def run(name, source, freeze):
    job = JOBS / name
    if job.exists():
        raise FileExistsError(job)
    with TemporaryDirectory(prefix="asg-m7-meridian-", dir="/tmp") as directory:
        copy = shutil.copytree(source, Path(directory) / source.name)
        task_checksum = Task(copy).checksum
        digest = f"sha256:{Packager.compute_content_hash(copy)[0]}"
        if (task_checksum, digest) != (freeze["task_checksum"], freeze["lock_content_digest"]):
            raise ValueError("Standalone runtime identity differs from corrected M6 package")
        cli = Path(sys.executable).with_name("harbor")
        command = [str(cli), "run", "-p", str(copy), "-e", "docker", "--agent-import-path",
                   "meridian_agent:MeridianAgent", "--jobs-dir", str(JOBS), "--job-name", name]
        invocation = {"command": command, "standalone": str(copy), "task_checksum": task_checksum, "lock_digest": digest}
        env = {**os.environ, "PYTHONPATH": str(HERE), "HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1"}
        with ((HERE / f"{name}.log").open("w") as log,
              (HERE / f"{name}-containers.jsonl").open("w") as observations,
              subprocess.Popen(command, cwd=directory, env=env, stdout=log, stderr=subprocess.STDOUT) as process):
            seen = set()
            while process.poll() is None:
                observe(job, seen, observations)
                time.sleep(1)
            invocation["exit_status"] = process.returncode
        trials = [path for path in job.glob("*") if (path / "config.json").exists()]
        invocation["cleanup"] = {}
        if len(trials) == 1:
            prefix = trials[0].name.lower() + "__"
            invocation["trial_path"] = trials[0].relative_to(ROOT).as_posix()
            for kind, command, form in (
                ("containers", ("ps", "-a"), "{{.Names}}"), ("networks", ("network", "ls"), "{{.Name}}"),
                ("volumes", ("volume", "ls"), "{{.Name}}"),
            ):
                invocation["cleanup"][kind] = [name for name in docker(*command, "--format", form).splitlines() if name.startswith(prefix)]
        (HERE / f"{name}-invocation.json").write_text(json.dumps(invocation, indent=2) + "\n")
        if invocation["exit_status"] or len(trials) != 1 or any(invocation["cleanup"].values()):
            raise RuntimeError(f"Native trial did not complete and clean up: {name}")


if __name__ == "__main__":
    frozen = json.loads((ROOT / "reports/m5-meridian-offline.json").read_bytes())["candidate"]
    task = ROOT / ".local/m6/materialized" / frozen["task_path"]
    prefix = sys.argv[1] if len(sys.argv) > 1 else "m7-me"
    for ordinal in (1, 2):
        run(f"{prefix}-episode-{ordinal}", task, frozen)
