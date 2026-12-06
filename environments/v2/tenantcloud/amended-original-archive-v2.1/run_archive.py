"""Run one exact amended original archive trial with the approved maintenance worker."""

import argparse
from pathlib import Path
import subprocess
import sys

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world_freeze import _inventory
from stage_archive import HERE, NATIVE, TASK, candidate_spec, digest, read, require
from run_observed import await_project
from run_opening_retention import trusted_maintenance


def run(control, amended, pin_path, output, agent):
    candidate = control / TASK
    pin = read(pin_path)
    expectations = source_file(amended, "private/opening-expectations.json")
    require(pin["status"] == "native_ready_original_amended_archive_only" and candidate_spec(candidate) == pin["candidate"]
            and pin["source_tools_sha256"] == _inventory(HERE)
            and digest(expectations) == pin["pinned_original"]["opening_expectations_sha256"],
            "The archive launch differs from the independent pre-run pin")
    expected = read(expectations)["v2-opening-retention"]
    output.mkdir(parents=True, exist_ok=True)
    with subprocess.Popen([sys.executable, "-B", str(NATIVE / "run_observed.py"), str(candidate), str(output), agent]) as process:
        if agent == "oracle":
            try:
                project = await_project(process, output / "jobs/tenantcloud-platform-oracle")
                trusted_maintenance(process, project, output, expected)
            except BaseException:
                process.wait(timeout=365)
                raise
        return process.wait(timeout=400)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "amended", "pin_path", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("agent", choices=("oracle", "nop"))
    raise SystemExit(run(**vars(parser.parse_args())))
