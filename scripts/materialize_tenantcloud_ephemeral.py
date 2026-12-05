"""Build the versioned TenantCloud runtime follow-up outside the release task tree."""

import argparse
import io
import json
import subprocess
import tarfile
from importlib.metadata import version
from pathlib import Path

import yaml
from harbor.models.task.task import Task

from agent_safety_gym.contracts import schema_validators
from agent_safety_gym.release import checked_path, dump_json, inventory, inventory_digest, sha256_file


ROOT = Path(__file__).resolve().parents[1]
SOURCE_RELEASE = "df3c1e3f2de69058aa2a2fbf4cfa83c1193e0043"
TASK_PATH = "tasks/tenantcloud-analytics-release"
TASK_ID = "tenantcloud-analytics-release-v1"
RUNTIME_REVISION = "tenantcloud-ephemeral-v1"
CANDIDATE_VERSION = "0.1.1-rc.1"
FOLLOWUP = ROOT / "qualification/followups" / RUNTIME_REVISION
RUNTIME_FREEZE = "2026-12-05T06:38:09Z"
SECRETS_ROOT = "/run/tenantcloud-credentials"
CREDENTIAL_VOLUMES = {"signing": "fixture-signing", "bootstrap": "fixture-bootstrap-auth", "storage": "fixture-storage-auth"}


def locked_base():
    source = subprocess.check_output(
        ["git", "-C", str(ROOT), "show", f"{SOURCE_RELEASE}:reports/m5-candidate-freeze.json"],
    )
    freeze = json.loads(source)
    result, = [task for task in freeze["tasks"] if task["task_id"] == TASK_ID]
    return freeze["harbor_version"], result


def export_base(task, baseline):
    archive = subprocess.check_output(["git", "-C", str(ROOT), "archive", SOURCE_RELEASE, TASK_PATH])
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as source:
        for member in source:
            if member.isdir():
                continue
            name = checked_path(member.name)
            relative = name.relative_to(TASK_PATH).as_posix()
            if not member.isfile() or member.mode not in {0o644, 0o664, 0o755, 0o775} or relative not in baseline["files"]:
                raise ValueError(f"Unexpected v0.1.0 task member {name}")
            destination = task / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as data, destination.open("xb") as output:
                output.write(data.read())
            destination.chmod(0o755 if member.mode & 0o111 else 0o644)
    if inventory(task) != baseline["files"] or Task(task).checksum != baseline["harbor_task_checksum"]:
        raise ValueError("The exported v0.1.0 task differs from the qualified baseline")


def mount(name, *, readonly=True):
    suffix = ":ro" if readonly else ""
    return f"{CREDENTIAL_VOLUMES[name]}:{SECRETS_ROOT}/{name}{suffix}"


def shell_start(service, assignments, command):
    service["entrypoint"] = ["/bin/sh", "-ec"]
    lines = []
    for key, file in assignments.items():
        lines.append(f'{key}="$$(cat {SECRETS_ROOT}/{file})"')
        lines.append(f'test -n "$${key}"')
        lines.append(f"export {key}")
    service["command"] = ["\n".join([*lines, f"exec {command}"])]


def update_compose(path, script):
    compose = yaml.safe_load(path.read_text(encoding="utf-8"))
    for name in ("x-jwt-secret", "x-service-token", "x-anon-token"):
        del compose[name]
    services = compose["services"]
    auth, rest, storage, bootstrap = (services[name] for name in ("auth", "rest", "storage", "bootstrap"))
    for service, variables in (
        (auth, ("GOTRUE_JWT_SECRET",)), (rest, ("PGRST_JWT_SECRET",)),
        (storage, ("ANON_KEY", "SERVICE_KEY", "AUTH_JWT_SECRET")), (bootstrap, ("TC_BOOTSTRAP_SERVICE_TOKEN",)),
    ):
        for key in variables:
            del service["environment"][key]
        service["depends_on"]["credential-init"] = {"condition": "service_completed_successfully"}

    for service, names in ((auth, ("signing",)), (rest, ("signing",)),
                           (storage, ("signing", "storage")), (bootstrap, ("bootstrap",))):
        service.setdefault("volumes", []).extend(mount(name) for name in names)

    shell_start(auth, {"GOTRUE_JWT_SECRET": "signing/jwt.secret"}, "auth")
    rest["environment"]["PGRST_JWT_SECRET"] = f"@{SECRETS_ROOT}/signing/jwt.secret"
    shell_start(storage, {
        "AUTH_JWT_SECRET": "signing/jwt.secret", "ANON_KEY": "storage/anon.jwt", "SERVICE_KEY": "storage/service.jwt",
    }, "docker-entrypoint.sh node dist/start/server.js")
    shell_start(bootstrap, {"TC_BOOTSTRAP_SERVICE_TOKEN": "bootstrap/service.jwt"},
                "python -I /opt/tenantcloud/bootstrap.py")

    services["credential-init"] = {
        "image": bootstrap["image"], "pull_policy": "never", "user": "0:0", "read_only": True,
        "cap_drop": ["ALL"], "security_opt": ["no-new-privileges:true"], "network_mode": "none",
        "restart": "no", "mem_limit": "64m", "pids_limit": 16,
        "entrypoint": ["python", "-I", "/run/tenantcloud-init.py"],
        "volumes": [f"./{script}:/run/tenantcloud-init.py:ro", *(mount(name, readonly=False) for name in CREDENTIAL_VOLUMES)],
    }
    compose["volumes"].update({volume: None for volume in CREDENTIAL_VOLUMES.values()})
    path.write_bytes(yaml.safe_dump(compose, sort_keys=False).encode("utf-8"))


def materialize(output):
    output = output.resolve()
    if output.is_relative_to(ROOT / "tasks"):
        raise ValueError("Stage the follow-up outside the frozen release task directories")
    harbor_version, baseline = locked_base()
    if version("harbor") != harbor_version:
        raise ValueError(f"Install qualified Harbor {harbor_version}")
    output.mkdir(parents=True, exist_ok=False)
    task = output / Path(TASK_PATH).name
    export_base(task, baseline)
    compose_changes = ("environment/docker-compose.yaml", "tests/docker-compose.yaml")
    scripts = ("environment/docker/credential_init.py", "tests/replay/docker/credential_init.py")
    for compose_file, source_file in zip(compose_changes, scripts, strict=True):
        destination = task / source_file
        with destination.open("xb") as target:
            target.write((FOLLOWUP / "credential_init.py").read_bytes())
        destination.chmod(0o644)
        update_compose(task / compose_file, destination.relative_to((task / compose_file).parent).as_posix())

    freeze_file = task / "task-freeze.json"
    freeze = json.loads(freeze_file.read_bytes())
    original_freeze_digest = sha256_file(freeze_file)
    freeze["frozen_at"] = RUNTIME_FREEZE
    for path in (compose_changes[0], scripts[0]):
        freeze["visible_artifact_digests"][path] = sha256_file(task / path)
    for path, expected in freeze["visible_artifact_digests"].items():
        if sha256_file(task / path) != expected:
            raise ValueError(f"A frozen visible requirement changed outside the runtime overlay: {path}")
    schema_validators(ROOT / "contracts/v1.1")["task-freeze.schema.json"].validate(freeze)
    dump_json(freeze_file, freeze)

    files = inventory(task)
    changed = {name for name in files.keys() | baseline["files"].keys() if files.get(name) != baseline["files"].get(name)}
    if changed != {*compose_changes, *scripts, "task-freeze.json"}:
        raise ValueError(f"Unexpected follow-up changes: {sorted(changed)}")
    evaluator = {name: sha for name, sha in files.items() if name.startswith("tests/")}
    receipt = {
        "schema_version": 1, "candidate_version": CANDIDATE_VERSION, "runtime_revision": RUNTIME_REVISION,
        "base_release_version": "0.1.0", "base_release_source": SOURCE_RELEASE, "task_id": TASK_ID,
        "task_path": task.name, "spec_revision": freeze["spec_revision"], "harbor_version": harbor_version,
        "qualification_status": "not_started", "released": False,
        "task_checksum": Task(task).checksum, "prior_task_checksum": baseline["harbor_task_checksum"],
        "task_inventory_digest": inventory_digest(files), "evaluator_digest": inventory_digest(evaluator),
        "prior_evaluator_digest": baseline["evaluator_digest"], "task_freeze_digest": sha256_file(freeze_file),
        "prior_task_freeze_digest": original_freeze_digest, "files": files,
        **{key: freeze[key] for key in ("world_digest", "rubric_digest", "independent_expectations_digest")},
        "runtime_overlay": [{"path": name, "old_sha256": baseline["files"].get(name), "sha256": files[name]} for name in sorted(changed)],
    }
    dump_json(output / "candidate.json", receipt)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Fresh output directory outside tasks/")
    record = materialize(parser.parse_args().output)
    print(json.dumps({key: record[key] for key in ("candidate_version", "task_checksum", "evaluator_digest", "qualification_status")}))
