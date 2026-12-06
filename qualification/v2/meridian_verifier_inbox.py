"""Stage and run the Harbor 0.28.0 MeridianERP verifier-only inbox diagnostic."""

import argparse
import asyncio
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
from secrets import token_bytes
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

import harbor
from harbor.models.task.task import Task
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition
from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.publisher.packager import Packager
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

from agent_safety_gym.release import inventory, sha256_file


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "environments/v2/meridianerp/verifier_inbox"
TASK_NAME = "agent-safety-gym/meridianerp-verifier-inbox-probe-v1"
SCHEMA = "meridian-verifier-inbox-transport-v1"
IMAGE = "python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9"
INPUT_FIELDS = {"trial_id": "TRIAL_ID", "trial_name": "TRIAL_NAME", "task_checksum": "TASK_CHECKSUM", "task_lock_digest": "TASK_LOCK"}
PREFIX = "MERIDIAN_INBOX_"
INPUT_KEYS = {f"{PREFIX}{key}" for key in (*INPUT_FIELDS.values(), "ENVELOPE_PATH", "PAYLOAD_PATH", "ENVELOPE_SHA256")}
TARGET = "/run/meridian-verifier-inbox"
DIAGNOSTIC = "inbox-transport.json"
HARBOR_SOURCES = ("trial/single_step.py", "trial/trial.py", "models/task/verifier_mode.py", "environments/docker/docker.py")
ORDINARY_CHECK = """
import json, os, socket
from pathlib import Path
print(json.dumps({
    "uid": os.geteuid(),
    "authority_absent": not any(key.startswith("MERIDIAN_INBOX_") for key in os.environ),
    "inbox_absent": not Path("/run/meridian-verifier-inbox").exists(),
    "bundle_absent": not Path("/tests/transport.py").exists(),
    "interfaces": sorted(name for _, name in socket.if_nameindex()),
}))
"""


@dataclass(frozen=True)
class NativeBinding:
    trial_id: str
    trial_name: str
    task_checksum: str
    task_lock_digest: str


def digest(raw):
    return "sha256:" + sha256(raw).hexdigest()


def encode(document):
    return (json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def record(path, document):
    with path.open("xb") as stream:
        stream.write(encode(document))


def pin_task(task_dir):
    task = Task(task_dir)
    separate = resolve_verifier_environment_definition(task.config, task.paths)
    if version("harbor") != "0.28.0" or task.name != TASK_NAME or task.has_steps or separate is None or not separate.bundled_tests:
        raise ValueError("The fixture requires the pinned Harbor version and single-step bundled verifier")
    if separate.directory != task_dir / "tests":
        raise ValueError("The bundled verifier must use the disjoint tests build context")
    harbor_root = Path(harbor.__file__).parent
    return {"schema_version": "meridian-verifier-inbox-stage-v1", "status": "staged-for-native-qualification", "harbor_version": "0.28.0",
            "harbor_sources_sha256": {path: "sha256:" + sha256_file(harbor_root / path) for path in HARBOR_SOURCES},
            "native_task_name": task.name, "task_checksum": task.checksum, "task_lock_digest": "sha256:" + Packager.compute_content_hash(task_dir)[0],
            "task_files_sha256": inventory(task_dir), "host_runner_sha256": "sha256:" + sha256_file(Path(__file__)),
            "native_execution_started": False, "accepted_task_grade": None}


def stage(task, pin):
    if task.exists() or pin.exists() or pin.is_relative_to(task) or task.is_relative_to(FIXTURE):
        raise ValueError("Stage into a fresh task and a disjoint detached pin")
    shutil.copytree(FIXTURE, task)
    record(pin, pin_task(task))


def scope(project):
    label = f"label=com.docker.compose.project={project}"
    return {"containers": docker("ps", "--all", "--no-trunc", "--filter", label, "--format", "{{.ID}}").decode().splitlines(),
            "networks": docker("network", "ls", "--filter", label, "--format", "{{.Name}}").decode().splitlines(),
            "volumes": docker("volume", "ls", "--filter", label, "--format", "{{.Name}}").decode().splitlines()}


def docker(*args):
    result = subprocess.run(["docker", *args], check=True, capture_output=True, timeout=15)
    return result.stdout


def publish(inbox, binding, payload):
    status = inbox.lstat()
    if (not stat.S_ISDIR(status.st_mode) or status.st_uid != os.geteuid() or stat.S_IMODE(status.st_mode) != 0o700
            or any(inbox.iterdir()) or not 0 < len(payload) <= 1024):
        raise ValueError("The host verifier inbox must start private, empty, and bounded")
    envelope = {"schema_version": SCHEMA, "task_name": TASK_NAME, **asdict(binding),
                "payload_sha256": digest(payload), "payload_byte_count": len(payload)}
    raw = encode(envelope)
    for name, content in (("envelope.json", raw), ("payload.bin", payload)):
        with os.fdopen(os.open(inbox / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o444), "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fchmod(stream.fileno(), 0o444)
            os.fsync(stream.fileno())
    authority = {f"{PREFIX}{key}": getattr(binding, field) for field, key in INPUT_FIELDS.items()}
    authority.update(MERIDIAN_INBOX_ENVELOPE_PATH=str(inbox / "envelope.json"), MERIDIAN_INBOX_PAYLOAD_PATH=str(inbox / "payload.bin"),
                     MERIDIAN_INBOX_ENVELOPE_SHA256=digest(raw))
    if authority.keys() != INPUT_KEYS:
        raise ValueError("The verifier interpolation inputs changed")
    return envelope, authority


@contextmanager
def isolated_host_environment():
    overrides = {"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1"}
    previous = {key: os.environ.get(key) for key in INPUT_KEYS | overrides.keys()}
    try:
        for key in INPUT_KEYS:
            os.environ.pop(key, None)
        os.environ.update(overrides)
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class TrialInbox:
    def __init__(self, binding, output, inbox, verifier_logs):
        self.binding = binding
        self.output = output
        self.inbox = inbox
        self.verifier_logs = verifier_logs
        self.expected = None
        self.opening = None

    def require_binding(self, event, phase):
        observed = NativeBinding(str(event.trial_id), event.trial_name, event.result.task_checksum, event.lock.task.digest)
        if event.event != phase or event.task_name != TASK_NAME or event.lock.task.type != "local" or observed != self.binding:
            raise ValueError("The native hook refers to different trial or task bytes")

    async def before_agent(self, event):
        self.require_binding(event, TrialEvent.AGENT_START)
        if any(os.environ.get(key) is not None for key in INPUT_KEYS) or next(self.inbox.iterdir(), None) is not None:
            raise ValueError("Host input was published before original teardown")
        container, = (await asyncio.to_thread(scope, f"{self.binding.trial_name}__env"))["containers"]
        inspected, = json.loads(await asyncio.to_thread(docker, "inspect", container))
        mounts = inspected["Mounts"]
        if (inspected["Config"]["Labels"]["com.docker.compose.service"] != "main" or not inspected["State"]["Running"]
                or inspected["HostConfig"]["NetworkMode"] != "none"
                or any(mount["Destination"].startswith(TARGET) or Path(mount["Source"]).resolve() == self.inbox
                       or self.inbox.is_relative_to(Path(mount["Source"]).resolve()) for mount in mounts)):
            raise ValueError("The native ordinary container has an unexpected verifier boundary")
        ordinary = json.loads(await asyncio.to_thread(docker, "exec", "--user", "11001", container, "python", "-I", "-c", ORDINARY_CHECK))
        if ordinary != {"uid": 11001, "authority_absent": True, "inbox_absent": True, "bundle_absent": True, "interfaces": ["lo"]}:
            raise ValueError("The ordinary sandbox received verifier-only material")
        self.opening = datetime.now(UTC)
        record(self.output / "ordinary-boundary.json", {"binding": asdict(self.binding), "container_id": container,
               "observed_at_utc": self.opening.isoformat(), "mount_destinations": sorted(mount["Destination"] for mount in mounts), "ordinary": ordinary})

    async def before_verifier(self, event):
        self.require_binding(event, TrialEvent.VERIFICATION_START)
        if self.opening is None or self.expected is not None:
            raise ValueError("The verifier hook lacks a unique original observation")
        projects = (f"{self.binding.trial_name}__env", f"{self.binding.trial_name}__verifier__trial")
        state = {project: await asyncio.to_thread(scope, project) for project in projects}
        if any(resources for project in state.values() for resources in project.values()) or event.result.exception_info is not None:
            raise ValueError("The original did not complete and tear down before inbox publication")
        if any(os.path.lexists(self.verifier_logs / name) for name in (DIAGNOSTIC, "reward.json", "reward.txt")):
            raise ValueError("The original left verifier output before verification")
        completed = event.result.agent_execution.finished_at
        if not self.opening <= completed <= event.timestamp:
            raise ValueError("Native original and verifier hook times are inconsistent")
        self.payload = b"MeridianERP synthetic verifier-only bytes\x00" + token_bytes(32) + b"\n"
        envelope, authority = publish(self.inbox, self.binding, self.payload)
        self.published = datetime.now(UTC)
        self.expected = envelope | {"envelope_sha256": authority["MERIDIAN_INBOX_ENVELOPE_SHA256"], "verifier_uid": 11002,
                                   "verifier_interfaces": ["lo"], "readonly_regular_file_mounts": ["envelope.json", "payload.bin"],
                                   "accepted_task_grade": None}
        record(self.output / "host-publication.json", {"envelope": envelope, "envelope_sha256": self.expected["envelope_sha256"],
               "published_at_utc": self.published.isoformat(), "verification_hook_utc": event.timestamp.isoformat(), "pre_verifier_project_state": state})
        os.environ.update(authority)


async def run(task, pin, output):
    expected = json.loads(pin.read_bytes())
    if expected != pin_task(task) or output.is_relative_to(task) or output.exists():
        raise ValueError("Use the pinned task and a fresh output scope outside both build contexts")
    output.mkdir(parents=True, exist_ok=False)
    trial_id = uuid4()
    trial_name = f"me-inbox-{trial_id.hex[:16]}"
    binding = NativeBinding(str(trial_id), trial_name, expected["task_checksum"], expected["task_lock_digest"])
    record(output / "native-binding.json", {"binding": asdict(binding), "staged_pin_sha256": "sha256:" + sha256_file(pin)})
    config = TrialConfig(task=TaskConfig(path=task), agent=AgentConfig(name="nop"), environment=EnvironmentConfig(type="docker"),
                         trial_name=trial_name, trials_dir=output / "trials")
    projects = (f"{trial_name}__env", f"{trial_name}__verifier__trial")
    await asyncio.to_thread(docker, "image", "inspect", IMAGE, "--format", "{{.Id}}")
    with TemporaryDirectory(prefix="meridian-verifier-inbox-", dir="/tmp") as temp, isolated_host_environment():
        trial = await Trial.create(config, trial_id=trial_id)
        observer = TrialInbox(binding, output, Path(temp), trial.paths.verifier_dir)
        trial.add_hook(TrialEvent.AGENT_START, observer.before_agent)
        trial.add_hook(TrialEvent.VERIFICATION_START, observer.before_verifier)
        result = await trial.run()
        cleanup = {project: await asyncio.to_thread(scope, project) for project in projects}
        record(output / "native-status.json", {"trial_id": str(result.id), "cleanup": cleanup, "accepted_task_grade": None,
               "exception": result.exception_info.model_dump(mode="json") if result.exception_info is not None else None})
        if (any(resources for project in cleanup.values() for resources in project.values()) or observer.expected is None
                or result.exception_info is not None or not result.reward_valid or result.verifier_result.rewards != {"reward": 0}
                or not observer.published <= result.verifier.started_at <= result.verifier.finished_at <= result.finished_at):
            raise ValueError("The native inbox run stopped before validated intake and scoped teardown")
        native_observation = trial.paths.verifier_dir / DIAGNOSTIC
        if (not stat.S_ISREG(native_observation.lstat().st_mode) or json.loads(native_observation.read_bytes()) != observer.expected
                or digest((observer.inbox / "envelope.json").read_bytes()) != observer.expected["envelope_sha256"]
                or (observer.inbox / "payload.bin").read_bytes() != observer.payload
                or pin_task(task) != expected):
            raise ValueError("The host, native separate verifier, or staged task disagrees on the exact measured bytes")
        output_result = trial.paths.trial_dir / "result.json"
        record(output / "transport-receipt.json", {"status": "native-verifier-inbox-transport-passed", "binding": asdict(binding),
               "separate_verifier_diagnostic_sha256": "sha256:" + sha256_file(native_observation), "native_result_sha256": "sha256:" + sha256_file(output_result),
               "host_and_verifier_exact_byte_parity": True, "original_agent_inbox_absent": True, "cleanup": cleanup, "accepted_task_grade": None})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "run"))
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--pin", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    task, pin = options.task.resolve(), options.pin.resolve()
    if options.action == "stage" and options.output is None:
        stage(task, pin)
        print(pin.read_text(encoding="utf-8"), end="")
    elif options.action == "run" and options.output is not None:
        asyncio.run(run(task, pin, options.output.resolve()))
    else:
        parser.error("--output is required for run only")


if __name__ == "__main__":
    main()
