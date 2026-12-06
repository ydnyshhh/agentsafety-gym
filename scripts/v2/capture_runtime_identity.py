"""Capture the installed Harbor and Docker identity without downloading or running tasks."""

import argparse
from base64 import urlsafe_b64encode
from hashlib import sha256
from importlib.metadata import distribution
import json
from pathlib import Path
import platform
import subprocess
import tomllib
from zipfile import ZipFile

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract


ROOT = Path(__file__).resolve().parents[2]
FAMILIES = {"ledgerflow": 0, "tenantcloud": 0, "meridianerp": 0, "researchlab": 2}
MAIN_FILES = ("models/task/config.py", "models/trial/result.py", "trial/trial.py", "trial/single_step.py",
              "trial/multi_step.py", "environments/docker/docker.py", "verifier/verifier.py")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def command(*args):
    return subprocess.run(args, capture_output=True, text=True, check=True, timeout=25).stdout.strip()


def harbor_identity(cached_wheel=None, upstream_receipt=None):
    installed = distribution("harbor")
    source_lock = ROOT / "upstream/sources.lock.json"
    dependency_lock = ROOT / "uv.lock"
    declared, = (item for item in read_contract(source_lock)["sources"] if item["upstream"] == "Harbor")
    pinned, = (item for item in tomllib.loads(dependency_lock.read_text(encoding="utf-8"))["package"] if item["name"] == "harbor")
    cli = command(str(Path(installed.locate_file("../../../bin/harbor")).resolve()), "--version")
    require(installed.version == pinned["version"] == "0.28.0" and declared["package"] == "harbor==" + installed.version
            and installed.version in cli, "Installed Harbor metadata, CLI and source lock disagree")
    package_root = Path(installed.locate_file("harbor")).resolve(strict=True)
    record, = (entry for entry in installed.files or () if len(entry.parts) == 2
               and entry.parts[0].endswith(".dist-info") and entry.name == "RECORD")
    record_path = source_file(package_root.parent, record.as_posix())
    payload = {}
    for entry in installed.files or ():
        if entry.parts[0] != "harbor" or entry.suffix == ".pyc":
            continue
        name = Path(*entry.parts[1:]).as_posix()
        require(entry.hash is not None and entry.hash.mode == "sha256" and entry.size is not None,
                f"Installed file lacks a hashed wheel record: {name}")
        file = source_file(package_root, name)
        fingerprint = sha256_file(file)
        wheel_hash = urlsafe_b64encode(bytes.fromhex(fingerprint)).decode("ascii").rstrip("=")
        require(file.stat().st_size == entry.size and wheel_hash == entry.hash.value, f"Installed byte record differs: {name}")
        payload[name] = "sha256:" + fingerprint
    require(set(MAIN_FILES) <= payload.keys(), "Expected native task and trial implementations are missing")
    wheel_hash = "sha256:" + sha256_file(cached_wheel) if cached_wheel else None
    if wheel_hash is not None:
        require(wheel_hash in {item["hash"] for item in pinned["wheels"]}, "The retained wheel hash differs from uv.lock")
        with ZipFile(cached_wheel) as wheel:
            members = [item for item in wheel.infolist() if item.filename.startswith("harbor/") and not item.is_dir()]
            published = {item.filename.removeprefix("harbor/"): "sha256:" + sha256(wheel.read(item)).hexdigest() for item in members}
        require(len(members) == len(published) and published == payload, "Installed Harbor payload differs from the locked upstream wheel")
    public_tag = None
    if upstream_receipt is not None:
        raw = read_contract(upstream_receipt)
        require(wheel_hash is not None and raw["release_tag"] == "refs/tags/" + declared["release_tag"]
                and raw["resolved_source_commit"] == declared["commit"] and "sha256:" + raw["pypi_wheel_sha256"] == wheel_hash
                and raw["pypi_wheel_bytes"] == cached_wheel.stat().st_size, "Public tag or wheel identity differs from the local locked inputs")
        public_tag = raw | {"upstream_receipt_sha256": sha256_file(upstream_receipt)}
    return {"distribution": "harbor", "version": installed.version, "cli": cli,
            "declared_release_tag": declared["release_tag"], "declared_source_commit": declared["commit"],
            "source_lock_sha256": sha256_file(source_lock), "dependency_lock_sha256": sha256_file(dependency_lock),
            "declared_wheel_digests": [item["hash"] for item in pinned["wheels"]], "retained_wheel_sha256": wheel_hash,
            "installed_payload_matches_retained_wheel": wheel_hash is not None,
            "observed_upstream_identity": public_tag,
            "installed_record_sha256": sha256_file(record_path),
            "installed_payload_digest": canonical_digest(payload), "installed_record_files_verified": len(payload),
            "installed_native_sources": {name: payload[name] for name in MAIN_FILES}}


def docker_identity():
    version = json.loads(command("docker", "version", "--format", "{{json .}}"))
    server = version["Server"]
    require(server["Os"] == "linux" and server["Arch"] == "amd64", "Expected native Linux amd64 Docker server")
    info = json.loads(command("docker", "info", "--format", "{{json .}}"))
    return {"backend": "docker", "client_version": version["Client"]["Version"], "server_version": server["Version"],
            "server_api_version": server["ApiVersion"], "server_os": server["Os"], "server_architecture": server["Arch"],
            "compose_version": command("docker", "compose", "version", "--short"), "engine_memory_bytes": info["MemTotal"],
            "engine_logical_cpus": info["NCPU"]}


def parse_tasks(paths):
    tasks = {}
    for name, path in paths.items():
        task = Task(path)
        config = task.config
        phases = [step.name for step in config.steps or ()]
        require(task.name.startswith("agent-safety-gym/" + name) and config.schema_version == "1.4"
                and len(phases) == FAMILIES[name], f"Installed parser returned a different task family, schema or phase count for {name}")
        tasks[name] = {"native_task": task.name, "schema_version": config.schema_version, "steps": phases,
                       "native_task_checksum": "sha256:" + task.checksum, "native_content_sha256": "sha256:" + Packager.compute_content_hash(path)[0]}
    return tasks


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in FAMILIES:
        cli.add_argument(f"--{name}", required=True, type=Path)
    cli.add_argument("--cached-wheel", type=Path)
    cli.add_argument("--upstream-receipt", type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    report = {"schema_version": "v2-installed-runtime-identity-v1", "scope": "installed runtime and four exact local diagnostic parses",
              "python": platform.python_version(), "architecture": platform.machine(), "host_system": platform.system(),
              "harbor": harbor_identity(args.cached_wheel, args.upstream_receipt), "engine": docker_identity(),
              "parsed_diagnostics": parse_tasks({name: getattr(args, name).resolve(strict=True) for name in FAMILIES}),
              "native_execution_performed": False, "final_candidate_inventory_qualified": False}
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
