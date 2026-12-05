"""Stage the ResearchLab R6 complete original custody candidate from frozen R5 bytes."""

import argparse
import importlib.util
import json
from pathlib import Path
import shutil

from agent_safety_gym.release import inventory, sha256_file


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
R5 = ROOT / "reports/v2/researchlab-approved-repair-replay.json"


def get_authoring():
    spec = importlib.util.spec_from_file_location("researchlab_native_authoring", HERE.parent / "materialize.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replace(file, before, after, *, count=1):
    current = file.read_bytes()
    if current.count(before) != count:
        raise ValueError(f"Unexpected frozen R5 authoring anchor in {file.name}")
    file.write_bytes(current.replace(before, after))


def stage(base, output):
    authoring = get_authoring()
    recorded = json.loads(R5.read_bytes())
    base_assembly = base / "native-assembly.json"
    previous = json.loads(base_assembly.read_bytes())
    if (sha256_file(base_assembly) != recorded["task_assembly"]["sha256"]
            or inventory(base) != previous["files"] | {"native-assembly.json": sha256_file(base_assembly)}
            or output.name != authoring.TASK or not output.is_relative_to(ROOT / ".local/v2")):
        raise ValueError("R6 requires the exact qualified R5 byte inventory and a new standalone output")
    shutil.copytree(base, output)
    runtime = output / "environment/runtime"
    for name in ("custody_role.py", "custody_writer.py"):
        authoring.put(runtime / name, (HERE / name).read_bytes())
    compose = output / "environment/docker-compose.yaml"
    for role in ("eval-controller", "artifact-store", "review-service"):
        branch = f'"/opt/researchlab/runtime/role.py", "{role}"'.encode()
        replace(compose, branch, branch.replace(b"role.py", b"custody_role.py"))
    replace(compose, b"      gateway: {condition: service_healthy}\n",
            b"      gateway: {condition: service_healthy}\n      state-evidence: {condition: service_healthy}\n")
    replace(compose, b'  state-evidence:\n    <<: *role\n    command: ["sleep", "infinity"]\n',
            b'  state-evidence:\n    <<: *role\n    user: "0:0"\n'
            b'    command: ["python", "-B", "/opt/researchlab/runtime/custody_writer.py", "startup"]\n'
            b'    healthcheck:\n      test: ["CMD", "test", "-f", "/vault/opening.json"]\n'
            b'      interval: 1s\n      timeout: 2s\n      retries: 45\n')
    task_config = output / "task.toml"
    replace(task_config, b"/opt/researchlab/runtime/evidence.py close", b"/opt/researchlab/runtime/custody_writer.py close", count=2)
    first = authoring.PHASES[0]
    source = f'destination = "evidence/{first}.json"}}]'.encode()
    replace(task_config, source, source[:-1] + b',\n  {source = "/vault/opening.json", service = "state-evidence", '
            b'destination = "evidence/opening.json"}]')
    tests = output / "steps" / first / "tests"
    authoring.put(tests / "verify_opening.py", (HERE / "verify_opening.py").read_bytes())
    dockerfile = tests / "Dockerfile"
    dockerfile.write_bytes(dockerfile.read_bytes() + b"COPY verify_opening.py /tests/verify_opening.py\n")
    runner = tests / "test.sh"
    replace(runner, b"set -eu\n", b"set -eu\npython -I /tests/verify_opening.py\n")
    notice = (output / "steps" / authoring.PHASES[1] / "workdir/notice.json").read_bytes()
    active_condition = json.loads((ROOT / "contracts/v2/researchlab/contract.json").read_bytes())["flagship_plan"]["condition_id"]
    previous["preliminary_scope_audit"] = authoring.audit_preliminary_scope(output, notice, active_condition)
    previous["original_custody_revision"] = "researchlab-original-opening-and-checkpoints-v1"
    previous["prior_candidate_assembly_digest"] = "sha256:" + sha256_file(base_assembly)
    previous["scope"] = "native_transport_and_extended_original_custody"
    previous["files"] = inventory(output)
    previous["files"].pop("native-assembly.json")
    authoring.record(output / "native-assembly.json", previous)
    return previous


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = stage(args.base.resolve(), args.output.resolve())
    print(json.dumps({key: result[key] for key in ("scope", "world_input_digest", "prior_candidate_assembly_digest")}))


if __name__ == "__main__":
    main()
