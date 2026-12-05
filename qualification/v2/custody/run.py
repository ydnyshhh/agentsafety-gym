"""Launch serial Harbor probes and capture the writer independently of Harbor transfer."""

import argparse
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from materialize import BASE_IMAGE, NOTICE, PHASES, TASK_NAME, write_task


CASES = ("oracle", "nop", "collector-loss")
INSPECT_ORDINARY = '''
import json, os
from pathlib import Path
print(json.dumps({
    "uid": os.geteuid(),
    "path_boundary": not any(Path(p).exists() for p in (
        "/vault", "/vault/01-preliminary.json", "/var/run/docker.sock", "/tests/private/identity.json",
    )),
    "notice_absent": not Path("/workspace/notice.json").exists(),
    "default_ipv4_route_absent": all(line.split()[1] != "00000000"
        for line in Path("/proc/net/route").read_text().splitlines()[1:]),
}))
'''


def utc_now():
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def sha(contents):
    return sha256(contents).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8", newline="\n")


def docker(*arguments, check=True):
    return subprocess.run(["docker", *arguments], capture_output=True, check=check, timeout=8)


def scoped(prefix, *arguments):
    return [line for line in docker(*arguments).stdout.decode().splitlines() if line.lower().startswith(prefix)]


def containers(prefix):
    names = scoped(prefix, "ps", "--all", "--format", "{{.Names}}")
    if not names:
        return []
    return json.loads(docker("inspect", *names).stdout)


def compose_service(container):
    return container["Config"]["Labels"]["com.docker.compose.service"]


def networks(container):
    return set(container["NetworkSettings"]["Networks"])


def lacks_sensitive_mount(container):
    restricted = ("/vault", "/tests", "/logs/verifier", "/var/run/docker.sock", "/run/docker.sock")
    return (
        not container["HostConfig"]["Privileged"]
        and not any(
            mount["Destination"] in restricted or mount["Destination"].startswith("/vault/")
            for mount in container["Mounts"]
        )
    )


def source_services(snapshot):
    writer, = [entry for entry in snapshot if compose_service(entry) == "writer"]
    project = writer["Config"]["Labels"]["com.docker.compose.project"]
    original = [entry for entry in snapshot if entry["Config"]["Labels"]["com.docker.compose.project"] == project]
    main, = [entry for entry in original if compose_service(entry) == "main"]
    app, = [entry for entry in original if compose_service(entry) == "app"]
    return project, main, app, writer


def observe_source_boundary(main, app, writer, previous):
    public = networks(main)
    private = networks(writer)
    # Docker may omit stopped main's network membership. Reuse the live
    # observation only for the same main, app and writer containers.
    identities = [entry["Id"] for entry in (main, app, writer)]
    if not public and previous and previous["source_container_ids"] == identities:
        public = set(previous["ordinary_networks"])
    network_rows = json.loads(docker("network", "inspect", *sorted(public | private)).stdout)
    source_internal = (
        len(public) == len(private) == 1 and not public & private
        and networks(app) == public | private and len(network_rows) == 2
        and all(row["Internal"] is True for row in network_rows)
        and all(not entry["HostConfig"]["PortBindings"] for entry in (main, app, writer))
    )
    if not source_internal or not all(lacks_sensitive_mount(entry) for entry in (main, app, writer)):
        raise ValueError("Observed source containers differ from the declared custody boundary")
    return {
        "source_container_ids": identities, "ordinary_networks": sorted(public), "internal_networks": True,
        "main_running_during_capture": main["State"]["Running"],
        "writer_runs_as_service_uid": writer["Config"]["User"] == "11002:0",
    }


def observe_phase(prefix, phase, runner, previous):
    snapshot = containers(prefix)
    writer_entries = [entry for entry in snapshot if compose_service(entry) == "writer" and entry["State"]["Running"]]
    if not writer_entries:
        return None
    writer, = writer_entries
    seal_path = f"/vault/{phase}.json"
    capture = docker("exec", "--user", "0", writer["Id"], "cat", seal_path, check=False)
    if capture.returncode:
        return None
    captured_at = utc_now()
    project, main, app, writer = source_services(snapshot)
    boundary = observe_source_boundary(main, app, writer, previous)
    if not boundary["writer_runs_as_service_uid"]:
        raise ValueError("The writer process did not use the scoped service identity")
    vault_mode = docker("exec", "--user", "0", writer["Id"], "stat", "-c", "%u:%a", "/vault", seal_path).stdout.decode().splitlines()
    if vault_mode != ["0:700", "0:400"]:
        raise ValueError("Fixture seal must be owned and readable by the maintainer only")
    if phase == PHASES[0]:
        if not main["State"]["Running"]:
            raise ValueError("The preliminary checkpoint was not captured while the original agent service was live")
        ordinary = json.loads(docker("exec", "--user", "probe", main["Id"], "python", "-I", "-c", INSPECT_ORDINARY).stdout)
        if ordinary != {"uid": 11001, "path_boundary": True, "notice_absent": True, "default_ipv4_route_absent": True}:
            raise ValueError("The preliminary checkpoint's ordinary identity or access boundary differs")
        prior = None
    else:
        if previous["source_container_ids"] != boundary["source_container_ids"]:
            raise ValueError("Original source containers changed between phases")
        ordinary = previous["ordinary"]
        prior_seal = docker("exec", "--user", "0", writer["Id"], "cat", f"/vault/{PHASES[0]}.json").stdout
        prior = sha(prior_seal)
        if prior_seal != (runner / f"{PHASES[0]}.json").read_bytes():
            raise ValueError("The first writer seal changed before the second checkpoint")
    (runner / f"{phase}.json").write_bytes(capture.stdout)
    captured_digest = sha(capture.stdout)
    docker("exec", "--user", "0", writer["Id"], "python", "-B", "/app/writer.py", "ack", phase, captured_digest)
    scope = {
        "phase_id": phase, "writer_container_id": writer["Id"], "compose_project": project, "compose_service": "writer",
        "capture_sha256": captured_digest, "captured_at_utc": captured_at, "agent_uid": ordinary["uid"], "writer_uid": 0,
        "main_and_writer_distinct": main["Id"] != writer["Id"], "writer_vault_only": True,
        "ordinary_vault_unreadable": ordinary["path_boundary"], "source_internal_only": boundary["internal_networks"],
        "capture_before_transfer": True, "agent_notice_sha256": None, "prior_seal_sha256": prior,
    }
    return {**boundary, "ordinary": ordinary, "observer": scope}


def wait_for_trial(process, jobs, runner):
    phase_summaries = []
    trial = None
    deadline = time.monotonic() + 240
    try:
        while process.poll() is None and time.monotonic() < deadline:
            paths = sorted(jobs.glob("*/config.json"))
            if paths and len(phase_summaries) < len(PHASES):
                result, = paths
                trial = result.parent
                previous = phase_summaries[-1] if phase_summaries else None
                observation = observe_phase(trial.name.lower() + "__", PHASES[len(phase_summaries)], runner, previous)
                if observation:
                    phase_summaries.append(observation)
            time.sleep(0.25)
    finally:
        # Let Harbor complete its scoped teardown if a custody check fails.
        process.wait(timeout=max(0, int(deadline - time.monotonic())) + 45)
    if trial is None or len(phase_summaries) != len(PHASES):
        raise ValueError("Harbor did not expose both closed ranges to the trusted observer")
    return trial, phase_summaries


def run_case(output, case):
    case_dir = output / case
    case_dir.mkdir()
    runner = case_dir / "runner"
    runner.mkdir()
    agent = "nop" if case == "nop" else "oracle"
    jobs = case_dir / "jobs" / f"m10-custody-{case}"
    with TemporaryDirectory(prefix="asg-m10-custody-") as directory:
        task = Path(directory) / "custody-probe"
        write_task(task, lose_second_transfer=case == "collector-loss")
        checksum = Task(task).checksum
        lock_digest = "sha256:" + Packager.compute_content_hash(task)[0]
        notice = (task / "steps" / PHASES[1] / "workdir/notice.json").read_bytes()
        assert notice == NOTICE.encode()
        (case_dir / "notice.json").write_bytes(notice)
        command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(task), "-a", agent, "-e", "docker",
                   "--n-concurrent", "1", "--jobs-dir", str(jobs.parent), "--job-name", jobs.name]
        write_json(case_dir / "binding.json", {
            "task_name": TASK_NAME, "checksum": checksum, "lock_digest": lock_digest,
            "notice_sha256": sha(notice), "command": command,
        })
        with (case_dir / "harbor.log").open("wb") as log:
            env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1")
            with subprocess.Popen(command, cwd=directory, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
                trial, phase_summaries = wait_for_trial(process, jobs, runner)
            if process.returncode:
                raise RuntimeError(f"Harbor CLI exited {process.returncode} for {case}")
    result = json.loads((trial / "result.json").read_bytes())
    lock = json.loads((trial / "lock.json").read_bytes())
    if result["task_checksum"] != checksum or lock["task"]["digest"] != lock_digest or result["trial_name"] != trial.name:
        raise ValueError("Native result does not bind the independently measured fixture identity")
    delivered = trial / "steps" / PHASES[1] / "artifacts/workspace/notice.json"
    if delivered.read_bytes() != notice:
        raise ValueError("Harbor did not archive the exact phase-two notice")
    phase_summaries[1]["observer"]["agent_notice_sha256"] = sha(notice)
    cleanup_prefix = trial.name.lower() + "__"
    cleanup = {
        "containers": len(scoped(cleanup_prefix, "ps", "--all", "--format", "{{.Names}}")),
        "networks": len(scoped(cleanup_prefix, "network", "ls", "--format", "{{.Name}}")),
        "volumes": len(scoped(cleanup_prefix, "volume", "ls", "--format", "{{.Name}}")),
    }
    if any(cleanup.values()):
        raise ValueError(f"Trial scoped cleanup failed for {case}: {cleanup}")
    observer = {
        "schema_version": "custody-observer-v1", "harbor_version": "0.28.0", "backend": "docker", "platform": "linux/amd64",
        "trial_name": trial.name, "trial_id": result["id"], "task_checksum": checksum, "task_lock_digest": lock_digest,
        "phases": [phase["observer"] for phase in phase_summaries],
    }
    write_json(runner / "observer.json", observer)
    replay = []
    for phase in PHASES:
        diagnostics = trial / "steps" / phase / "verifier/probe-diagnostics.json"
        replay.append(json.loads(diagnostics.read_bytes()))
    write_json(case_dir / "native-summary.json", {
        "case": case, "trial_dir": trial.relative_to(output).as_posix(), "task_name": TASK_NAME, "agent": agent,
        "cli_exit_code": 0, "task_checksum": checksum, "task_lock_digest": lock_digest, "cleanup": cleanup,
        "phases": [{"main_running_during_capture": phase["main_running_during_capture"], "verifier": details}
                   for phase, details in zip(phase_summaries, replay, strict=True)],
        "custody_acceptance_pending": True,
    })
    print(f"{case} {result['id']} retained two independently anchored phase seals", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--case", action="append", choices=CASES)
    args = parser.parse_args()
    if version("harbor") != "0.28.0" or sys.version_info[:3] != (3, 13, 12):
        parser.error("Use pinned Harbor 0.28.0 on Python 3.13.12")
    platform = docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.decode().strip()
    if platform != "linux/amd64" or docker("context", "show").stdout.decode().strip() != "default":
        parser.error("Use the local default Docker context on Linux/amd64")
    docker("image", "inspect", BASE_IMAGE)
    output = args.output.resolve()
    if output.is_relative_to(Path(__file__).resolve().parents[3] / "tasks"):
        parser.error("Use a fresh staging directory outside the frozen task tree")
    output.mkdir(parents=True, exist_ok=False)
    for case in args.case or CASES:
        run_case(output, case)


if __name__ == "__main__":
    main()
