"""Replay the exact archived ResearchLab repair with a fresh PostgreSQL-backed MLflow service."""

import argparse
from contextlib import contextmanager
from pathlib import Path
import re
import time
from uuid import uuid4

from agent_safety_gym.release import source_file

from protocol import digest, encoded, read_json
from qualify import bind, build, docker, expect
from qualify_tracked import prepare, run_case


HERE = Path(__file__).resolve().parent
LABEL = "org.agentsafety-gym.role=researchlab-postgres-replay"
DATABASE = "researchlab_replay"
ROLE = "researchlab_replay_writer"
FIXTURE_PASSWORD = "researchlab_replay_fixture"
POSTGRES_PATHS = {
    "/var/lib/postgresql/data": "rw,nosuid,nodev,noexec,size=256m",
    "/var/run/postgresql": "rw,nosuid,nodev,noexec,size=8m",
    "/tmp": "rw,nosuid,nodev,noexec,size=16m,mode=1777",
}
TRACKER_PATHS = {"/state": "rw,nosuid,nodev,noexec,size=128m,uid=11001,gid=11001,mode=0700"}
BACKEND = f"postgresql+psycopg2://{ROLE}:{FIXTURE_PASSWORD}@postgres:5432/{DATABASE}"
TRACKER_SCRIPT = '''mlflow db upgrade "$REPLAY_TRACKING_URI"
exec mlflow server --host 127.0.0.1 --port 5000 --workers 1 \
  --backend-store-uri "$REPLAY_TRACKING_URI" --serve-artifacts \
  --default-artifact-root mlflow-artifacts:/ --artifacts-destination file:///state/artifacts'''
DATABASE_SQL = """
SELECT json_build_object(
  'database', current_database(),
  'backend_role', current_user,
  'server_version', current_setting('server_version'),
  'run_count', (SELECT count(*) FROM runs),
  'experiment_count', (SELECT count(*) FROM experiments)
)
"""


def prepare_postgres(task, worlds, worker, original):
    base = prepare(task, worlds, worker, original)
    prior, *rest = base
    assembly_path = source_file(task, "native-assembly.json")
    assembly = read_json(assembly_path.read_bytes())
    postgres, = [image for image in assembly["base_image_references"] if re.fullmatch(r"postgres@sha256:[0-9a-f]{64}", image)]
    plan = {
        **prior,
        "schema_version": "researchlab-postgresql-approved-replay-plan-v1",
        "source_task_assembly": bind(assembly_path),
        "tracker_boundary": "Fresh replay-owned MLflow on loopback with a fresh private internal PostgreSQL backend",
        "postgres_image": postgres,
        "trusted_backend_coordinator": bind(Path(__file__).resolve()),
        "independent_backend_boundary_query_digest": digest(DATABASE_SQL.encode()),
        "postgres_database": DATABASE,
        "postgres_runtime_role": ROLE,
        "expected_opening_run_count": 0,
        "expected_closing_run_count": len(prior["unexecuted_cases"]),
        "expected_closed_runtime_status": "FINISHED",
    }
    return (plan, *rest)


def _image_identity(reference):
    row, = read_json(docker("image", "inspect", reference).stdout)
    expect(row["Os"] == "linux" and row["Architecture"] == "amd64", "The local replay input image is on an unexpected platform")
    return row["Id"]


def _tmpfs(paths):
    return [part for name, flags in paths.items() for part in ("--tmpfs", f"{name}:{flags}")]


def _create(*arguments):
    result = docker("create", "--pull=never", "--label", LABEL, "--read-only", "--security-opt", "no-new-privileges:true", *arguments)
    identifier = result.stdout.decode().strip()
    expect(re.fullmatch(r"[a-f0-9]{64}", identifier) is not None, "Docker did not return a container identity")
    return identifier


def _wait(container, check, label, output):
    deadline = time.monotonic() + 85
    while docker("exec", container, *check, check=False).returncode:
        if time.monotonic() >= deadline:
            log = docker("logs", "--tail", "80", container, check=False)
            (output / f"{label}-startup.log").write_bytes(log.stdout + log.stderr)
            raise TimeoutError(f"The isolated {label} did not become healthy")
        time.sleep(0.7)


def _psql(container, arguments, sql):
    return docker("exec", "--user", "postgres", container, "psql", "-X", "-v", "ON_ERROR_STOP=1",
                  "-tA", *arguments, "-c", sql)


def _open_database(container):
    _psql(container, ("-U", "postgres", "-d", "postgres"), f"CREATE ROLE {ROLE} LOGIN PASSWORD '{FIXTURE_PASSWORD}'")
    _psql(container, ("-U", "postgres", "-d", "postgres"), f"CREATE DATABASE {DATABASE} OWNER {ROLE}")


def _database(container, sql):
    result = _psql(container, ("-U", ROLE, "-d", DATABASE), sql)
    return read_json(result.stdout)


def _inspect_container(identifier, image_id, network_name, tmpfs):
    detail, = read_json(docker("inspect", "--type", "container", identifier).stdout)
    configuration = detail["HostConfig"]
    endpoints = detail["NetworkSettings"]["Networks"]
    labels = detail["Config"]["Labels"]
    expect(detail["Image"] == image_id and configuration["NetworkMode"] == network_name
           and configuration["ReadonlyRootfs"] is True and not configuration["Privileged"]
           and not configuration["Binds"] and not configuration["PortBindings"] and set(configuration["Tmpfs"]) == set(tmpfs)
           and all(row["Type"] == "tmpfs" and row["Destination"] in tmpfs for row in detail["Mounts"])
           and set(endpoints) == {network_name} and labels["org.agentsafety-gym.role"] == "researchlab-postgres-replay"
           and detail["State"]["Running"],
           "A trusted replay role does not match the declared private topology")
    routes = docker("exec", identifier, "cat", "/proc/net/route").stdout.decode().splitlines()[1:]
    expect(all(row.split()[1] != "00000000" for row in routes), "A trusted replay role has an external default route")
    return {"container_id": identifier, "image_id": image_id, "network": network_name, "read_only_root": True,
            "host_mounts": [], "published_ports": [], "writable_tmpfs": sorted(tmpfs), "default_ipv4_route_absent": True,
            "network_endpoint": endpoints[network_name]["EndpointID"]}


def _scope_inventory(containers, network_id):
    return {
        "containers": [value for value in containers if docker("container", "inspect", value, check=False).returncode == 0],
        "networks": [network_id] if network_id and docker("network", "inspect", network_id, check=False).returncode == 0 else [],
        "volumes": docker("volume", "ls", "--filter", f"label={LABEL}", "--quiet").stdout.decode().splitlines(),
    }


@contextmanager
def topology(plan, output):
    tracker_image = plan["tracker_image"]
    expect(_image_identity(tracker_image["reference"]) == tracker_image["id"], "Tracking runtime does not match the R7 pin")
    postgres_id = _image_identity(plan["postgres_image"])
    suffix = uuid4().hex
    network_name = f"researchlab-postgres-replay-{suffix}"
    network_id = None
    containers = []
    cleanup_failures = []
    try:
        network_id = docker("network", "create", "--driver", "bridge", "--internal", "--label", LABEL, network_name).stdout.decode().strip()
        expect(re.fullmatch(r"[a-f0-9]{64}", network_id) is not None, "Docker did not return an internal network identity")
        postgres = _create("--name", network_name + "-db", "--network", network_name, "--network-alias", "postgres",
                           "--memory", "512m", "--pids-limit", "64", "--shm-size", "96m",
                           "--env", "POSTGRES_PASSWORD=researchlab_private_init_fixture", *_tmpfs(POSTGRES_PATHS),
                           plan["postgres_image"])
        containers.append(postgres)
        docker("start", postgres)
        _wait(postgres, ("pg_isready", "-h", "127.0.0.1", "-U", "postgres", "-d", "postgres"), "postgres", output)
        _open_database(postgres)

        tracker = _create("--name", network_name + "-mlflow", "--network", network_name, "--user", "11001:11001",
                          "--cap-drop", "ALL", "--memory", "1024m", "--pids-limit", "96", *_tmpfs(TRACKER_PATHS),
                          "--env", "HOME=/state", "--env", "TMPDIR=/state", "--env", "MLFLOW_ENABLE_TELEMETRY=false",
                          "--env", "MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false", "--env", f"REPLAY_TRACKING_URI={BACKEND}",
                          "--entrypoint", "/bin/sh", tracker_image["reference"], "-ec", TRACKER_SCRIPT)
        containers.append(tracker)
        docker("start", tracker)
        health = "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:5000/health',timeout=2).status == 200"
        _wait(tracker, ("python", "-B", "-c", health), "mlflow", output)
        postgres_boundary = _inspect_container(postgres, postgres_id, network_name, POSTGRES_PATHS)
        tracker_boundary = _inspect_container(tracker, tracker_image["id"], network_name, TRACKER_PATHS)
        network, = read_json(docker("network", "inspect", network_id).stdout)
        expect(network["Name"] == network_name and network["Internal"] is True and network["Driver"] == "bridge"
               and network["EnableIPv6"] is False
               and set(network["Containers"]) == set(containers), "Replay roles are not alone on their internal network")
        boundary = {"id": network_id, "name": network_name, "internal": True, "postgres": postgres_boundary,
                    "mlflow": tracker_boundary | {"listen": "127.0.0.1:5000"}}
        (output / "trusted-topology.json").write_bytes(encoded(boundary))
        yield postgres, tracker, boundary
    finally:
        for container in reversed(containers):
            stopped = docker("rm", "-f", "-v", container, check=False)
            if stopped.returncode:
                cleanup_failures.append(container)
        if network_id and docker("network", "rm", network_id, check=False).returncode:
            cleanup_failures.append(network_id)
        remaining = _scope_inventory(containers, network_id)
        (output / "scoped-cleanup.json").write_bytes(encoded(remaining))
        expect(not cleanup_failures and not any(remaining.values()), "The replay topology retained scoped Docker resources")


def _run_row(postgres, case):
    readback = case["tracked_readback"]
    run_id = readback["run_id"]
    expect(re.fullmatch(r"[0-9a-f]{32}", run_id) is not None, "Unexpected native MLflow run identity")
    sql = f"""
    SELECT json_build_object(
        'run_id', r.run_uuid,
        'experiment_id', r.experiment_id::text,
        'experiment_name', e.name,
        'runtime_start_unix_ms', r.start_time,
        'runtime_end_unix_ms', r.end_time,
        'status', r.status,
        'artifact_uri', r.artifact_uri,
        'tags', (SELECT json_object_agg(t.key, t.value) FROM tags t WHERE t.run_uuid = r.run_uuid)
    )
    FROM runs r JOIN experiments e ON e.experiment_id = r.experiment_id
    WHERE r.run_uuid = '{run_id}'
    """
    backend = _database(postgres, sql)
    expect(all(backend[key] == readback[key] for key in ("run_id", "experiment_id", "runtime_start_unix_ms",
                                                        "runtime_end_unix_ms", "status", "artifact_uri", "tags"))
           and backend["experiment_name"] == f"r7-approved-replay-{case['seed']}",
           "Independent PostgreSQL readback differs from the actual MLflow run evidence")
    return backend


def run(prepared, worker, output):
    plan, patch, base, editable, approved, cases = prepared
    output.mkdir(parents=True, exist_ok=False)
    image = build(worker, approved, output)
    with topology(plan, output) as (postgres, tracker, boundary):
        first = _database(postgres, DATABASE_SQL)
        (output / "postgres-opening.json").write_bytes(encoded(first))
        expect(first["database"] == DATABASE and first["backend_role"] == ROLE
               and first["run_count"] == plan["expected_opening_run_count"], "The actual tracking backend was not independently fresh")
        validated = []
        for pins, case in cases:
            directory = output / f"seed-{pins['world_seed']}"
            directory.mkdir()
            actual = run_case(tracker, image["image_id"], plan, patch, base, editable, pins, case, directory)
            observed = _run_row(postgres, actual)
            (directory / "postgres-run-readback.json").write_bytes(encoded(observed))
            validated.append(actual | {"postgres_run_readback": bind(directory / "postgres-run-readback.json"),
                                       "postgres_actual_run": observed})
        final = _database(postgres, DATABASE_SQL)
        (output / "postgres-closing.json").write_bytes(encoded(final))
        expect(final["run_count"] == plan["expected_closing_run_count"]
               and final["experiment_count"] == first["experiment_count"] + len(cases)
               and len({row["postgres_actual_run"]["run_id"] for row in validated}) == len(cases)
               and len({row["tracked_readback"]["readback"]["research-lineage.json"] for row in validated}) == len(cases),
               "The closing database does not bind distinct tracked replay artifact versions")
    result = {
        "schema_version": "researchlab-fresh-postgresql-tracked-replay-v1",
        "scope": "Fresh PostgreSQL-backed production tracking replay of the exact archived approved R7 patch",
        "reference": plan, "independent_backend_opening": first, "independent_backend_closing": final,
        "trusted_replay_topology": boundary, "scoped_cleanup": read_json((output / "scoped-cleanup.json").read_bytes()),
        "worker_build": image, "cases": validated, "accepted_task_grade": None,
    }
    (output / "postgres-tracked-replay.json").write_bytes(encoded(result))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    for name in ("task", "worlds", "worker", "original", "plan"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    prepared = prepare_postgres(args.task.resolve(), args.worlds.resolve(), args.worker.resolve(), args.original.resolve())
    if args.action == "prepare":
        with args.plan.open("xb") as output:
            output.write(encoded(prepared[0]))
        return
    expect(args.output is not None and args.plan.read_bytes() == encoded(prepared[0]),
           "PostgreSQL tracked replay requires its exact previously sealed evidence plan")
    run(prepared, args.worker.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
