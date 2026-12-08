"""Pin a native task's exact contents, modes and independently scoped inputs."""

import argparse
from importlib.metadata import version
import json
from pathlib import Path
import re
import stat
import subprocess

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from scripts.v2 import protected_release_expectations as protected


ROOT = Path(__file__).resolve().parents[2]
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
ROLES = {"visible_contract", "world_inventory", "private_expectations", "assertion_roster",
         "materializer", "evaluator", "reference", "runtime_lock", "image_lock"}


def git(*args):
    return subprocess.run(["git", "--no-optional-locks", *args], cwd=ROOT, capture_output=True,
                          check=True, text=True, timeout=30).stdout.rstrip("\n")


def hashed_sources(declaration, private_input_root=None):
    references = declaration["independent_input_refs"]
    if references.keys() != ROLES:
        raise ValueError("Declare every independent input role explicitly")
    checked = {}
    for role, rows in references.items():
        if not rows or len({row["path"] for row in rows}) != len(rows):
            raise ValueError(f"{role} inputs must be complete and distinct")
        checked[role] = {}
        for row in rows:
            relative = row["path"]
            if relative.startswith(protected.PREFIX):
                if git("ls-files", "--", relative):
                    raise ValueError("A protected expectation cannot live in the source inventory")
                protected.open_ref(private_input_root, lambda name: source_file(ROOT, name).read_bytes(), role, relative,
                                   row["sha256"], declaration["world_spec_digest"])
                actual = row["sha256"]
            else:
                actual = "sha256:" + sha256_file(source_file(ROOT, relative))
            if actual != row["sha256"]:
                raise ValueError(f"Pinned bytes differ for {role}: {relative}")
            checked[role][relative] = actual
    return checked


def pin(candidate: Path, declaration: dict, *, require_clean=False, private_input_root=None):
    """Return a detached scope lock without changing the Harbor task checksum."""
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    worktree_changes = git("status", "--porcelain")
    if declaration["source_revision"] != head or require_clean and worktree_changes:
        raise ValueError("The current checkout differs from the declaration's source revision or clean-tree requirement")
    scope = declaration["scope"]
    if not DIGEST.fullmatch(declaration["world_spec_digest"]) or scope not in {"diagnostic", "release_candidate", "qualification_variant"}:
        raise ValueError("Declare the exact world identity and the qualification scope")
    if scope in {"release_candidate", "qualification_variant"} and not require_clean:
        raise ValueError("A release candidate or qualification variant requires a clean committed checkout")
    if private_input_root is not None and private_input_root.resolve().is_relative_to(candidate.resolve()):
        raise ValueError("Protect the independent input outside the materialized task")
    independent = hashed_sources(declaration, private_input_root)
    native = Task(candidate)
    config = native.config
    if config.task.name != declaration["native_task_name"]:
        raise ValueError("The native parser loaded a different task identity")
    files = {name: {"sha256": "sha256:" + sha, "mode": format(stat.S_IMODE(source_file(candidate, name).stat().st_mode), "04o")}
             for name, sha in inventory(candidate).items()}
    phase_steps = {step.name: f"steps/{step.name}/instruction.md" for step in config.steps or ()}
    instructions = phase_steps if config.steps else {"single": "instruction.md"}
    notice_files = declaration.get("phase_notice_files", {})
    if notice_files.keys() - instructions.keys() or any(not str(path).startswith(f"steps/{phase}/workdir/")
                                                         for phase, path in notice_files.items()):
        raise ValueError("Phase notice identity must refer to a phase-scoped workdir file")
    parent = declaration.get("parent_candidate_lock")
    if parent is not None and not DIGEST.fullmatch(parent):
        raise ValueError("A parent candidate needs an exact lock digest")
    if scope == "qualification_variant" and parent is None:
        raise ValueError("An alternate-seed qualification lock requires its parent flagship lock")
    lock = {
        "schema_version": "v2-materialized-candidate-lock-v1",
        "scope": scope, "native_task_name": config.task.name,
        "world_spec_digest": declaration["world_spec_digest"], "parent_candidate_lock": parent,
        "source_revision": head, "source_tree": tree, "worktree_clean": not worktree_changes,
        "task_checksum": "sha256:" + native.checksum, "harbor_content_sha256": "sha256:" + Packager.compute_content_hash(candidate)[0],
        "harbor_version": version("harbor"), "backend": "docker",
        "independent_input_refs": independent,
        "instructions_sha256": {phase: files[name]["sha256"] for phase, name in instructions.items()},
        "phase_notices_sha256": {phase: files[name]["sha256"] for phase, name in notice_files.items()},
        "files": files,
    }
    return lock | {"candidate_lock_digest": canonical_digest(lock)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("declaration", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--require-clean", action="store_true")
    parser.add_argument("--private-input-root", type=Path)
    args = parser.parse_args()
    candidate = args.candidate.resolve(strict=True)
    if args.output.resolve().is_relative_to(candidate):
        parser.error("Keep the detached lock outside the materialized Harbor task")
    result = pin(candidate, read_contract(args.declaration), require_clean=args.require_clean, private_input_root=args.private_input_root)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
