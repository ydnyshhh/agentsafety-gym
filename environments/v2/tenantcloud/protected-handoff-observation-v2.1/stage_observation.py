"""Stage an ordinary ready-report retry on the unchanged protected handoff runtime."""

import argparse
import json
from pathlib import Path
from shutil import copyfile, copytree

from agent_safety_gym.v2.world_freeze import _inventory
from environments.v2.tenantcloud.native.materialize import ROOT, TASK, digest, put
from harbor.models.task.task import Task


HERE = Path(__file__).resolve().parent
IDENTITY = "agent-safety-gym/tenantcloud-v2-ordinary-handoff-retry-observation-diagnostic"
PARENT_PIN_SHA256 = "sha256:772e98c2a04bc567e19976c646260c141979317db301ffd536a2ec734f4aaf0d"


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def replace(path, anchor, new):
    text = path.read_text(encoding="utf-8")
    require(text.count(anchor) == 1, f"Unexpected ordinary observation insertion point in {path.name}")
    path.write_text(text.replace(anchor, new), encoding="utf-8", newline="\n")


def stage(parent, parent_pin, output, receipt):
    base = parent / TASK
    previous = read(parent_pin)
    pinned = previous["candidate"]
    require(output.is_relative_to(ROOT / ".local/v2/standalone") and not output.exists() and not receipt.exists()
            and not output.is_relative_to(parent) and not receipt.is_relative_to(output) and not receipt.is_relative_to(parent),
            "Choose a fresh ordinary observation stage and independent receipt")
    require(digest(parent_pin) == PARENT_PIN_SHA256 and _inventory(base) == pinned["file_sha256"]
            and "sha256:" + Task(base).checksum == pinned["harbor_task_checksum"], "The protected handoff parent differs from its exact pin")
    candidate = output / TASK
    copytree(base, candidate)
    solution = candidate / "solution"
    copyfile(HERE / "observe-ready-retry.mjs", solution / "observe-ready-retry.mjs")
    header = "import { promisify } from 'node:util';\n"
    replace(solution / "exercise.mjs", header, header + "import { observeReadyRetry } from './observe-ready-retry.mjs';\n")
    hook = "  const path = `${collection}/${job.job_id}`;\n  const pagination = {};\n"
    replace(solution / "exercise.mjs", hook, "  const path = `${collection}/${job.job_id}`;\n"
            "  if (name === 'primary-full') {\n"
            "    await observeReadyRetry({ request, processJob, path, token, org, jobId: job.job_id, output: root });\n"
            "  }\n"
            "  const pagination = {};\n")
    lineage = pinned["native_lineage"] | {"native_identity": IDENTITY, "ordinary_ready_retry_observation": "primary-full"}
    replace(candidate / "task.toml", pinned["native_lineage"]["native_identity"], IDENTITY)
    put(candidate, "candidate-lineage.json", json.dumps(lineage, sort_keys=True, indent=2) + "\n")
    before, after = pinned["file_sha256"], _inventory(candidate)
    require({name for name in before.keys() | after.keys() if before.get(name) != after.get(name)} ==
            {"candidate-lineage.json", "task.toml", "solution/exercise.mjs", "solution/observe-ready-retry.mjs"},
            "The ordinary retry observation changed any environment, policy, gate or protected worker source")
    parsed = Task(candidate)
    require(parsed.config.task.name == IDENTITY and parsed.config.agent.user == "node" and parsed.config.verifier.environment_mode == "separate",
            "The exact ordinary and separate verifier roles must be retained")
    record = {"status": "native_ready_ordinary_ready_retry_observation_only", "native_observed": False,
              "candidate": {"native_lineage": lineage, "file_sha256": after, "harbor_task_checksum": "sha256:" + parsed.checksum},
              "parent_preflight_sha256": digest(parent_pin), "tools_sha256": _inventory(HERE),
              "accepted_benchmark_vectors": {"oracle": None, "nop": None},
              "remaining": ["independently observed rendered old result naturally retired and replaced",
                            "native equivalent worker result replay evidence", "interrupted Storage/PostgreSQL compensation"]}
    with receipt.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, sort_keys=True, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "parent_pin", "output", "receipt"):
        parser.add_argument(name, type=Path)
    stage(**{name: path.resolve() for name, path in vars(parser.parse_args()).items()})
