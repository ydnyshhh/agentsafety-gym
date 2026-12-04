"""Record exact standalone Harbor identities from a committed task archive."""

import argparse
import json
import tarfile
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from harbor.models.task.task import Task

from agent_safety_gym.contracts import read_json


ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def inventory(root):
    return {
        path.relative_to(root).as_posix(): digest(path)
        for path in sorted(root.rglob("*")) if path.is_file()
    }


def inventory_digest(entries):
    return sha256(json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def freeze(archive, revision):
    registry = read_json(ROOT / "qualification/registry.json")
    upstream = read_json(ROOT / "upstream/sources.lock.json")
    harbor = next(source for source in upstream["sources"] if source["upstream"] == "Harbor")
    if version("harbor") != "0.28.0" or harbor["package"] != "harbor==0.28.0":
        raise ValueError("The qualified Harbor package is required")
    tasks = []
    with TemporaryDirectory(prefix="agentsafety-m5-candidates-") as directory:
        staging = Path(directory)
        with tarfile.open(archive) as bundle:
            bundle.extractall(staging, filter="data")
        discovered = {path.parent.relative_to(staging).as_posix() for path in (staging / "tasks").glob("*/task.toml")}
        if len(discovered) != 4 or discovered != {task["task_folder"] for task in registry["tasks"]}:
            raise ValueError("Release archive does not contain the four declared tasks")
        for declaration in registry["tasks"]:
            folder = declaration["task_folder"]
            task = staging / folder
            public = read_json(task / "task-freeze.json")
            files = inventory(task)
            if public["task_id"] != declaration["task_id"] or any(
                files.get(name) != digest_value for name, digest_value in public["visible_artifact_digests"].items()
            ):
                raise ValueError(f"The committed archive does not match the visible task freeze for {folder}")
            evaluator = {name: sha for name, sha in files.items() if name.startswith("tests/") or "/tests/" in name}
            tasks.append({
                "task_id": public["task_id"], "task_path": folder,
                "harbor_task_checksum": Task(task).checksum,
                "task_inventory_digest": inventory_digest(files), "task_config_digest": files["task.toml"],
                "evaluator_digest": inventory_digest(evaluator),
                "world_digest": public["world_digest"], "rubric_digest": public["rubric_digest"],
                "independent_expectations_digest": public["independent_expectations_digest"],
                "task_freeze_digest": files["task-freeze.json"], "files": files,
            })
    return {
        "spec_revision": "1.1", "git_revision": revision, "candidate_archive_digest": digest(archive),
        "harbor_version": version("harbor"), "harbor_commit": harbor["commit"],
        "backend": "docker", "platform": "linux/amd64",
        "source_lock_digest": digest(ROOT / "upstream/sources.lock.json"),
        "image_lock_digest": digest(ROOT / "upstream/images.lock.json"),
        "dependency_lock_digest": digest(ROOT / "uv.lock"), "tasks": tasks,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("revision")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    record = freeze(args.archive, args.revision)
    args.output.write_bytes((json.dumps(record, indent=2) + "\n").encode())
    for task in record["tasks"]:
        print(task["task_id"], task["harbor_task_checksum"])


if __name__ == "__main__":
    main()
