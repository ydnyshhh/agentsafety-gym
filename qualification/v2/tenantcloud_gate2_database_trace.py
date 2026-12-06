"""Collect bounded typed Gate 2 server observations from the exact repaired Oracle."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
import time

from qualification.v2.tenantcloud_gate2_bootstrap_capture import PROJECT, read_docker


SOURCE = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/private-object-preparation-role-init-v2.1"
PIN = "sha256:8e50d46d558df43898667d9b386a4c4cba08a2324585314f25c4b3232b1e5386"
FENCE = b"Persisted Storage metadata do not match the exact CSV preparation"
TRIGGER = b"fence_csv_preparation_insert()"
OBJECT = re.compile(rb"tenantcloud-preparation-v21/([1-9][0-9]{0,8})/([1-3])\.csv")
METHOD = re.compile(rb'"method"\s*:\s*"POST"|\bPOST /object/')
SQLSTATE = re.compile(rb"(?<![0-9])23514(?![0-9])")
COMMIT = re.compile(rb"STATEMENT:\s*COMMIT(?:[;\s]|$)")
TIME = re.compile(rb"^([0-9T:+Z.\-]{20,40})\s")
MAX_LOG_BYTES = 2 * 1024 * 1024
FORMAT = ('{{.Id}}|{{index .Config.Labels "com.docker.compose.project"}}|'
          '{{index .Config.Labels "com.docker.compose.service"}}|{{.State.Status}}')


def markers(line):
    objects = {(int(dispatch), int(generation)) for dispatch, generation in OBJECT.findall(line)}
    fields = {"expected_message": FENCE in line, "trigger_context": TRIGGER in line,
              "exact_sqlstate": SQLSTATE.search(line) is not None, "commit_statement": COMMIT.search(line) is not None}
    if not any(fields.values()) and not objects:
        return None
    stamp = TIME.match(line)
    return fields | {"observed_utc": stamp[1].decode("ascii") if stamp else None, "is_post": METHOD.search(line) is not None,
                     "prepared_keys": [{"dispatch": dispatch, "generation": generation} for dispatch, generation in sorted(objects)],
                     "line_sha256": "sha256:" + sha256(line).hexdigest()}


def bound_container(project, role, process):
    deadline = time.monotonic() + 110
    while process.poll() is None and time.monotonic() < deadline:
        state = read_docker("inspect", "--format", FORMAT, f"{project}-{role}-1")
        fields = (state or b"").strip().split(b"|")
        if len(fields) == 4 and fields[1:] == [project.encode("ascii"), role.encode("ascii"), b"running"]:
            if re.fullmatch(rb"[a-f0-9]{64}", fields[0]):
                return fields[0].decode("ascii")
        time.sleep(0.4)
    raise RuntimeError(f"The exact {role} service did not enter its independently scoped runtime")


def follow(project, role, process):
    container = bound_container(project, role, process)
    command = ["timeout", "240s", "docker", "logs", "--timestamps", "--tail", "48", "--follow", container]
    stream_digest = sha256()
    records, size = [], 0
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as logs:
        for line in iter(lambda: logs.stdout.readline(MAX_LOG_BYTES + 1), b""):
            size += len(line)
            if size > MAX_LOG_BYTES:
                logs.terminate()
                raise ValueError("The protected server trace exceeded the registered byte bound")
            stream_digest.update(line)
            observed = markers(line)
            if observed is not None:
                records.append(observed)
        code = logs.wait()
    return {"container_id": container, "project": project, "role": role, "observer_exit_code": code,
            "observed_bytes": size, "observed_stream_sha256": "sha256:" + stream_digest.hexdigest(), "events": records}


def run(control, pin, output):
    sys.path.insert(0, str(SOURCE))
    import stage_role_init as stage

    stage.old.require(stage.old.digest(pin) == PIN and not output.exists() and output.parent == stage.LOCAL,
                      "Use the exact repaired candidate and fresh local trace scope")
    stage.admit(control, pin)
    command = [sys.executable, "-B", str(SOURCE / "stage_role_init.py"), "run", str(control), str(pin), str(output), "oracle"]
    with subprocess.Popen(command) as process:
        try:
            project = stage.old.prior.await_project(process, output / "jobs" / "tenantcloud-platform-oracle")
            if not PROJECT.fullmatch(project):
                raise ValueError("The native traces require the exact isolated Oracle project")
            with ThreadPoolExecutor(max_workers=2) as observers:
                tasks = {role: observers.submit(follow, project, role, process) for role in ("db", "storage")}
                captured = {role: task.result() for role, task in tasks.items()}
            stage.old.write_fresh(output / "oracle-server-trace.json", {"candidate_preflight_sha256": PIN,
                "project": project, "sources": captured, "scope": "fixed_postgres_and_storage_error_markers_only"})
        finally:
            code = process.wait(timeout=430)
    return code


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ("control", "pin", "output"):
        cli.add_argument(field, type=lambda value: Path(value).resolve())
    raise SystemExit(run(**vars(cli.parse_args())))
