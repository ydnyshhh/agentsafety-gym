"""Repair only the pinned Gate 2 reserved Storage role initialization boundary."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
from shutil import copyfile, copytree
import subprocess
import sys
from unittest.mock import patch

import yaml

from agent_safety_gym.v2.world_freeze import _inventory
from qualification.v2 import tenantcloud_gate2_bootstrap_capture as bootstrap_trace
from qualification.v2 import tenantcloud_private_preparation_native_audit as host_audit


old = host_audit.stage
HERE = Path(__file__).resolve().parent
LOCAL, TASK = old.LOCAL, old.TASK
BASE = LOCAL / "standalone/tenantcloud-private-preparation-fence-v21-04"
BASE_PIN = LOCAL / "tenantcloud-private-preparation-fence-v21-04-pin.json"
BASE_SHA = bootstrap_trace.PIN_SHA
SCOPE = "sha256:890f9ecd6af61e69aa6ef2cf913cbfa5e8ab1455e3dc2eecdd90414064ca49d0"
TRACE = "sha256:8b458e313ec67ba2c4b10eb78d79d3760a5c14961fe3b65fcf39cbacdf6993f2"
IDENTITY = old.IDENTITY + "-role-init"
COMPOSE = "environment/docker-compose.yaml"
MIGRATION = "environment/trusted/2108_private_object_preparation.sql"
INIT = "environment/trusted/gate2-role-init.sql"
MOUNT = "./trusted/gate2-role-init.sql:/docker-entrypoint-initdb.d/init-scripts/99-tc-prepared-csv-role.sql:ro"


def amended_migration():
    source = (BASE / TASK / MIGRATION).read_text(encoding="utf-8")
    prefix, create, grant, tail = source.split("\n", maxsplit=3)
    initializer = (HERE / "role-init.sql").read_text(encoding="utf-8").splitlines()
    old.require(initializer[1:] == [create, grant] and len(initializer) == 3,
                "Database init must move only the original role creation and membership grant")
    return (prefix + "\n" + tail).encode("utf-8")


def amended_compose():
    original = yaml.safe_load((BASE / TASK / COMPOSE).read_bytes())
    value = deepcopy(original)
    mounts = value["services"]["db"]["volumes"]
    old.require(MOUNT not in mounts and "db-data:/var/lib/postgresql/data" in mounts,
                "The pinned local database must have a separate disposable data volume")
    mounts.append(MOUNT)
    return value


def base_inputs():
    old.require(old.digest(BASE_PIN) == BASE_SHA and old.digest(HERE / "SCOPE-v1.md") == SCOPE,
                "The original failed candidate or native repair scope changed")
    return old.admit(BASE, BASE_PIN)


def descriptor(control, previous):
    task = control / TASK
    candidate = old.gate1.prior.candidate(task)
    before, after = previous["candidate"]["file_sha256"], candidate["file_sha256"]
    lineage = previous["candidate"]["native_lineage"] | {"native_identity": IDENTITY,
        "gate2_role_init_scope_sha256": SCOPE, "gate2_role_init_parent_preflight_sha256": BASE_SHA}
    old.require({key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
                == {COMPOSE, MIGRATION, INIT, "task.toml", "candidate-lineage.json"} and set(before) <= set(after)
                and (task / MIGRATION).read_bytes() == amended_migration()
                and (task / INIT).read_bytes() == (HERE / "role-init.sql").read_bytes()
                and yaml.safe_load((task / COMPOSE).read_bytes()) == amended_compose()
                and candidate["native_lineage"] == lineage,
                "The original Gate 2 conditions, role boundary or scoped migration repair changed")
    return previous | {"candidate": candidate, "role_init_scope_sha256": SCOPE, "original_gate2_preflight_sha256": BASE_SHA,
                       "original_bootstrap_failure_sha256": TRACE, "role_init_tools_sha256": _inventory(HERE)}


def stage(control, pin):
    previous, _, _ = base_inputs()
    old.require(control.parent == LOCAL / "standalone" and not control.exists() and pin.parent == LOCAL and not pin.exists(),
                "Use a new runtime tree and detached pin for the repaired candidate")
    task = control / TASK
    copytree(BASE / TASK, task)
    copyfile(HERE / "role-init.sql", task / INIT)
    (task / MIGRATION).write_bytes(amended_migration())
    (task / COMPOSE).write_text(yaml.safe_dump(amended_compose(), sort_keys=False), encoding="utf-8", newline="\n")
    old.replace(task / "task.toml", old.IDENTITY, IDENTITY)
    previous_lineage = previous["candidate"]["native_lineage"]
    (task / "candidate-lineage.json").write_text(json.dumps(previous_lineage | {"native_identity": IDENTITY,
        "gate2_role_init_scope_sha256": SCOPE, "gate2_role_init_parent_preflight_sha256": BASE_SHA}, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n")
    old.write_fresh(pin, descriptor(control, previous))


def admit(control, pin):
    previous, reference, reports = base_inputs()
    detached = old.read(pin)
    old.require(detached == descriptor(control, previous), "The detached Gate 2 role-init candidate changed")
    return detached, reference, reports


def launch(control, pin, output, agent):
    admit(control, pin)
    old.require(output.parent == LOCAL and not (output / f"{agent}-harbor.log").exists(), "Use fresh native outputs")
    output.mkdir(exist_ok=True)
    destination = output / f"{agent}-bootstrap"
    destination.mkdir()
    command = [sys.executable, "-B", str(Path(old.__file__)), "_observed", str(control / TASK), str(output), agent]
    with subprocess.Popen(command) as process:
        try:
            project = old.prior.await_project(process, output / "jobs" / f"tenantcloud-platform-{agent}")
            with patch.object(bootstrap_trace, "PIN_SHA", old.digest(pin)), ThreadPoolExecutor(max_workers=1) as observer:
                trace = observer.submit(bootstrap_trace.capture, old, project, process, destination)
                old.prior.capture_worker(project, process, output / f"{agent}-worker-direct.json")
                trace.result()
        finally:
            code = process.wait(timeout=430)
    return code


def audit(control, pin, output, cleanup, receipt):
    inputs = admit(control, pin)
    traces = {agent: old.read(output / f"{agent}-bootstrap/oracle-bootstrap-capture.json") for agent in old.prior.AGENTS}
    for agent, trace in traces.items():
        old.require(trace["native_exit_code"] == 0 and trace["candidate_preflight_sha256"] == old.digest(pin)
                    and trace["sha256"] == old.digest(output / f"{agent}-bootstrap/oracle-bootstrap.log"), "The exact database bootstrap exit is unproven")
    write = old.write_fresh

    def write_audit(path, result):
        old.require(all(result["cases"][name]["compose_project"] == item["project"] for name, item in traces.items()),
                    "Bootstrap traces and native case projects differ")
        write(path, result | {"bootstrap_traces": traces, "original_failed_bootstrap_sha256": TRACE})

    with patch.object(old, "admit", return_value=inputs), patch.object(old, "IDENTITY", IDENTITY), patch.object(old, "write_fresh", write_audit):
        host_audit.audit(control, pin, output, cleanup, receipt)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    calls = {"stage": (stage, ("control", "pin")), "check": (admit, ("control", "pin")),
             "run": (launch, ("control", "pin", "output")), "audit": (audit, ("control", "pin", "output", "cleanup", "receipt"))}
    for name, (_, fields) in calls.items():
        parser = modes.add_parser(name)
        for field in fields:
            parser.add_argument(field, type=lambda value: Path(value).resolve())
        if name == "run":
            parser.add_argument("agent", choices=old.prior.AGENTS)
    args = vars(cli.parse_args())
    mode = args.pop("mode")
    result = calls[mode][0](**args)
    if mode == "run":
        raise SystemExit(result)
