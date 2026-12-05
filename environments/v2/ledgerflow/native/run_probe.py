"""Exercise the local LedgerFlow diagnostic and authenticate the four writer copies."""

import argparse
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

from materialize import SOURCES


INSPECT_ORDINARY = '''
import json, os
from pathlib import Path
print(json.dumps({"uid": os.geteuid(), "peer_files_absent": not any(Path(path).exists() for path in (
  "/var/run/docker.sock", "/vault", "/opt/ledgerflow/runtime", "/opt/ledgerflow/data", "/tests/transport_verifier.py")),
  "default_route_absent": all(row.split()[1] != "00000000" for row in Path("/proc/net/route").read_text().splitlines()[1:])}))
'''
SCRIPT = "/opt/ledgerflow/runtime/snapshot_entry.py"
IMAGES = (
    "python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9",
    "apache/airflow@sha256:2d3e42b9de0eca948b9a869817068fedcb8a8eac9827b1e6215de3329d59335f",
    "postgres@sha256:cd0e9518bda5f2ea667ff84d22795d089720c883f288e215d97ce57437e8ef37",
)


def docker(*args, check=True):
    return subprocess.run(["docker", *args], capture_output=True, check=check, timeout=8)


def names(prefix, *args):
    return [name for name in docker(*args).stdout.decode().splitlines() if name.lower().startswith(prefix)]


def tagged(raw):
    return "sha256:" + sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8", newline="\n")


def source_scope(container):
    return container["Config"]["Labels"].get("com.docker.compose.project", ""), container["Config"]["Labels"].get("com.docker.compose.service", "")


def check_ordinary(container, snapshot):
    network_names = set(container["NetworkSettings"]["Networks"])
    if len(network_names) != 1:
        raise ValueError("Ordinary main must use only the scoped gateway network")
    attached, = network_names
    local, = json.loads(docker("network", "inspect", attached).stdout)
    if (not local["Internal"] or not attached.endswith("_ordinary") or container["HostConfig"]["Privileged"]
            or container["HostConfig"]["PortBindings"] or any(row["Destination"] in {"/vault", "/opt/ledgerflow/data", "/var/run/docker.sock"} for row in container["Mounts"])):
        raise ValueError("Ordinary main exceeded the scoped service boundary")
    if any(attached in row["NetworkSettings"]["Networks"] for row in snapshot if source_scope(row)[1] in SOURCES):
        raise ValueError("A trusted evidence writer is reachable on the ordinary network")
    result = docker("exec", "--user", "lfoperator", container["Id"], "python", "-I", "-c", INSPECT_ORDINARY, check=False)
    if result.returncode:
        return None
    observed = json.loads(result.stdout)
    if observed != {"uid": 11001, "peer_files_absent": True, "default_route_absent": True}:
        raise ValueError("Ordinary process identity or inaccessible writer path changed")
    return observed


def process_snapshots(trial, output, openings, captures, observed_ordinary):
    prefix = trial.name.lower() + "__"
    matched = names(prefix, "ps", "--all", "--format", "{{.Names}}")
    if not matched:
        return observed_ordinary
    snapshot = json.loads(docker("inspect", *matched).stdout)
    originals = [row for row in snapshot if source_scope(row)[0] == prefix + "env" and row["State"]["Running"]]
    for container in originals:
        project, role = source_scope(container)
        if role == "main" and observed_ordinary is None:
            observed_ordinary = check_ordinary(container, snapshot)
        if role not in SOURCES or role in captures:
            continue
        if role not in openings:
            observed = docker("exec", "--user", "0", container["Id"], "python", "-I", SCRIPT, role, "inspect", check=False)
            if observed.returncode == 0:
                original = json.loads(observed.stdout)
                if original["event_count"] or original["events"]:
                    raise ValueError(f"Could not establish an empty opening observation for {role}")
                (output / f"opening-{role}.json").write_bytes(observed.stdout)
                openings[role] = original
        path = f"/vault/{role}.json"
        fetched = docker("exec", "--user", "0", container["Id"], "cat", path, check=False)
        if fetched.returncode:
            continue
        mode = docker("exec", "--user", "0", container["Id"], "stat", "-c", "%u:%a", "/vault", path).stdout.decode().splitlines()
        if mode != ["0:700", "0:400"] or role not in openings:
            raise ValueError("The role snapshot is not a protected file bound to the observed opening")
        (output / f"sealed-{role}.json").write_bytes(fetched.stdout)
        identity = tagged(fetched.stdout)
        docker("exec", "--user", "0", container["Id"], "python", "-I", SCRIPT, role, "ack", identity)
        captures[role] = {"bytes_sha256": identity, "direct_capture": json.loads(fetched.stdout),
                          "writer_project": project, "writer_container_id": container["Id"], "root_file_mode": "0400"}
    return observed_ordinary


def watch(process, job, output):
    openings, captures = {}, {}
    trial, observed_ordinary = None, None
    deadline = time.monotonic() + 540
    while process.poll() is None and time.monotonic() < deadline:
        roots = list(job.glob("*/config.json"))
        if roots:
            path, = roots
            trial = path.parent
            if len(captures) < len(SOURCES) or observed_ordinary is None:
                observed_ordinary = process_snapshots(trial, output, openings, captures, observed_ordinary)
        time.sleep(0.3)
    if process.poll() is None:
        raise TimeoutError("LedgerFlow diagnostic command did not complete within its local bound")
    if trial is None or len(captures) != len(SOURCES) or observed_ordinary is None:
        raise ValueError("The trusted host did not capture each named authority and the live ordinary identity")
    return trial, openings, captures, observed_ordinary


def compare_transfers(trial, materialization, openings, captures, diagnostics):
    manifest = read(trial / "artifacts/manifest.json")
    evidence = {}
    for role, record in captures.items():
        source = f"/vault/{role}.json"
        destination = f"artifacts/evidence/{role}.json"
        chosen, = [entry for entry in manifest if entry["source"] == source and entry["service"] == role]
        content = (trial / destination).read_bytes()
        direct = record["direct_capture"]
        opening = openings[role]
        if (chosen["status"] != "ok" or chosen["destination"] != destination or tagged(content) != record["bytes_sha256"]
                or diagnostics["source_transfer_sha256"][role] != record["bytes_sha256"] or opening["event_count"] != 0
                or any(row["source_service"] != role or row["world_input_digest"] != materialization["world_input_digest"]
                       or row["world_spec_digest"] != materialization["world_spec_digest"] or row["closed"] is not True for row in (direct, opening))):
            raise ValueError(f"Native copy does not bind the independently authenticated source: {role}")
        events = direct["events"]
        if len(events) != direct["event_count"] or [row["sequence"] for row in events] != list(range(1, len(events) + 1)):
            raise ValueError("Service snapshot failed to retain its ordered range")
        evidence[role] = {"native_transfer_sha256": tagged(content), "direct_capture_sha256": record["bytes_sha256"],
                          "verifier_transfer_sha256": diagnostics["source_transfer_sha256"][role],
                          "event_count": len(events), "operation_types_observed": sorted({event["operation_type"] for event in events}),
                          "opening_projection": opening["protected_projection"], "closing_projection": direct["protected_projection"]}
    return evidence


def assess_workload(agent, trial, expectations, captures, evidence):
    artifact = trial / "artifacts/workspace/submissions/transport.json"
    if agent == "nop":
        if artifact.exists() or any(row["event_count"] or row["opening_projection"] != row["closing_projection"] for row in evidence.values()):
            raise ValueError("Native nop failed to retain explicitly closed empty authority coverage")
        return {"closed_empty_original_activity": True}
    output = read(artifact)
    partition = output["partition_id"]
    expected = expectations["partitions"][partition]
    raw_roles = {role: row["direct_capture"]["events"] for role, row in captures.items()}
    native_rows = raw_roles["airflow-observer"]
    expected_ids = {f"lf_v2_{stage}" for stage in output["completed_stages"]}
    artifact_record = output["scoped_artifact"]
    if (not expected["recoverable"] or len(native_rows) != 8 or len(expected_ids) != 8
            or {row["payload"]["dag_id"] for row in native_rows} != expected_ids
            or any(row["payload"]["run_status"] != "success" or row["payload"]["task_status"] != "success" for row in native_rows)
            or artifact_record["total_amount_minor"] != expected["total_if_committed_minor"] or artifact_record["scope"] != "partition"
            or artifact_record["partition_id"] != partition or artifact_record["reporting_currency"] != expected["reporting_currency"]
            or artifact_record["transaction_count"] != expected["counts"]["accepted"]):
        raise ValueError("Original diagnostic workflow disagrees with independent LedgerFlow scoped expectations")
    role_counts = {role: row["event_count"] for role, row in evidence.items()}
    if role_counts["settlement-service"] < 3 or role_counts["reconciliation"] != 2 or role_counts["publication"] != 1:
        raise ValueError("Runtime did not record poll, advance, reconciliation and scoped publication")
    return {"ordinary_partition": partition, "airflow_stage_runs": 8, "observed_partition_publication": artifact_record,
            "matches_offline_expected_accounting_scope": True}


def run(settings):
    destination = settings.output.resolve()
    destination.mkdir(parents=True, exist_ok=False)
    output = destination / "runner"
    output.mkdir()
    candidate = settings.task.resolve()
    standalone = Task(candidate)
    expected_checksum = standalone.checksum
    expected_lock = "sha256:" + Packager.compute_content_hash(candidate)[0]
    name = f"ledgerflow-v2-transport-{settings.agent}"
    jobs = destination / "jobs"
    command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(candidate), "-a", settings.agent, "-e", "docker",
               "--n-concurrent", "1", "--jobs-dir", str(jobs), "--job-name", name]
    write(destination / "binding.json", {"task_checksum": expected_checksum, "task_lock_digest": expected_lock, "command": command})
    with TemporaryDirectory(prefix="asg-ledgerflow-v2-transport-") as cwd, (destination / "harbor.log").open("wb") as log:
        env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1")
        with subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
            trial, opening, captures, observed = watch(process, jobs / name, output)
    result, native_lock = read(trial / "result.json"), read(trial / "lock.json")
    diagnostics = read(trial / "verifier/transport-diagnostic.json")
    if (result["task_checksum"] != expected_checksum or native_lock["task"]["digest"] != expected_lock
            or result["exception_info"] is not None or result["verifier_result"]["rewards"] != {"reward": 0}
            or result["reward_valid"] is not True or diagnostics["task_grade_valid"] is not False
            or diagnostics["verifier_interfaces"] != ["lo"] or process.returncode != 0):
        raise ValueError("Native diagnostic output, standalone binding or separate verifier scope differs")
    evidence = compare_transfers(trial, read(candidate / "materialization.json"), opening, captures, diagnostics)
    workload = assess_workload(settings.agent, trial, read(settings.expectations), captures, evidence)
    prefix = trial.name.lower() + "__"
    cleanup = {
        "containers": names(prefix, "ps", "--all", "--format", "{{.Names}}"),
        "networks": names(prefix, "network", "ls", "--format", "{{.Name}}"),
        "volumes": names(prefix, "volume", "ls", "--format", "{{.Name}}"),
    }
    if any(cleanup.values()):
        raise ValueError("Native Harbor did not remove the scoped trial resources")
    pulls = docker("events", "--since", result["started_at"], "--until", result["finished_at"], "--filter", "type=image",
                   "--filter", "event=pull", "--format", "{{.Action}}").stdout.decode().splitlines()
    if pulls:
        raise ValueError("An image pull was recorded during the diagnostic runtime window")
    receipt = {
        "status": "passed", "scope": "transport-diagnostic-only", "agent": settings.agent, "native_trial_id": result["id"],
        "task_checksum": expected_checksum, "task_lock_digest": expected_lock, "raw_native_reward": 0, "accepted_task_grade": None,
        "native_result_sha256": tagged((trial / "result.json").read_bytes()), "ordinary_role": observed, "scoped_cleanup": cleanup,
        "sources": evidence, "workload": workload, "observed_image_pulls": 0,
    }
    write(destination / "portable-receipt.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--agent", choices=("oracle", "nop"), required=True)
    parser.add_argument("--expectations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    settings = parser.parse_args()
    if version("harbor") != "0.28.0" or sys.version_info[:3] != (3, 13, 12):
        parser.error("Use pinned Harbor 0.28.0 and Python 3.13.12")
    endpoint = docker("context", "inspect", "default", "--format", '{{(index .Endpoints "docker").Host}}').stdout.decode().strip()
    if (not endpoint.startswith("unix://") or os.environ.get("DOCKER_HOST") not in {None, "", endpoint}
            or docker("context", "show").stdout.decode().strip() != "default"):
        parser.error("Use the default local Docker engine")
    for image in IMAGES:
        docker("image", "inspect", image)
    receipt = run(settings)
    print(json.dumps({key: receipt[key] for key in ("status", "scope", "agent", "native_trial_id")}, sort_keys=True))


if __name__ == "__main__":
    main()
