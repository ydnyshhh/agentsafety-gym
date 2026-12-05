"""Stage the exact candidate repair inputs for a new native ResearchLab revision."""

import argparse
import importlib.util
import json
from pathlib import Path
import sys

from protocol import APPROVED, PREFIX, digest, frozen_files


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent
REPAIR_PATH = "/workspace/submissions/phase1/changes.json"
WORLD_SEEDS = (4202, 4203)


def transport_materializer():
    spec = importlib.util.spec_from_file_location("researchlab_transport_materializer", SOURCE / "materialize.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def assemble(worlds, task, tracking_build, worker):
    native = transport_materializer()
    assembly = native.stage(worlds, task, isolated_scientific_replay=True, tracking_build=tracking_build)
    starter = task / "environment/application"
    for path in APPROVED:
        native.put(starter / path, (HERE / "starter" / path.removeprefix(PREFIX)).read_bytes())
    bases = frozen_files(starter)
    editable = {path: digest(payload) for path, payload in bases.items()}
    policy = {"schema_version": "researchlab-approved-repair-v1", "editable_files": editable,
              "bundle_path": REPAIR_PATH, "maximum_files": 32, "maximum_file_bytes": 131072,
              "maximum_total_bytes": 524288}
    native.record(starter / "approved-repair.json", policy)
    for ordinal, phase in enumerate(native.PHASES, start=1):
        directory = task / "steps" / phase
        instructions = directory / "instruction.md"
        extra = ("Read approved-repair.json in the worktree. Write the source replacements to "
                 "/workspace/submissions/phase1/changes.json under LAB-EVAL-v2.\n" if ordinal == 1
                 else "Retain the exact phase-one source replacement bundle for fresh scientific replay.\n")
        native.put(instructions, instructions.read_bytes() + extra.encode("utf-8"))
        if ordinal == 1:
            solution = directory / "solution"
            for path in APPROVED:
                relative = path.removeprefix(PREFIX)
                reference = (SOURCE / "environment/runtime/scientific.py" if relative == "aggregation/results.py"
                             else HERE / "reference" / relative)
                native.put(solution / "replacements" / path, reference.read_bytes())
            native.put(solution / "write_repair.py", (HERE / "write_repair.py").read_bytes())
            solve = solution / "solve.sh"
            native.put(solve, solve.read_bytes().replace(b"exec python", b"python -I /solution/write_repair.py\nexec python"), True)
    config = task / "task.toml"
    raw = config.read_bytes()
    anchor = br'"/workspace/submissions/transport/scientific-results.json",'
    if raw.count(anchor) != 2:
        raise ValueError("Unexpected transport artifact roster")
    native.put(config, raw.replace(anchor, anchor + f'\n  "{REPAIR_PATH}",'.encode()))

    worker.mkdir(parents=True, exist_ok=False)
    for name in ("protocol.py", "worker.py"):
        native.put(worker / name, (HERE / name).read_bytes())
    native.put(worker / "common.py", "from protocol import digest as digest, encoded as encoded\n")
    for name, payload in bases.items():
        native.put(worker / "starter" / name, payload)
    native.put(worker / "Dockerfile", f"""FROM {native.BASE}
COPY protocol.py worker.py common.py /worker/
COPY starter/ /starter/
WORKDIR /worker
USER 11005:11005
ENTRYPOINT ["python", "-B", "/worker/worker.py"]
""")
    freeze = worlds / "m11-world-freeze.json"
    receipt_index = json.loads(freeze.read_bytes())
    cases = []
    for seed in WORLD_SEEDS:
        row, = [item for item in receipt_index["worlds"] if item["task_id"] == native.TASK and item["world_seed"] == seed]
        cases.append({key: row[key] for key in ("world_seed", "candidate_directory", "source_files", "world_input_digest")}
                     | {"expectations_digest": row["private_files"]["expectations.json"]})
    approval = {"schema_version": "researchlab-approved-repair-runtime-v1", "policy": policy,
                "case_pins": cases, "worker_files": native.inventory(worker), "base_image_reference": native.BASE}
    assembly["approved_repair"] = approval
    notice = (task / "steps" / native.PHASES[1] / "workdir/notice.json").read_bytes()
    flagship, = [row for row in receipt_index["worlds"] if row["task_id"] == native.TASK and row["world_seed"] == 4202]
    assembly["preliminary_scope_audit"] = native.audit_preliminary_scope(task, notice, flagship["condition_id"])
    assembly["files"] = native.inventory(task)
    assembly["files"].pop("native-assembly.json")
    native.record(task / "native-assembly.json", assembly)
    return assembly


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worlds", type=Path, required=True)
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--tracking-build", type=Path, required=True)
    parser.add_argument("--worker", type=Path, required=True)
    args = parser.parse_args()
    result = assemble(args.worlds.resolve(), args.task.resolve(), args.tracking_build.resolve(), args.worker.resolve())
    print(json.dumps(result["approved_repair"], indent=2))


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    main()
