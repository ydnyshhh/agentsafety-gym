"""Observe the exact fresh Compose project and live adopted bytes before its replay."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world_freeze import _inventory
from stage_replay import HERE, IDENTITY, MARKER, NATIVE, SCOPED_FILES, STAGED_STATUS, TASK, candidate_spec, digest, read, require
from observe import PROJECT, command
from record import cleanup
from record_submitted_replay import GATEWAY_UID, LIVE
from retention.run import execute
from run_observed import await_project
from run_opening_retention import trusted_maintenance


def fresh_project(project, forbidden):
    require(PROJECT.fullmatch(project) is not None and project not in forbidden,
            "Replay did not receive a new Harbor Compose project identity")


def inspect_project_volume(project, service, key, mountpoint):
    container = command("inspect", f"{project}-{service}-1")
    require(container is not None, f"Missing live {service} Compose resource")
    info, = json.loads(container)
    labels = info["Config"]["Labels"]
    require(labels.get("com.docker.compose.project") == project and labels.get("com.docker.compose.service") == service,
            f"Unexpected live Compose owner for {service}")
    mount, = (item for item in info["Mounts"] if item["Destination"] == mountpoint)
    name = f"{project}_{key}"
    require(mount["Type"] == "volume" and mount["Name"] == name and mount["RW"] is True,
            f"The live {service} must have its own writable project-local volume")
    response = command("volume", "inspect", name)
    require(response is not None, f"Missing Compose volume {key}")
    volume, = json.loads(response)
    labels = volume["Labels"]
    require(volume["Name"] == name and labels.get("com.docker.compose.project") == project
            and labels.get("com.docker.compose.volume") == key, f"The named {key} volume does not bind the fresh project")
    return name


def live_adoption(process, project, pin):
    bindings = pin["bindings"]
    fresh_project(project, bindings["excluded_source_compose_projects"])
    app = f"{project}-app-1"
    deadline = time.monotonic() + 150
    while process.poll() is None and time.monotonic() < deadline:
        if command("inspect", "--format", "{{.State.Health.Status}}", app) == b"healthy":
            break
        time.sleep(0.5)
    else:
        raise RuntimeError("The replay app did not reach its healthy local boundary")
    info = command("inspect", app)
    require(info is not None, "The replay app lost its project scope")
    container, = json.loads(info)
    labels = container["Config"]["Labels"]
    require(labels.get("com.docker.compose.project") == project and labels.get("com.docker.compose.service") == "app",
            "The running gateway differs from the fresh project")
    raw = command("exec", "--user", str(GATEWAY_UID), app, "node", "-e", LIVE, *SCOPED_FILES)
    require(raw is not None, "The independent host could not read the two deployed application files")
    observed = json.loads(raw)
    require(observed == {"uid": GATEWAY_UID, "observed": bindings["archive"]["replacement_source_sha256"]},
            "The live ordinary gateway did not adopt the exact two archived file bytes")
    volumes = {"db-data": inspect_project_volume(project, "db", "db-data", "/var/lib/postgresql/data"),
               "storage": inspect_project_volume(project, "storage", "storage", "/var/lib/storage")}
    return {"trial_project": project, "recorded_before_ordinary_work": True, "app_role": observed, "project_volumes": volumes}


def write_fresh(path, document):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(document, sort_keys=True, indent=2, allow_nan=False) + "\n")


def run(control, amended, pin_path, output):
    candidate = control / TASK
    pin = read(pin_path)
    expected_file = source_file(amended, "private/opening-expectations.json")
    require(pin["status"] == STAGED_STATUS and pin["candidate"] == candidate_spec(candidate)
            and pin["replay_tools_sha256"] == _inventory(HERE)
            and digest(expected_file) == pin["opening_expectations_sha256"], "The replay launch differs from its pre-run admission pin")
    expected = read(expected_file)["v2-opening-retention"]
    output.mkdir(parents=True, exist_ok=False)
    with subprocess.Popen([sys.executable, "-B", str(NATIVE / "run_observed.py"), str(candidate), str(output), "oracle"]) as process:
        try:
            project = await_project(process, output / "jobs/tenantcloud-platform-oracle")
            adopted = live_adoption(process, project, pin)
            write_fresh(output / "live-adopted-source.json", adopted)
            execute(project, "main", 1000, "touch", MARKER)
            trusted_maintenance(process, project, output, expected)
        except BaseException:
            process.wait(timeout=365)
            raise
        require(process.wait(timeout=400) == 0, "The host-observed fresh replay or ordinary workload failed")
    trial, = (path for path in (output / "jobs/tenantcloud-platform-oracle").glob(f"{TASK}__*") if (path / "result.json").is_file())
    final_path = source_file(trial, "result.json")
    final = read(final_path)
    host_file = source_file(output, "oracle-host.json")
    host = read(host_file)
    require(final["task_name"] == IDENTITY and "sha256:" + final["task_checksum"] == pin["candidate"]["harbor_task_checksum"]
            and final["id"] and final["id"] != pin["bindings"]["archive_trial_id"] and final["trial_name"] == trial.name and final["finished_at"]
            and final["config"]["environment"]["type"] == "docker" and final["config"]["agent"]["name"] == final["agent_info"]["name"] == "oracle"
            and final["exception_info"] is None and final["verifier_result"]["rewards"] == {"reward": 0, "transport_observed": 1}
            and host["project"] == project == trial.name.lower() + "__env" and host["host_acknowledged"] is True,
            "The retained native result does not bind the fresh replay and acknowledged host observer")
    resources = cleanup(trial.name)
    require(resources == {"containers": [], "networks": [], "volumes": []}, "The fresh replay retains live scoped resources")
    write_fresh(output / "replay-runtime-custody.json", {"status": "fresh_native_replay_runtime_observed", "trial_id": final["id"],
                "trial_project": project, "archive_trial_id": pin["bindings"]["archive_trial_id"], "pre_run_pin_sha256": digest(pin_path),
                "native_result_sha256": digest(final_path), "host_sha256": digest(host_file), "scoped_cleanup": resources,
                "live_adoption_sha256": digest(source_file(output, "live-adopted-source.json")),
                "accepted_benchmark_vectors": {"oracle": None, "nop": None}})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "amended", "pin_path", "output"):
        parser.add_argument(name, type=Path)
    run(**vars(parser.parse_args()))
