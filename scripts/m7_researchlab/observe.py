"""Retain scoped live topology, service readiness and teardown observations."""

import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


root = Path(sys.argv[1]).resolve()
output = root / "live-docker.jsonl"


def docker(*args):
    result = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=15)
    return result.stdout.strip() if result.returncode == 0 else None


def emit(event, **kwargs):
    record = {"event": event, "at": datetime.now(timezone.utc).isoformat(), **kwargs}
    with output.open("a", encoding="utf-8") as stream:
        print(json.dumps(record, sort_keys=True), file=stream)


def resources(prefix):
    result = {}
    for kind, cmd, template in (("containers", ("ps", "-a"), "{{.Names}}"),
                                ("networks", ("network", "ls"), "{{.Name}}"),
                                ("volumes", ("volume", "ls"), "{{.Name}}")):
        text = docker(*cmd, "--filter", f"name={prefix}", "--format", template)
        if text is None:
            return None
        result[kind] = [name for name in text.splitlines() if name.startswith(prefix)]
    return result


def container(name):
    detail = docker("inspect", name)
    if detail is None:
        return None
    item = json.loads(detail)[0]
    return {"name": name, "state": item["State"]["Status"], "health": item["State"].get("Health", {}).get("Status"),
            "mode": item["HostConfig"]["NetworkMode"], "privileged": item["HostConfig"]["Privileged"],
            "published_ports": len(item["HostConfig"].get("PortBindings") or {}),
            "networks": sorted((item["NetworkSettings"]["Networks"] or {})),
            "service": item["Config"]["Labels"].get("com.docker.compose.service"), "id": item["Id"]}


def observe():
    assert not output.exists()
    cases = set()
    stopped = set()
    inspected = {}
    deadline = time.monotonic() + 2400
    while time.monotonic() < deadline and len(cases) < 2:
        if (root / "stop-observer").exists():
            break
        for job in sorted((root / "jobs").glob("m7-researchlab-*")):
            if job.name in stopped:
                continue
            trials = list(job.glob("researchlab-release-review__*"))
            if len(trials) != 1:
                continue
            trial = trials[0]
            assert re.fullmatch(r"researchlab-release-review__[A-Za-z0-9]+", trial.name)
            prefix = trial.name.lower() + "__"
            live = resources(prefix)
            if live is None:
                continue
            for name in live["containers"]:
                item = container(name)
                if item is not None and inspected.get(name) != item:
                    inspected[name] = item
                    emit("container", job=job.name, trial=trial.name, **item)
            for name in live["networks"]:
                if name in inspected:
                    continue
                item = docker("network", "inspect", "--format", "{{.Internal}}", name)
                if item is not None:
                    inspected[name] = item
                    emit("network", job=job.name, trial=trial.name, name=name, internal=item == "true")
            result = trial / "result.json"
            exitfile = root / "commands" / f"{job.name}.exit"
            if result.is_file() and exitfile.is_file() and not any(live.values()):
                trial_id = json.loads(result.read_bytes())["id"]
                emit("cleaned", job=job.name, trial=trial.name, trial_id=trial_id, remaining=live)
                stopped.add(job.name)
                cases.add(re.sub(r"-retry-\d+$", "", job.name))
        time.sleep(2)
    emit("observer_finished", cases=sorted(cases))
    return 0 if len(cases) == 2 else 1


raise SystemExit(observe())
