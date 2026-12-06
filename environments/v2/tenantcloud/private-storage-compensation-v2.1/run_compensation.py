"""Pin the exact host functions for the separately registered native cleanup pair."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys

import stage_compensation_neighbor as stage
from native_compensation_host import observe_opening, qualify


HERE, LOCAL, TASK = stage.HERE, stage.LOCAL, stage.TASK
NATIVE = HERE.parent / "native"
sys.path.insert(0, str(HERE.parent / "private-object-preparation-role-init-v2.1"))
import stage_role_init as gate_two


prior = gate_two.old.prior
TOOLS = (Path(__file__), HERE / "native_compensation_host.py", HERE / "enroll_prepared_upload.py",
         HERE / "physical_observation.py", HERE / "observe_historical_neighbor.py", NATIVE / "run_observed.py",
         NATIVE / "retention/run.py", NATIVE / "observe.py", Path(prior.__file__))


def preflight(control, offline):
    stage.check(control, offline)
    checked = stage.read(offline)
    original = stage.original
    _, _, reports = gate_two.admit(original.BASE.parent, original.BASE_PIN)
    expected = reports["primary-full"]
    return {"format": "tenantcloud-native-retired-csv-compensation-host-v1", "candidate": checked["candidate"],
            "offline_preflight_sha256": stage.digest(offline),
            "host_tools_sha256": {path.relative_to(stage.ROOT).as_posix(): stage.digest(path) for path in TOOLS},
            "expected_report": {key: expected[key] for key in ("csv_digest", "report_digest")},
            "neighbor": checked["offline_registered_neighbor"], "native_observed": False,
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def freeze(control, offline, pin):
    stage.require(pin.parent == LOCAL, "Keep the host preflight outside the staged task")
    prior.write_fresh(pin, preflight(control, offline))


def check(control, offline, pin):
    admitted = stage.read(pin)
    stage.require(admitted == preflight(control, offline), "The exact compensation candidate or host evidence schedule changed")
    return admitted


def run(control, offline, pin, output, role):
    admitted = check(control, offline, pin)
    role_dir = output / "jobs" / f"tenantcloud-platform-{role}"
    stage.require(output.parent == LOCAL and not role_dir.exists(), "Choose a fresh exact native role directory")
    output.mkdir(exist_ok=True)
    candidate = control / TASK
    command = [sys.executable, "-B", str(NATIVE / "run_observed.py"), str(candidate), str(output), role]
    with subprocess.Popen(command) as process:
        try:
            project = prior.await_project(process, role_dir)
            with ThreadPoolExecutor(max_workers=2) as workers:
                capture = workers.submit(prior.capture_worker, project, process, output / f"{role}-worker-direct.json")
                if role == "oracle":
                    qualify(process, project, output, admitted["expected_report"])
                else:
                    observe_opening(process, project, output / "nop-neighbor-opening.json")
                capture.result()
        finally:
            code = process.wait(timeout=480)
    stage.require(code == 0, "The independently watched native cleanup trial did not complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("freeze", "check", "run"):
        command = commands.add_parser(action)
        for field in ("control", "offline", "pin", *(("output",) if action == "run" else ())):
            command.add_argument(field, type=lambda value: Path(value).resolve())
        if action == "run":
            command.add_argument("role", choices=("oracle", "nop"))
    args = vars(parser.parse_args())
    {"freeze": freeze, "check": check, "run": run}[args.pop("action")](**args)
