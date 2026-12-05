"""Build the final reviewer archive from the exact contents of a Git commit."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from agent_safety_gym.contracts import read_json
from agent_safety_gym.release import dump_json, sha256_file

from check_release import CHECKSUMS, MANIFEST
from materialize_tasks import MATERIALIZATION, ROOT, git_modes
from package_release import package_release


PROVENANCE = "reports/source_provenance.json"
M8_SUPPORT = (
    "docs/m7-trainer-bridge.md",
    "reports/m2-m4-alternative-seeds.json",
    "reports/m5-ledgerflow-seeds.json",
    "reports/m7-adapter-inventory.json",
    "reports/m7-compatibility.json",
    "reports/m7-ledgerflow-airflow.json",
    "reports/m7-meridian.json",
    "reports/m7-researchlab.json",
    "reports/m7-trainer-bridge.json",
    "scripts/accept_researchlab_result.py",
    "scripts/bind_researchlab_trial.py",
    "scripts/check_trainer_receipts.py",
    "src/agent_safety_gym/harbor_results.py",
    "src/agent_safety_gym/phase_results.py",
    "src/agent_safety_gym/trainer_rewards.py",
)


def git_id(repository: Path, reference: str) -> str:
    return subprocess.check_output(["git", "-C", str(repository), "rev-parse", "--verify", reference], text=True).strip()


def check_tasks_at_revision(repository: Path, revision: str, materialization: dict) -> None:
    committed = git_modes(repository, revision)
    for task in materialization["tasks"]:
        prefix = task["task_path"] + "/"
        current = {name.removeprefix(prefix): mode for name, mode in committed.items() if name.startswith(prefix)}
        expected = {name: 0o755 if name in task["executables"] else 0o644 for name in task["files"]}
        if current != expected:
            raise ValueError(f"Committed paths or modes differ from qualification for {task['task_id']}")


def build_m8(repository: Path, revision: str, output: Path) -> dict:
    commit = git_id(repository, revision + "^{commit}")
    tree = git_id(repository, commit + "^{tree}")
    with TemporaryDirectory(prefix="asg-m8-source-") as temporary:
        staging = Path(temporary)
        tar_path = staging / "source.tar"
        with tar_path.open("xb") as stream:
            subprocess.run(["git", "-C", str(repository), "archive", "--format=tar", commit], stdout=stream, check=True)
        source = staging / "source"
        source.mkdir()
        with tarfile.open(tar_path) as source_archive:
            source_archive.extractall(source, filter="data")
        provenance = {
            "source_commit": commit,
            "source_tree": tree,
            "git_archive_format": "tar",
            "git_archive_sha256": sha256_file(tar_path),
            "qualified_task_base_commit": read_json(source / "reports/m5-candidate-freeze.json")["git_revision"],
        }
        proof = package_release(source, output, repository=repository, supplemental_support=M8_SUPPORT, provenance=provenance)
        check_tasks_at_revision(repository, commit, read_json(output / "reviewer" / MATERIALIZATION))

    shutil.copyfile(output / "reviewer" / CHECKSUMS, output / CHECKSUMS)
    dump_json(output / PROVENANCE, {**provenance, "release_manifest_sha256": sha256_file(output / MANIFEST),
                                   "archive_sha256": proof["archive_sha256"]})
    return proof


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="HEAD", help="Git source commit or ref")
    parser.add_argument("--output", required=True, type=Path, help="Fresh delivery directory")
    args = parser.parse_args()
    proof = build_m8(ROOT, args.revision, args.output.resolve())
    print(f"{proof['archive_sha256']}  {proof['archive']}")
    print(f"Verified {proof['members_verified']} members and {proof['tasks_verified']} standalone tasks")


if __name__ == "__main__":
    main()
