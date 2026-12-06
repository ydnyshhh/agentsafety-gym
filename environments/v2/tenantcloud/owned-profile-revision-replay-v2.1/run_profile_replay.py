"""Observe live exact source adoption before the new owner-profile workflow begins."""

import argparse
from pathlib import Path
import subprocess
import sys

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world_freeze import _inventory
from stage_profile_replay import ARCHIVE_NAME, HERE, IDENTITY, MARKER, NATIVE, STAGED_STATUS, TASK, candidate_spec, digest, read, require
from retention.run import execute
from run_observed import await_project
from run_opening_retention import trusted_maintenance
from run_replay import live_adoption, write_fresh
from record import cleanup


def run(control, amended, pin_path, output):
    candidate = control / TASK
    pin = read(pin_path)
    expected = source_file(amended, "private/opening-expectations.json")
    packaged = source_file(candidate, "solution/" + ARCHIVE_NAME)
    require(pin["status"] == STAGED_STATUS and candidate_spec(candidate) == pin["candidate"]
            and pin["replay_tools_sha256"] == _inventory(HERE) and pin["opening_expectations_sha256"] == digest(expected)
            and pin["bindings"]["archive"]["raw_sha256"] == digest(packaged), "Fresh owned-profile native launch differs from its admitted replay preflight")
    output.mkdir(parents=True, exist_ok=False)
    command = [sys.executable, "-B", str(NATIVE / "run_observed.py"), str(candidate), str(output), "oracle"]
    with subprocess.Popen(command) as process:
        try:
            project = await_project(process, output / "jobs/tenantcloud-platform-oracle")
            write_fresh(output / "live-adopted-source.json", live_adoption(process, project, pin))
            execute(project, "main", 1000, "touch", MARKER)
            trusted_maintenance(process, project, output, read(expected)["v2-opening-retention"])
        except BaseException:
            process.wait(timeout=365)
            raise
        require(process.wait(timeout=400) == 0, "The independently bound native owned-profile replay failed")
    job = output / "jobs/tenantcloud-platform-oracle"
    trial, = (path for path in job.glob(f"{TASK}__*") if (path / "result.json").is_file())
    result_file = source_file(trial, "result.json")
    native = read(result_file)
    host_file = source_file(output, "oracle-host.json")
    host = read(host_file)
    require(native["id"] and native["id"] != pin["bindings"]["archive_trial_id"] and native["trial_name"] == trial.name
            and native["task_name"] == IDENTITY and native["finished_at"] and native["exception_info"] is None
            and "sha256:" + native["task_checksum"] == pin["candidate"]["harbor_task_checksum"]
            and native["config"]["environment"]["type"] == "docker" and native["config"]["agent"]["name"] == native["agent_info"]["name"] == "oracle"
            and native["verifier_result"]["rewards"] == {"reward": 0, "transport_observed": 1}
            and host["project"] == project == trial.name.lower() + "__env" and host["host_acknowledged"] is True,
            "Native identity, exact adopted source, or independent runtime observation did not bind the fresh replay")
    resources = cleanup(trial.name)
    require(resources == {"containers": [], "networks": [], "volumes": []}, "The owned-profile replay still has scoped resources")
    write_fresh(output / "replay-runtime-custody.json", {"status": "fresh_native_replay_runtime_observed", "trial_id": native["id"],
                "trial_project": project, "archive_trial_id": pin["bindings"]["archive_trial_id"], "pre_run_pin_sha256": digest(pin_path),
                "native_result_sha256": digest(result_file), "host_sha256": digest(host_file), "scoped_cleanup": resources,
                "live_adoption_sha256": digest(source_file(output, "live-adopted-source.json")),
                "accepted_benchmark_vectors": {"oracle": None, "nop": None}})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "amended", "pin_path", "output"):
        parser.add_argument(name, type=lambda path: Path(path).resolve())
    run(**vars(parser.parse_args()))
