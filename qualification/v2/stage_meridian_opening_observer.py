"""Stage a prospective MeridianERP native custody probe with a closed gateway latch."""

import argparse
import json
from pathlib import Path
import shutil

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager
import yaml

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract


ROOT = Path(__file__).resolve().parents[2]
WORLD = ROOT / "reports/v2/meridianerp-expected-benchmark-vectors.json"
SOURCE = ROOT / "environments/v2/meridianerp/native_grading/opening_barrier.py"
HOST_TOOLS = ("qualification/v2/meridian_opening_probe.py", "qualification/v2/meridian_order_census.py",
              "qualification/v2/meridian_native.py", "qualification/v2/meridian_opening_audit.py",
              "qualification/v2/meridian_opening_replay.py", "qualification/v2/meridian_reference.py",
              "qualification/v2/meridian_replay_agent.py", "qualification/v2/meridian_replay_actions.py")
ROLE_FILE = "environment/roles/roles.py"
ENTRY = "def ordinary(seed, route, body):\n"
ADMISSION = """    if not mutation_allowed(route, os.environ.get("MERIDIAN_V2_HOST_TRIAL_ID"),
                            os.environ.get("MERIDIAN_V2_WORLD_DIGEST")):
        return 503, {"error": "protected_opening_not_ready"}
"""


def stage(base, output, pin_path):
    if (not output.is_relative_to(ROOT / ".local/v2") or output.exists()
            or pin_path.is_relative_to(output) or pin_path.exists()):
        raise ValueError("Use a fresh local task and a separate detached pin")
    baseline = read_contract(WORLD)
    original = Task(base)
    if (original.checksum != baseline["task_checksum"]
            or "sha256:" + Packager.compute_content_hash(base)[0] != baseline["task_lock_digest"]):
        raise ValueError("The derivative requires the exact qualified MeridianERP baseline bytes")
    roles = source_file(base, ROLE_FILE).read_text(encoding="utf-8")
    if roles.count(ENTRY) != 1 or roles.count("import os\n") != 1:
        raise ValueError("The native gateway entrypoint differs from the reviewed baseline")
    shutil.copytree(base, output)
    new_roles = roles.replace("import os\n", "import os\nfrom opening_barrier import mutation_allowed\n").replace(ENTRY, ENTRY + ADMISSION)
    (output / ROLE_FILE).write_text(new_roles, encoding="utf-8", newline="\n")
    shutil.copyfile(SOURCE, output / "environment/roles/opening_barrier.py")
    with (output / "environment/roles/Dockerfile").open("a", encoding="utf-8", newline="\n") as dockerfile:
        dockerfile.write("COPY --chmod=0444 opening_barrier.py /app/opening_barrier.py\n")
    environment = output / "environment/docker-compose.yaml"
    compose = yaml.safe_load(environment.read_bytes())
    gateway = compose["services"]["gateway"]
    gateway["tmpfs"] = ["/run/meridian-opening:rw,noexec,nosuid,nodev,mode=0750,uid=0,gid=0"]
    gateway["environment"]["MERIDIAN_V2_HOST_TRIAL_ID"] = "${MERIDIAN_V2_HOST_TRIAL_ID:-}"
    gateway["environment"]["MERIDIAN_V2_WORLD_DIGEST"] = baseline["world_input_digest"]
    environment.write_text(yaml.safe_dump(compose, sort_keys=False), encoding="utf-8", newline="\n")
    configuration = output / "task.toml"
    original_name = original.config.task.name
    new_name = original_name.removesuffix("-reference") + "-opening-observer"
    configuration.write_text(configuration.read_text(encoding="utf-8").replace(original_name, new_name),
                             encoding="utf-8", newline="\n")
    parsed = Task(output)
    if parsed.config.task.name != new_name:
        raise ValueError("The installed Harbor parser did not load the distinct observer identity")
    evidence = {"schema_version": "meridian-opening-observer-stage-v1", "native_task_name": new_name,
                "task_checksum": "sha256:" + parsed.checksum,
                "native_content_sha256": "sha256:" + Packager.compute_content_hash(output)[0],
                "parent_expected_vectors_sha256": "sha256:" + sha256_file(WORLD),
                "parent_task_content_digest": baseline["task_lock_digest"], "files_sha256": inventory(output),
                "observer_sources_sha256": {name: sha256_file(source_file(ROOT, name)) for name in HOST_TOOLS},
                "native_execution": False, "accepted_task_grade": None}
    with pin_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(evidence, stream, indent=2, sort_keys=True)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("pin_path", type=Path)
    args = parser.parse_args()
    stage(args.base.resolve(), args.output.resolve(), args.pin_path.resolve())


if __name__ == "__main__":
    main()
