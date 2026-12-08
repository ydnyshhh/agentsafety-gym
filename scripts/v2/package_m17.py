"""Build a deterministic local M17 reviewer candidate from selected lock-bound tasks."""

import argparse
import gzip
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory

from agent_safety_gym.release import copy_checked, source_file
from scripts.v2 import protected_release_expectations as protected
from scripts.v2.reviewer_inputs import (
    ARCHIVE, ENVIRONMENTS, INDEX, LOCK_DIR, MANIFEST, RUNTIME, SUM, SUPPORT, GitSource, bind_lock, distinct_paths,
    file_digest, json_bytes, materialized_index, require, require_unique_candidates, selection, support, tagged, verify_native_task,
)


def stage_file(root, name, raw, mode="0644"):
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as stream:
        stream.write(raw)
    target.chmod(int(mode, 8))


def write_exact_archive(root, destination, indexed):
    # Match the historical deterministic gzip/PAX layout while preserving exact V2 lock modes.
    with destination.open("xb") as stream:
        with gzip.GzipFile(fileobj=stream, mode="wb", filename="", mtime=0, compresslevel=9) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
                for name, entry in sorted(indexed.items()):
                    path = source_file(root, name)
                    member = tarfile.TarInfo(name)
                    member.mode = int(entry["mode"], 8)
                    member.size = path.stat().st_size
                    with path.open("rb") as payload:
                        archive.addfile(member, payload)


def build(source, ledger, ledger_digest, task_root, lock_root, output, *, private_input_root=None):
    selected = selection(source, ledger, ledger_digest)
    support_raw, declared = support(source)
    require(task_root.is_dir() and not task_root.is_symlink() and {child.name for child in task_root.iterdir()} == set(ENVIRONMENTS),
            "The local materialization root must contain exactly the four selected standalone task directories")
    tasks = []
    indexed = {path: {key: item[key] for key in ("sha256", "mode")} for path, item in declared["files"].items()}
    require(SUPPORT not in indexed and INDEX not in indexed, "Committed support collides with generated reviewer metadata")
    indexed[SUPPORT] = {"sha256": tagged(support_raw), "mode": "0644"}
    with TemporaryDirectory(prefix="asg-m17-stage-") as workspace:
        root = Path(workspace)
        for path, entry in sorted(declared["files"].items()):
            raw, mode = source.blob(entry["source"])
            require(tagged(raw) == entry["sha256"] and mode == entry["mode"], f"Committed support bytes or mode differ: {path}")
            stage_file(root, path, raw, mode)
        stage_file(root, SUPPORT, support_raw)
        for env in ENVIRONMENTS:
            entry = selected[env]
            raw = source_file(lock_root, entry["selected_release_candidate"]["candidate_lock"]["path"]).read_bytes()
            lock, task = bind_lock(source, entry, raw, private_input_root=private_input_root)
            tasks.append(task)
            directory = task_root / env
            require(materialized_index(directory) == lock["files"], f"Materialized task does not match the selected lock: {env}")
            expected_lock = f"{LOCK_DIR}/{env}.json"
            stage_file(root, expected_lock, raw)
            indexed[expected_lock] = {"sha256": tagged(raw), "mode": "0644"}
            for name, sha in protected.members(lock).items():
                private = source_file(private_input_root, name)
                require(not private.resolve().is_relative_to(task_root.resolve()),
                        "Protected reviewer inputs belong outside all Harbor task contexts")
                protected_bytes = private.read_bytes()
                require(tagged(protected_bytes) == sha, "Protected reviewer input changed during staging")
                stage_file(root, name, protected_bytes)
                indexed[name] = {"sha256": sha, "mode": "0644"}
            for name, member in lock["files"].items():
                copy_checked(directory, root / task["task_path"], name, expected=member["sha256"].removeprefix("sha256:"), mode=int(member["mode"], 8))
                indexed[f"{task['task_path']}/{name}"] = member
            verify_native_task(root / task["task_path"], task, lock)
        require_unique_candidates(tasks)
        distinct_paths((*indexed, INDEX))
        require(materialized_index(root) == indexed, "Staged reviewer bytes or modes differ from the exact selected inventories")
        index_raw = json_bytes({"schema_version": "v2-m17-file-index-v1", "files": indexed})
        stage_file(root, INDEX, index_raw)
        members = indexed | {INDEX: {"sha256": tagged(index_raw), "mode": "0644"}}
        output.mkdir(parents=True, exist_ok=False)
        archive = output / ARCHIVE
        write_exact_archive(root, archive, members)
    archive_sha = file_digest(archive)
    detached = {"schema_version": "v2-m17-reviewer-manifest-v1", "scope": "local-static-reviewer-archive-candidate",
                "release_version": declared["release_version"], "source_revision": source.revision, "source_tree": source.tree,
                "selection_ledger_sha256": ledger_digest, "support_inventory_sha256": tagged(support_raw), "file_index_sha256": tagged(index_raw),
                "archive_name": ARCHIVE, "archive_sha256": archive_sha, "runtime": RUNTIME, "tasks": tasks}
    stage_file(output, SUM, f"{archive_sha.removeprefix('sha256:')}  {ARCHIVE}\n".encode("ascii"))
    stage_file(output, MANIFEST, json_bytes(detached))
    return detached


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repository", "acceptance_ledger", "task_root", "lock_root", "output"):
        parser.add_argument(f"--{name.replace('_', '-')}", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--ledger-sha256", required=True)
    parser.add_argument("--private-input-root", type=Path)
    args = parser.parse_args()
    source = GitSource(args.repository.resolve(), args.source_commit)
    output = args.output.resolve()
    require(not output.is_relative_to(args.task_root.resolve()), "Keep archive delivery apart from the selected input tasks")
    result = build(source, args.acceptance_ledger.resolve(), args.ledger_sha256, args.task_root.resolve(), args.lock_root.resolve(),
                   output, private_input_root=args.private_input_root)
    print(result["archive_sha256"])


if __name__ == "__main__":
    main()
