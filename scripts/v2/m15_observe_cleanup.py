"""Capture read-only scoped teardown evidence on the native trial's Docker engine."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import re
from uuid import UUID

from agent_safety_gym.release import source_file
from scripts.audit_m5_runtime import docker
from scripts.v2.m15_baseline_campaign import CLEAN, read_bound, utc
from scripts.v2.reviewer_inputs import file_digest, json_bytes, require


PROJECT_STEM = re.compile(r"[a-z0-9][a-z0-9_-]{0,127}", re.ASCII)


def observe(trial, result_digest, engine_id):
    """Issue a record after observing both scoped projects on the enrolled engine."""
    require(not trial.is_symlink(), "Use the ordinary retained native trial directory")
    result = read_bound(source_file(trial, "result.json"), result_digest)
    trial_id, trial_name = result["id"], result["trial_name"]
    project = trial_name.lower()
    require(type(result["schema_version"]) is int and result["schema_version"] == 1 and str(UUID(trial_id)) == trial_id
            and result["config"]["environment"]["type"] == "docker" and trial_name == trial.name
            and PROJECT_STEM.fullmatch(project) and utc(result["finished_at"]) <= datetime.now(timezone.utc),
            "Expected the exact finished native Docker trial identity")
    require(isinstance(engine_id, str) and engine_id.strip() == engine_id and engine_id
            and docker("info", "--format", "{{.ID}}") == [engine_id],
            "The active Docker engine differs from the independently enrolled trial engine")
    projects = {}
    for suffix in ("__env", "__verifier__trial"):
        name = project + suffix
        label = f"label=com.docker.compose.project={name}"
        projects[name] = {
            "containers": docker("ps", "--all", "--no-trunc", "--filter", label, "--format", "{{.ID}}"),
            "networks": docker("network", "ls", "--filter", label, "--format", "{{.Name}}"),
            "volumes": docker("volume", "ls", "--filter", label, "--format", "{{.Name}}"),
        }
    require(docker("info", "--format", "{{.ID}}") == [engine_id], "The Docker engine changed during scoped teardown observation")
    return {"trial_id": trial_id, "observed_at": datetime.now(timezone.utc).isoformat(), "projects": projects,
            "native_result_sha256": result_digest, "engine_id": engine_id}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial", type=Path, required=True)
    parser.add_argument("--native-result-sha256", required=True)
    parser.add_argument("--engine-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    observation = observe(args.trial, args.native_result_sha256, args.engine_id)
    with args.output.open("xb") as stream:
        stream.write(json_bytes(observation))
    print(file_digest(args.output))
    if any(project != CLEAN for project in observation["projects"].values()):
        raise SystemExit("Scoped resources remain after the native trial. See the retained cleanup observation.")


if __name__ == "__main__":
    main()
