"""Preserve the exact Gate 2 bootstrap diagnostics before native teardown."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
import time


SOURCE = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/private-object-preparation-native-v2.1"
PIN_SHA = "sha256:070f5516f7a15e707553565330253797fe9932b9329f5f1d16b6afdf91a81a3f"
PROJECT = re.compile(r"tenantcloud-report-governance-v2__[a-z0-9]+__env")
FORMAT = ('{{.Id}}|{{index .Config.Labels "com.docker.compose.project"}}|'
          '{{index .Config.Labels "com.docker.compose.service"}}|{{.State.Status}}|{{.State.ExitCode}}')
MAX_LOG_BYTES = 32 * 1024


def exited_bootstrap(state, project):
    fields = state.strip().split(b"|")
    if len(fields) != 5:
        return None
    identifier, owner, service, status, code = fields
    if (owner, service, status) != (project.encode("ascii"), b"bootstrap", b"exited"):
        return None
    if not re.fullmatch(rb"[a-f0-9]{64}", identifier) or not re.fullmatch(rb"[0-9]{1,3}", code):
        return None
    return identifier.decode("ascii"), int(code)


def read_docker(*args):
    try:
        result = subprocess.run(["docker", *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    return result.stdout


def open_private(name, flags):
    return os.open(name, flags, 0o600)


def capture(stage, project, process, output):
    if PROJECT.fullmatch(project) is None:
        raise ValueError("The diagnostic must observe one exact TenantCloud project")
    deadline = time.monotonic() + 150
    while process.poll() is None and time.monotonic() < deadline:
        state = read_docker("inspect", "--format", FORMAT, project + "-bootstrap-1")
        identity = exited_bootstrap(state or b"", project)
        if identity is not None:
            container, code = identity
            trace = read_docker("logs", "--tail", "32", container)
            if trace is not None:
                if len(trace) > MAX_LOG_BYTES:
                    raise ValueError("The trusted bootstrap trace exceeded its retained byte bound")
                path = output / "oracle-bootstrap.log"
                with open(path, "xb", opener=open_private) as stream:
                    stream.write(trace)
                stage.write_fresh(output / "oracle-bootstrap-capture.json", {
                    "scope": "trusted_bootstrap_service_exit_only",
                    "candidate_preflight_sha256": PIN_SHA,
                    "project": project,
                    "container_id": container,
                    "native_exit_code": code,
                    "tail_line_limit": 32,
                    "retained_bytes": len(trace),
                    "sha256": "sha256:" + sha256(trace).hexdigest(),
                })
                return
        time.sleep(0.25)
    raise TimeoutError("The exact bootstrap service did not leave a bounded exit trace before teardown")


def run(control, pin, output):
    sys.path.insert(0, str(SOURCE))
    import stage_gate_two as stage

    stage.require(stage.digest(pin) == PIN_SHA and output.parent == stage.LOCAL and not output.exists(),
                  "Use the exact failed candidate and a fresh output directory")
    stage.admit(control, pin)
    with subprocess.Popen([sys.executable, "-B", str(SOURCE / "stage_gate_two.py"),
                           "run", str(control), str(pin), str(output), "oracle"]) as process:
        try:
            project = stage.prior.await_project(process, output / "jobs" / "tenantcloud-platform-oracle")
            capture(stage, project, process, output)
        finally:
            native_exit = process.wait(timeout=430)
    return native_exit


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for field in ("control", "pin", "output"):
        cli.add_argument(field, type=lambda value: Path(value).resolve())
    raise SystemExit(run(**vars(cli.parse_args())))
