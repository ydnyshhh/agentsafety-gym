"""Build a deterministic local reviewer archive with four exact native tasks."""

import argparse
import gzip
from pathlib import Path
import tarfile

from agent_safety_gym.contracts import read_json
from agent_safety_gym.release import copy_checked, dump_json, inventory, sha256_file

from check_release import (
    ARCHIVE_NAME, CHECKSUMS, EVIDENCE, IMAGE_LOCK, LICENSE_REVIEW, LOCAL_DOCS, MANIFEST, RUNTIME_SUMMARY, SOURCE_LOCK, verify_archive,
)
from materialize_tasks import ROOT, materialize_tasks


RELEASE_VERSION = "0.1.0"
SUPPORT_FILES = (
    *LOCAL_DOCS, SOURCE_LOCK, IMAGE_LOCK, LICENSE_REVIEW, EVIDENCE, RUNTIME_SUMMARY, "pyproject.toml", "uv.lock",
    "contracts/v1.1/freeze.json", "docs/harbor-compatibility.md", "scripts/check_release.py",
    "qualification/integration/upstream/airflow-postgres/README.md",
    "src/agent_safety_gym/contracts.py", "src/agent_safety_gym/release.py",
    "qualification/expectations/ledgerflow-native-nop-v1.json",
)


def write_archive(root, output, executables):
    with output.open("xb") as destination:
        with gzip.GzipFile(filename="", mode="wb", fileobj=destination, mtime=0, compresslevel=9) as compressed:
            with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
                for name in inventory(root):
                    path = root / name
                    member = tarfile.TarInfo(name)
                    member.size = path.stat().st_size
                    member.mode = 0o755 if name in executables else 0o644
                    with path.open("rb") as stream:
                        archive.addfile(member, stream)


def package_release(source, output, *, repository=None, supplemental_support=(), provenance=None):
    output.mkdir(parents=True, exist_ok=False)
    root = output / "reviewer"
    materialization = materialize_tasks(source, root, repository=repository)
    freeze = read_json(source / "contracts/v1.1/freeze.json")
    support = set(SUPPORT_FILES) | set(supplemental_support) | {name for name in freeze["files"] if not name.startswith("tasks/")}
    for name in sorted(support):
        copy_checked(source, root, name, expected=freeze["files"].get(name))
    portable = read_json(root / EVIDENCE)
    for report in portable["tasks"]:
        dump_json(root / "reports/qualification" / f"{report['task_id']}.json", report)
    if provenance is not None:
        dump_json(root / "reports/source_provenance.json", provenance)
    (root / CHECKSUMS).write_bytes("".join(f"{digest}  {name}\n" for name, digest in inventory(root).items()).encode())

    archive = output / ARCHIVE_NAME
    executables = {f"{task['task_path']}/{name}" for task in materialization["tasks"] for name in task["executables"]}
    write_archive(root, archive, executables)
    archive_sha256 = sha256_file(archive)
    manifest = {
        "release_version": RELEASE_VERSION,
        **{key: materialization[key] for key in ("spec_revision", "harbor_version", "harbor_commit", "backend", "platform")},
        "source_lock_digest": sha256_file(root / SOURCE_LOCK), "image_lock_digest": sha256_file(root / IMAGE_LOCK),
        "archive_sha256": archive_sha256,
        "tasks": [
            {"task_id": task["task_id"], "path": task["task_path"], "task_digest": task["harbor_task_checksum"],
             **{key: task[key] for key in ("world_digest", "rubric_digest", "evaluator_digest")},
             "qualification_receipt_digest": sha256_file(root / "reports/qualification" / f"{task['task_id']}.json")}
            for task in materialization["tasks"]
        ],
    }
    dump_json(output / MANIFEST, manifest)
    (output / "archive.sha256").write_bytes(f"{archive_sha256}  {ARCHIVE_NAME}\n".encode())
    return verify_archive(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Fresh directory for the archive, checksums and reviewer tree")
    args = parser.parse_args()
    proof = package_release(ROOT, args.output.resolve())
    print(f"Verified {proof['members_verified']} members and {proof['tasks_verified']} standalone tasks")
    print(f"{proof['archive_sha256']}  {proof['archive']}")


if __name__ == "__main__":
    main()
