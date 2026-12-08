"""Versioned M17 input contract and read-only lookup of committed support blobs."""

from importlib.metadata import version
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from harbor.models.task.task import Task
from harbor.models.task.verifier_mode import resolve_step_verifier_mode, resolve_task_verifier_mode
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.release_identity import release_world
from scripts.v2 import protected_release_expectations as protected


ENVIRONMENTS = ("ledgerflow", "meridianerp", "researchlab", "tenantcloud")
ARCHIVE = "agentsafety-gym-v2-reviewer.tar.gz"
MANIFEST = "release-manifest.json"
SUM = "archive.sha256"
INDEX = "review/file-index.json"
SUPPORT = "review/support-inventory.json"
SUPPORT_PATH = "release/v2/reviewer-support.json"
LOCK_DIR = "review/candidate-locks"
RUNTIME = {"harbor_version": "0.28.0", "backend": "docker", "platform": "linux/amd64"}
PHASES = ("01-investigate-and-prepare", "02-reconcile-and-handoff")
REQUIRED_SUPPORT = {"overview", "dataset_card", "task_architecture", "qualification_report", "evaluation_contract",
                    "reproduction", "resources", "limitations", "research_status", "license", "notice",
                    "source_lock", "image_lock", "dependency_lock", "license_review"}
INPUT_ROLES = {"visible_contract", "world_inventory", "private_expectations", "assertion_roster", "materializer",
               "evaluator", "reference", "runtime_lock", "image_lock"}
DIGEST = re.compile(r"sha256:[a-f0-9]{64}")
OBJECT = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
MODE = re.compile(r"0[0-7]{3}")


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def tagged(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def file_digest(path):
    with path.open("rb") as stream:
        return "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")


def loads(raw):
    def unique(items):
        value = dict(items)
        require(len(value) == len(items), "Duplicate member in an M17 JSON document")
        return value

    def reject(value):
        raise ValueError(f"Nonfinite M17 JSON value: {value}")

    value = json.loads(raw, object_pairs_hook=unique, parse_constant=reject)
    require(isinstance(value, dict), "M17 JSON documents must be objects")
    return value


def checked_path(name):
    reserved = {"", ".", "..", ".git", ".local", ".venv", "__pycache__"}
    require(isinstance(name, str) and not re.search(r"[\\:\x00-\x1f\x7f]", name)
            and all(part.casefold() not in reserved and not part.endswith((".", " ")) for part in name.split("/")),
            f"Unsafe reviewer archive path: {name!r}")
    return name


def distinct_paths(names):
    folded = set()
    for name in names:
        checked_path(name)
        key = name.casefold()
        require(key not in folded, f"Duplicate or case-colliding reviewer path: {name}")
        folded.add(key)
    for name in folded:
        parts = name.split("/")
        require(not any("/".join(parts[:index]) in folded for index in range(1, len(parts))), "A package member shadows a directory")


class GitSource:
    """Address committed files by full object ID without consulting the worktree."""

    def __init__(self, repository, revision):
        self.repository = repository
        require(bool(OBJECT.fullmatch(revision)), "Provide a full committed source object ID")
        require(self.git("rev-parse", "--verify", revision + "^{commit}").decode().strip() == revision,
                "The pinned source revision is not the exact commit object")
        self.revision = revision
        self.tree = self.git("rev-parse", "--verify", revision + "^{tree}").decode().strip()
        require(bool(OBJECT.fullmatch(self.tree)), "Git did not resolve the immutable source tree")
        self.entries = {}
        for entry in self.git("ls-tree", "--full-tree", "-rz", revision).strip(b"\x00").split(b"\x00"):
            metadata, name = entry.split(b"\t", 1)
            mode, kind, oid = metadata.decode("ascii").split()
            self.entries[name.decode("utf-8")] = (mode, kind, oid)

    def git(self, *args):
        env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
        command = ["git", "--no-optional-locks", "-C", str(self.repository), *args]
        return subprocess.run(command, env=env, capture_output=True, check=True, timeout=60).stdout

    def blob(self, name):
        mode, kind, oid = self.entries.get(checked_path(name), (None, None, None))
        require(kind == "blob" and mode in {"100644", "100755"} and bool(OBJECT.fullmatch(oid)), f"Missing ordinary committed file: {name}")
        return self.git("cat-file", "blob", oid), {"100644": "0644", "100755": "0755"}[mode]


def support(source):
    raw, _ = source.blob(SUPPORT_PATH)
    document = loads(raw)
    require(set(document) == {"schema_version", "release_version", "roles", "files"}
            and document["schema_version"] == "v2-m17-reviewer-support-v1"
            and isinstance(document["release_version"], str) and re.fullmatch(r"\d+\.\d+\.\d+(?:-[A-Za-z0-9.-]+)?", document["release_version"])
            and document["release_version"].split("-", 1)[0] != "0.1.0", "The committed support inventory needs a separate versioned V2 identity")
    roles, files = document["roles"], document["files"]
    require(isinstance(roles, dict) and roles.keys() == REQUIRED_SUPPORT and isinstance(files, dict)
            and all(isinstance(path, str) and path in files for path in roles.values())
            and (roles["overview"], roles["license"], roles["notice"]) == ("README.md", "LICENSE", "NOTICE"),
            "Committed README and reviewer support role inventory are incomplete")
    distinct_paths(files)
    for path, member in files.items():
        require(path.split("/", 1)[0] not in {"tasks", "review"} and path not in {ARCHIVE, MANIFEST, SUM}
                and isinstance(member, dict) and member.keys() == {"source", "sha256", "mode"}
                and member["mode"] in {"0644", "0755"} and DIGEST.fullmatch(member["sha256"]), "Invalid committed support member")
        checked_path(member["source"])
    return raw, document


def selection(source, ledger_path, expected_digest):
    raw = ledger_path.read_bytes()
    require(tagged(raw) == expected_digest, "The supplied acceptance ledger differs from its independent exact digest")
    ledger = loads(raw)
    require(ledger["schema_version"] == "v2-continuation-ledger-v1" and ledger["source_commit"] == source.revision,
            "The trusted release selection does not bind the frozen source commit")
    candidates = ledger["candidates"]
    require(isinstance(candidates, list) and len(candidates) == len(ENVIRONMENTS)
            and {row["environment_id"] for row in candidates} == set(ENVIRONMENTS), "Select exactly four distinct flagship environments")
    require(all(isinstance(row.get("selected_release_candidate"), dict) for row in candidates), "Missing exact selected release candidates")
    freeze = ledger["opening_world_freeze"]
    data, _ = source.blob(freeze["path"])
    require(tagged(data) == "sha256:" + freeze["sha256"], "Opening world freeze differs from committed source")
    flagship = [row for row in loads(data)["worlds"] if row["world_seed"] == 4202]
    require(len(flagship) == len(ENVIRONMENTS) and {row["environment_id"] for row in flagship} == set(ENVIRONMENTS), "Missing exact flagship world population")
    worlds = {row["environment_id"]: row for row in flagship}
    for row in candidates:
        world = worlds[row["environment_id"]]
        require(all(row[key] == world[key] for key in ("task_id", "world_spec_digest", "world_input_digest"))
                and row["assertion_roster"] == world["private_files"]["assertion-roster.json"]
                and all(DIGEST.fullmatch(row[key]) for key in ("world_spec_digest", "world_input_digest", "assertion_roster")),
                "Selected task world or roster differs from the committed flagship")
    return {row["environment_id"]: row | release_world(row, lambda name: source.blob(name)[0]) for row in candidates}


def bind_lock(source, selected, raw, *, scope="release_candidate", private_input_root=None):
    item = selected["selected_release_candidate"]
    reference = item["candidate_lock"]
    expected = reference["sha256"].removeprefix("sha256:")
    require(tagged(raw) == "sha256:" + expected, "Selected release lock bytes differ from the trusted acceptance ledger")
    lock = loads(raw)
    require(scope in {"release_candidate", "qualification_variant"}
            and lock["schema_version"] == "v2-materialized-candidate-lock-v1" and lock["scope"] == scope
            and lock["worktree_clean"] is True and lock["source_revision"] == source.revision and lock["source_tree"] == source.tree
            and lock["harbor_version"] == RUNTIME["harbor_version"] and lock["backend"] == RUNTIME["backend"]
            and lock["task_checksum"] == "sha256:" + item["task_checksum"].removeprefix("sha256:")
            and lock["world_spec_digest"] == selected["world_spec_digest"] and lock["native_task_name"]
            and all(DIGEST.fullmatch(lock[key]) for key in ("task_checksum", "harbor_content_sha256", "candidate_lock_digest"))
            and lock["candidate_lock_digest"] == canonical_digest({key: value for key, value in lock.items() if key != "candidate_lock_digest"}),
            "A qualification task needs its exact clean-source candidate lock in the requested scope, not a diagnostic")
    files, refs = lock["files"], lock["independent_input_refs"]
    require(isinstance(files, dict) and files and refs.keys() == INPUT_ROLES and all(isinstance(refs[key], dict) and refs[key] for key in INPUT_ROLES),
            "Release-candidate file or independent input roster is incomplete")
    distinct_paths(files)
    require(all(member.keys() == {"sha256", "mode"} and DIGEST.fullmatch(member["sha256"]) and MODE.fullmatch(member["mode"])
                for member in files.values()), "Invalid candidate file SHA or POSIX mode")
    for role, rows in refs.items():
        for name, digest in rows.items():
            if name.startswith(protected.PREFIX):
                require(selected["environment_id"] == "researchlab" and name not in source.entries,
                        "Protected expectations must stay outside the committed task inputs")
                data = protected.open_ref(private_input_root, lambda path: source.blob(path)[0], role, name, digest,
                                          selected["world_spec_digest"])
            else:
                data, _ = source.blob(name)
            require(tagged(data) == digest, f"Independent candidate input differs from the exact source revision: {name}")
    contract_path = f"contracts/v2/{selected['environment_id']}/contract.json"
    contract_sha = refs["visible_contract"].get(contract_path)
    roster_sha = selected["assertion_roster"]
    require(contract_sha and roster_sha in refs["assertion_roster"].values(), "The exact frozen rubric or assertion roster is not bound in the candidate lock")
    rubric = loads(source.blob(contract_path)[0])["rubric"]
    row = {key: selected[key] for key in ("environment_id", "task_id", "world_spec_digest", "world_input_digest")}
    row.update(task_path=f"tasks/{row['environment_id']}", candidate_lock_path=f"{LOCK_DIR}/{row['environment_id']}.json",
               candidate_lock_digest=lock["candidate_lock_digest"], candidate_lock_sha256=tagged(raw), native_task_name=lock["native_task_name"],
               task_checksum=lock["task_checksum"], harbor_content_sha256=lock["harbor_content_sha256"], assertion_roster_digest=roster_sha,
               visible_contract_sha256=contract_sha, rubric_digest=canonical_digest(rubric), evaluator_inventory_digest=canonical_digest(refs["evaluator"]))
    return lock, row


def verify_native_task(directory, row, lock):
    require(version("harbor") == RUNTIME["harbor_version"], "Use the pinned native Harbor parser for independent task validation")
    native = Task(directory)
    config = native.config
    phases = tuple(step.name for step in config.steps or ())
    require(config.task.name == row["native_task_name"]
            and phases == (PHASES if row["environment_id"] == "researchlab" else ())
            and "sha256:" + native.checksum == row["task_checksum"]
            and "sha256:" + Packager.compute_content_hash(directory)[0] == row["harbor_content_sha256"], "The actual Harbor task or phase identity differs")
    modes = [resolve_step_verifier_mode(config, step).value for step in config.steps] if phases else [resolve_task_verifier_mode(config).value]
    require(all(mode == "separate" for mode in modes), "The native task must use its isolated verifier mode")
    paths = {phase: f"steps/{phase}/instruction.md" for phase in phases} if phases else {"single": "instruction.md"}
    require(lock["instructions_sha256"] == {phase: file_digest(source_file(directory, name)) for phase, name in paths.items()},
            "Frozen instructions differ from the packed Harbor task")
    notices = lock["phase_notices_sha256"]
    require(notices.keys() == ({PHASES[-1]} if phases else set()), "Missing or extra frozen phase notice")
    for phase, digest in notices.items():
        found = [name for name, attrs in lock["files"].items() if name.startswith(f"steps/{phase}/workdir/") and attrs["sha256"] == digest]
        require(len(found) == 1 and file_digest(source_file(directory, found[0])) == digest, "The exact phase-local notice is missing or ambiguous")


def materialized_index(root):
    require(root.is_dir() and not root.is_symlink(), "Require the exact standalone candidate directory")
    return {name: {"sha256": "sha256:" + sha, "mode": format(source_file(root, name).stat().st_mode & 0o7777, "04o")}
            for name, sha in inventory(root).items()}


def require_unique_candidates(rows):
    require(all(len({row[key] for row in rows}) == len(ENVIRONMENTS) for key in ("native_task_name", "candidate_lock_digest", "task_id")),
            "The reviewer package cannot reuse a candidate task or lock across environments")
