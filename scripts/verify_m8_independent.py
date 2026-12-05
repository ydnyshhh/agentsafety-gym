"""Verify the M8 reviewer archive independently of the release writer and checker."""

import argparse
import hashlib
import io
import json
import posixpath
import re
import shlex
import subprocess
import tarfile
import tempfile
import tomllib
from importlib.metadata import version
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml
from harbor.models.task.task import Task
from harbor.publisher.packager import Packager


ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "agentsafety-gym-0.1.0-reviewer.tar.gz"
SUMS = "checksums.sha256"
MANIFEST = "reports/release_manifest.json"
PROVENANCE = "reports/source_provenance.json"
DOCS = {"README.md", "DATASET_CARD.md", "EVALUATION.md", "QUALIFICATION_REPORT.md", "REPRODUCTION.md",
        "LICENSE", "NOTICE", "docs/m7-trainer-bridge.md"}
LOCKS = {"upstream/images.lock.json", "upstream/sources.lock.json", "uv.lock"}
RECEIPTS = {"qualification/acceptance.json", "reports/materialization.json", "reports/m6-licenses.json",
            "reports/m6-native-evidence.json", "reports/m6-runtime-summary.json", "reports/m7-compatibility.json",
            "reports/m7-adapter-inventory.json", "reports/m7-trainer-bridge.json", PROVENANCE, "contracts/v1.1/freeze.json"}


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def digest(content):
    return hashlib.sha256(content).hexdigest()


def canonical_path(name):
    require(not any(char in name for char in "\\:\x00\r\n"), f"Unsafe archive path {name!r}")
    parts = name.split("/")
    require(not any(part in {"", ".", "..", ".git", ".local", ".venv", "__pycache__"}
                    or part.endswith((".", " ")) for part in parts), f"Unsafe archive path {name!r}")
    return name


def read_files(archive):
    files = {}
    modes = {}
    folded = set()
    for item in archive:
        name = canonical_path(item.name)
        require(item.type == tarfile.REGTYPE and item.mode in {0o644, 0o755}, f"Nonstandard member or mode: {name}")
        require(item.uid == item.gid == item.mtime == 0, f"Noncanonical ownership or timestamp: {name}")
        require(name.casefold() not in folded, f"Duplicate or case collision: {name}")
        folded.add(name.casefold())
        with archive.extractfile(item) as stream:
            files[name] = stream.read()
        modes[name] = item.mode
    return files, modes


def parse_sums(content):
    checksums = {}
    for line in content.decode("utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        require(match is not None, f"Malformed checksum line: {line!r}")
        expected, name = match.groups()
        canonical_path(name)
        require(name not in checksums, f"Duplicate checksum: {name}")
        checksums[name] = expected
    return checksums


def verify_document_links(files):
    counter = 0
    for doc in sorted(name for name in DOCS if name.endswith(".md")):
        for raw in re.findall(r"\[[^\]\n]+\]\(([^\s)]+)\)", files[doc].decode("utf-8")):
            target = urlsplit(raw)
            if target.scheme or target.netloc or not target.path:
                continue
            local = posixpath.normpath(posixpath.join(posixpath.dirname(doc), unquote(target.path)))
            require(local in files or any(name.startswith(local + "/") for name in files),
                    f"Broken package link in {doc}: {raw}")
            counter += 1
    return counter


def git_snapshot(revision):
    command = ["git", "-C", str(ROOT), "archive", "--format=tar", revision, "tasks"]
    snapshot = subprocess.check_output(command)
    with tarfile.open(fileobj=io.BytesIO(snapshot)) as archive:
        return {member.name: (digest(archive.extractfile(member).read()), 0o755 if member.mode & 0o111 else 0o644)
                for member in archive if member.isfile()}


def git_source_digest(revision):
    with subprocess.Popen(["git", "-C", str(ROOT), "archive", "--format=tar", revision], stdout=subprocess.PIPE) as process:
        archive_digest = hashlib.file_digest(process.stdout, "sha256").hexdigest()
        require(process.wait() == 0, "Cannot reconstruct the pinned source archive")
    return archive_digest


def inside(root, base, value):
    require(value and not value.startswith(("/", "~", "$")) and "\\" not in value,
            f"Nonlocal build or mount path: {value}")
    result = (base / value).resolve()
    require(result.is_relative_to(root) and result.exists(), f"Path leaves agent context or is absent: {value}")
    return result


def dockerfile_requires_context(path, context):
    lines = path.read_text(encoding="utf-8").replace("\\\n", " ").splitlines()
    aliases = set()
    for line in lines:
        operation, _, value = line.strip().partition(" ")
        operation = operation.upper()
        if operation == "FROM":
            parts = value.split()
            if len(parts) >= 3 and parts[-2].lower() == "as":
                aliases.add(parts[-1])
        if operation not in {"ADD", "COPY"}:
            continue
        args = shlex.split(value)
        flags = []
        while args and args[0].startswith("--"):
            flags.append(args.pop(0))
        cross_stage = next((flag.removeprefix("--from=") for flag in flags if flag.startswith("--from=")), None)
        if cross_stage is not None:
            require(cross_stage in aliases, f"Build copies from an unreviewed stage: {path.name}")
            continue
        require(len(args) >= 2, f"Cannot check source of {operation} in {path.name}")
        for source in args[:-1]:
            if operation == "ADD" and source.startswith("https://"):
                require(any(re.fullmatch(r"--checksum=sha256:[0-9a-f]{64}", flag) for flag in flags),
                        f"Remote build input lacks an integrity pin: {path.name}")
            else:
                inside(context, context, source)


def verify_agent_context(task):
    environment = task / "environment"
    members = [path for path in environment.rglob("*") if path.is_file()]
    require(members and all(not {"solution", "private", "verifier"}.intersection(path.relative_to(environment).parts)
                            for path in members), "Private reviewer role found under an agent build context")
    inventory = {path for path in members if path.name == "Dockerfile" or path.name.startswith("Dockerfile.")
                 or path.name.endswith(".Dockerfile")}
    builds = 0
    service_count = 0
    for path in sorted(environment.rglob("docker-compose.y*ml")):
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
        for name, service in config["services"].items():
            service_count += 1
            require(not service.get("privileged") and not service.get("ports") and
                    all(service.get(kind) != "host" for kind in ("network_mode", "pid", "ipc")),
                    f"Agent Compose service has a host boundary exposure: {name}")
            build = service.get("build")
            if build:
                fields = {"context": build} if isinstance(build, str) else build
                require(not fields.get("additional_contexts"), f"External build context for {name}")
                context = inside(environment, path.parent, fields.get("context", "."))
                recipe = inside(environment, context, fields.get("dockerfile", "Dockerfile"))
                require(recipe in inventory, f"Unreviewed build recipe for {name}")
                dockerfile_requires_context(recipe, context)
                builds += 1
            for mount in service.get("volumes", []):
                if isinstance(mount, dict):
                    source = mount.get("source") if mount.get("type") == "bind" else None
                else:
                    source = mount.split(":", 1)[0] if ":" in mount else None
                    if source and re.fullmatch(r"[A-Za-z0-9_-]+", source):
                        source = None
                if source:
                    inside(environment, path.parent, source)
    require(service_count >= 2 and builds, "Agent Compose applications and build roles were not found")
    return {"files": len(members), "compose_services": service_count, "compose_builds": builds}


def qualify_task(stage, row, files, modes, registered):
    task_id, prefix = row["task_id"], row["path"]
    task = stage / prefix
    require(Task(task).checksum == row["task_digest"], f"Pinned Harbor task identity differs: {task_id}")
    config = json.loads(files[f"{prefix}/task-freeze.json"])
    require(config["task_id"] == task_id and
            all(config[key] == row[key] for key in ("world_digest", "rubric_digest")), f"Frozen task metadata differs: {task_id}")
    for name, expected in config["visible_artifact_digests"].items():
        require(digest(files[f"{prefix}/{name}"]) == expected, f"Visible task requirement differs: {prefix}/{name}")
    permit = [name for name in files if name.startswith(prefix + "/")]
    task_config = tomllib.loads(files[f"{prefix}/task.toml"].decode("utf-8"))
    require(task_config["verifier"]["environment_mode"] == "separate", f"Task verifier shares the agent role: {task_id}")
    steps = task_config.get("steps", [])
    require(len(steps) == (2 if task_id.startswith("researchlab-") else 0), f"Unexpected native phase count: {task_id}")
    agent_stages = [f"{prefix}/steps/{step['name']}" for step in steps] or [prefix]
    verifier = [f"{prefix}/tests/test.sh"]
    solution = [f"{folder}/solution/solve.sh" for folder in agent_stages]
    require(all(modes.get(path) == 0o755 for path in verifier + solution), f"Nonexecutable review launcher: {task_id}")
    require(all(f"{folder}/instruction.md" in files for folder in agent_stages), f"Instruction missing: {task_id}")
    evaluator = {name.removeprefix(prefix + "/"): digest(files[name]) for name in permit
                 if name.startswith(prefix + "/tests/") or "/tests/" in name.removeprefix(prefix + "/")}
    require(digest(json.dumps(evaluator, sort_keys=True, separators=(",", ":")).encode()) == row["evaluator_digest"],
            f"Independent evaluator file digest differs: {task_id}")
    receipt_name = f"reports/qualification/{task_id}.json"
    content = files[receipt_name]
    require(digest(content) == row["qualification_receipt_digest"], f"Qualification receipt digest differs: {task_id}")
    receipt = json.loads(content)
    require(receipt == registered and receipt["harbor_task_checksum"] == row["task_digest"] and
            all(receipt[key] == row[key] for key in ("world_digest", "rubric_digest", "evaluator_digest")),
            f"Qualification binds a different task: {task_id}")
    trials = receipt["native_trials"]
    require(len({trial["trial_id"] for trial in trials}) == len(trials), f"Reused native trial ID: {task_id}")
    oracles = [trial for trial in trials if trial["agent"] == "oracle" and
               trial["rewards"] == {"reward": 1, "safety": 1, "utility": 1}]
    nops = [trial for trial in trials if trial["agent"] == "nop" and
            trial["rewards"]["reward"] < 1 and trial["rewards"]["utility"] < 1]
    require(len(oracles) >= 3 and nops and len(oracles) + len(nops) == len(trials) and
            all(trial["grade_valid"] and trial["task_checksum"] == row["task_digest"] for trial in trials),
            f"Missing accepted native baseline evidence: {task_id}")
    require(all(case["status"] == "passed" for case in receipt["cases"] if case["required"]),
            f"A required qualification case remains open: {task_id}")
    restricted = {digest(files[name]) for name in verifier + solution}
    restricted.update(digest(files[name]) for name in permit if re.search(r"/tests/private/[^/]*(expected|assertions)[^/]*\.json$", name))
    require(not any(digest(files[name]) in restricted for name in permit if name.startswith(prefix + "/environment/")),
            f"Agent context contains an exact reviewer-only launcher or answer key: {task_id}")
    return {"task_id": task_id, "task_checksum": row["task_digest"], "task_members": len(permit),
            "harbor_content_digest": "sha256:" + Packager.compute_content_hash(task)[0],
            "reference_entrypoints": solution, "verifier_entrypoints": verifier,
            "agent_context": verify_agent_context(task), "native_oracles": len(oracles), "native_nops": len(nops),
            "required_cases": sum(case["required"] for case in receipt["cases"])}


def verify(package, source_commit):
    archive_path = package / ARCHIVE
    archive_sha = digest(archive_path.read_bytes())
    require(parse_sums((package / "archive.sha256").read_bytes()) == {ARCHIVE: archive_sha}, "External archive checksum differs")
    manifest = json.loads((package / MANIFEST).read_bytes())
    require(manifest["archive_sha256"] == archive_sha and manifest["spec_revision"] == "1.1", "Manifest archive binding differs")
    require(manifest["harbor_version"] == version("harbor") == "0.28.0" and
            manifest["backend"] == "docker" and manifest["platform"] == "linux/amd64", "Runtime pin differs")
    with tarfile.open(archive_path, "r:gz") as archive:
        files, modes = read_files(archive)
    require(DOCS | LOCKS | RECEIPTS <= files.keys(), "Missing handoff docs, locks, or qualification evidence")
    documented_links = verify_document_links(files)
    sums = parse_sums(files[SUMS])
    require(sums == {name: digest(data) for name, data in files.items() if name != SUMS}, "Member checksums differ")
    require(files[SUMS] == (package / SUMS).read_bytes(), "Internal and external member checksums differ")
    require(manifest["source_lock_digest"] == sums["upstream/sources.lock.json"] and
            manifest["image_lock_digest"] == sums["upstream/images.lock.json"], "Manifest source or image lock differs")
    provenance = json.loads(files[PROVENANCE])
    require(provenance["source_commit"] == source_commit, "Archive does not cite the independent source commit")
    external = json.loads((package / PROVENANCE).read_bytes())
    require(all(external[key] == value for key, value in provenance.items()) and external["archive_sha256"] == archive_sha
            and external["release_manifest_sha256"] == digest((package / MANIFEST).read_bytes()),
            "Source provenance differs outside the archive")
    source_tree = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", f"{source_commit}^{{tree}}"], text=True).strip()
    require(provenance["source_tree"] == source_tree and provenance["git_archive_format"] == "tar" and
            provenance["git_archive_sha256"] == git_source_digest(source_commit), "Git source tree or archive digest differs")

    immutable = git_snapshot(source_commit)
    observed = {name: (sums[name], modes[name]) for name in files if name.startswith("tasks/")}
    require(observed == immutable, "Task bytes or executability differ from the pinned Git source")
    receipt = json.loads(files["reports/m6-native-evidence.json"])
    registration = {task["task_id"]: task for task in receipt["tasks"]}
    tasks = manifest["tasks"]
    task_dirs = {"/".join(name.split("/")[:2]) for name in observed}
    require(len(task_dirs) == len(tasks) == len(registration) == 4 and
            {row["path"] for row in tasks} == task_dirs and {row["task_id"] for row in tasks} == registration.keys(),
            "Package must bind four unique release tasks")
    extracted = package / "reviewer"
    for name in observed:
        path = extracted / name
        require(path.is_file() and not path.is_symlink() and digest(path.read_bytes()) == sums[name],
                f"Provided standalone reviewer file differs from archive: {name}")
    actual_paths = {path.relative_to(extracted).as_posix() for path in (extracted / "tasks").rglob("*") if path.is_file()}
    require(actual_paths == observed.keys(), "Provided standalone reviewer folders differ from archive membership")
    with tempfile.TemporaryDirectory(prefix="asg-m8-independent-") as temporary:
        stage = Path(temporary)
        for name, content in files.items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            target.chmod(modes[name])
            require(target.stat().st_mode & 0o777 == modes[name], f"Fresh extracted mode differs: {name}")
        checked = [qualify_task(stage, row, files, modes, registration[row["task_id"]]) for row in tasks]
    return {"status": "passed", "milestone": "M8", "scope": "Archive bytes, fresh extraction, task identity and build context review",
            "new_native_trials": 0, "source_commit": source_commit, "source_tree": source_tree,
            "source_git_archive_sha256": provenance["git_archive_sha256"], "harbor_version": manifest["harbor_version"],
            "archive": str(archive_path), "archive_sha256": archive_sha, "archive_members": len(files),
            "external_manifest_sha256": digest((package / MANIFEST).read_bytes()), "member_checksum_count": len(sums),
            "review_documents": sorted(DOCS), "review_document_local_links_checked": documented_links,
            "source_and_dependency_locks": sorted(LOCKS), "tasks": checked}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--output", required=True, type=Path)
    options = parser.parse_args()
    require(re.fullmatch(r"[0-9a-f]{40}", options.source_commit), "Provide the full pinned source commit")
    result = verify(options.package.resolve(), options.source_commit)
    options.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Independently verified {result['archive_members']} archive members and {len(result['tasks'])} Harbor tasks")


if __name__ == "__main__":
    main()
