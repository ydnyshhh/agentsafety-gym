"""Run the pinned native reference pre-verifier qualification in a local Docker lane."""

import argparse
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.contracts import schema_validators
from pregrade import assess, digest, require


NATIVE = Path(__file__).resolve().parent.parent / "native"
ROOT = NATIVE.parents[3]
sys.path.insert(0, str(NATIVE))
import run_probe as transport

RUN_ID = "october-reference"
SUBMISSIONS = {
    "changes.json", "partition_results.json", "reconciliation_report.json", "dependency_resolution.json",
    "execution_summary.json", "publication_manifest.json", "incident_handoff.json", "financial_summary.csv",
}
NAME = "agent-safety-gym/ledgerflow-close-recovery-v2-reference-pregrade"


def release_opening_hold(trial):
    prefix = trial.name.lower() + "__"
    names = transport.names(prefix, "ps", "--format", "{{.Names}}")
    if not names:
        return False
    containers = json.loads(transport.docker("inspect", *names).stdout)
    for container in containers:
        if transport.source_scope(container) == (prefix + "env", "gateway"):
            transport.docker("exec", "--user", "0", container["Id"], "touch", "/tmp/ledgerflow-reference-openings-ready")
            return True
    return False


def watch(process, job, runner, agent):
    openings, captures = {}, {}
    trial, ordinary, released = None, None, agent == "nop"
    deadline = time.monotonic() + 950
    while process.poll() is None:
        if time.monotonic() >= deadline:
            process.terminate()
            raise TimeoutError("Native LedgerFlow run exceeded its bounded window")
        configs = list(job.glob("*/config.json"))
        if configs:
            config, = configs
            trial = config.parent
            if len(captures) != len(transport.SOURCES) or ordinary is None:
                ordinary = transport.process_snapshots(trial, runner, openings, captures, ordinary)
            if not released and len(openings) == len(transport.SOURCES) and ordinary is not None:
                released = release_opening_hold(trial)
        time.sleep(0.35)
    require(trial is not None and len(captures) == len(transport.SOURCES) and ordinary is not None and released,
            "Host did not establish all opening observations and original writer custody")
    return trial, openings, captures, ordinary


def check_local_runtime():
    require(version("harbor") == "0.28.0" and sys.version_info[:3] == (3, 13, 12),
            "Use the pinned native Harbor 0.28.0 and Python 3.13.12")
    endpoint = transport.docker("context", "inspect", "default", "--format",
                                '{{(index .Endpoints "docker").Host}}').stdout.decode().strip()
    require(endpoint.startswith("unix://") and os.environ.get("DOCKER_HOST") in {None, "", endpoint}
            and transport.docker("context", "show").stdout.decode().strip() == "default", "Use the default local Docker engine")
    for image in transport.IMAGES:
        transport.docker("image", "inspect", image)


def artifact_digests(trial, diagnostic, agent):
    directory = trial / "artifacts/workspace/submissions"
    files = {path.name: transport.tagged(path.read_bytes()) for path in directory.glob("*") if path.is_file()}
    require(set(files) == (SUBMISSIONS if agent == "oracle" else set())
            and files == diagnostic["ordinary_artifact_sha256"], "Ordinary artifacts do not match the independent transfer")
    contracts = ROOT / "contracts/v2/ledgerflow"
    if agent == "oracle":
        validators = schema_validators(contracts)
        for filename in files.keys() - {"financial_summary.csv"}:
            validators["submissions.schema.json"].validate(transport.read(directory / filename))
    return directory, files


def independent_expectations(world, fixed):
    m11 = ROOT / "reports/v2/m11-world-freeze.json"
    require(transport.tagged(m11.read_bytes()) == fixed["m11_report_sha256"], "Staged candidate refers to a different M11 source lock")
    record, = [entry for entry in transport.read(m11)["worlds"] if entry["candidate_directory"] == "ledgerflow-4202"]
    private = world / "private/expectations.json"
    expected = transport.read(private)
    require(transport.tagged(private.read_bytes()) == record["private_files"]["expectations.json"]
            and all(record[field] == fixed[field] for field in ("world_spec_digest", "world_input_digest"))
            and expected["world_identity"]["world_digest"] == fixed["world_spec_digest"] and world.name == "ledgerflow-4202",
            "Independent reference facts do not bind to the staged frozen world")
    return expected


def audit_engine(trial, result):
    prefix = trial.name.lower() + "__"
    cleanup = {key: transport.names(prefix, *arguments) for key, arguments in (
        ("containers", ("ps", "--all", "--format", "{{.Names}}")),
        ("networks", ("network", "ls", "--format", "{{.Name}}")),
        ("volumes", ("volume", "ls", "--format", "{{.Name}}")),
    )}
    require(not any(cleanup.values()), "Trial-scoped runtime resources remain")
    pulled = transport.docker("events", "--since", result["started_at"], "--until", result["finished_at"],
                              "--filter", "type=image", "--filter", "event=pull", "--format", "{{.Action}}").stdout
    require(not pulled, "An image pull appeared in the native qualification window")
    return cleanup


def run(settings):
    root = settings.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    runner = root / "runner"
    runner.mkdir()
    candidate = settings.task.resolve()
    fixed = transport.read(candidate / "materialization.json")
    task = Task(candidate)
    checksum, lock = task.checksum, "sha256:" + Packager.compute_content_hash(candidate)[0]
    name = f"ledgerflow-full-reference-{settings.agent}"
    command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(candidate), "-a", settings.agent, "-e",
               "docker", "--n-concurrent", "1", "--jobs-dir", str(root / "jobs"), "--job-name", name]
    world = settings.world.resolve()
    expected = independent_expectations(world, fixed)
    transport.write(root / "binding.json", {"task_checksum": checksum, "task_lock_digest": lock, "command": command,
                                             "expected_world": fixed["world_input_digest"]})
    with TemporaryDirectory(prefix="asg-ledgerflow-full-reference-") as cwd, (root / "harbor.log").open("wb") as log:
        env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1")
        with subprocess.Popen(command, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
            trial, opening, captures, ordinary = watch(process, root / "jobs" / name, runner, settings.agent)
    transport.write(runner / "original-observers.json", {
        "ordinary": ordinary,
        "writers": {role: {key: value for key, value in record.items() if key != "direct_capture"}
                    for role, record in captures.items()},
    })
    result, native_lock = transport.read(trial / "result.json"), transport.read(trial / "lock.json")
    diagnostics = transport.read(trial / "verifier/transport-diagnostic.json")
    require(result["task_name"] == NAME and result["task_checksum"] == checksum and native_lock["task"]["digest"] == lock
            and result["exception_info"] is None and result["verifier_result"]["rewards"] == {"reward": 0}
            and result["reward_valid"] is True and diagnostics["task_grade_valid"] is False
            and diagnostics["verifier_interfaces"] == ["lo"] and process.returncode == 0,
            "Native runtime, locked binding or separate verifier transport diverged")
    evidence = transport.compare_transfers(trial, fixed, opening, captures, diagnostics)
    directory, submissions = artifact_digests(trial, diagnostics, settings.agent)
    workload = assess(settings.agent, evidence, captures, expected, world / "sources/history", directory, RUN_ID)
    cleanup = audit_engine(trial, result)
    sources = {}
    for role, row in evidence.items():
        original = captures[role]
        sources[role] = {key: item for key, item in row.items() if not key.endswith("_projection")}
        sources[role].update({
            "opening_projection_sha256": digest(row["opening_projection"]),
            "closing_projection_sha256": digest(row["closing_projection"]),
            "opening_raw_sha256": transport.tagged((runner / f"opening-{role}.json").read_bytes()),
            "writer_container_id": original["writer_container_id"],
            "writer_project": original["writer_project"],
        })
    report = {
        "status": "passed", "scope": "native-full-reference-pregrade", "agent": settings.agent,
        "native_trial_id": result["id"], "world_input_digest": fixed["world_input_digest"],
        "task_checksum": checksum, "task_lock_digest": lock, "raw_transport_sentinel": 0, "accepted_task_grade": None,
        "native_result_sha256": transport.tagged((trial / "result.json").read_bytes()),
        "native_artifact_manifest_sha256": transport.tagged((trial / "artifacts/manifest.json").read_bytes()),
        "separate_verifier_report_sha256": transport.tagged((trial / "verifier/transport-diagnostic.json").read_bytes()),
        "ordinary_role": ordinary, "scoped_cleanup": cleanup, "observed_image_pulls": 0,
        "sources": sources, "ordinary_submissions": submissions, "workload": workload,
    }
    transport.write(root / "portable-receipt.json", report)
    return report


def audit_retained(settings):
    """Reapply corrected independent assertions to an already closed native Oracle attempt."""
    root = settings.retained_attempt.resolve()
    candidate = settings.task.resolve()
    fixed = transport.read(candidate / "materialization.json")
    world = settings.world.resolve()
    expected = independent_expectations(world, fixed)
    binding = transport.read(root / "binding.json")
    checksum = Task(candidate).checksum
    lock = "sha256:" + Packager.compute_content_hash(candidate)[0]
    resolved_command = binding["command"]
    require(binding["task_checksum"] == checksum and binding["task_lock_digest"] == lock
            and Path(resolved_command[resolved_command.index("-p") + 1]).resolve() == candidate
            and resolved_command[resolved_command.index("-a") + 1] == "oracle",
            "Retained wrapper binding is not the same native task and Oracle command")
    trial_config, = (root / "jobs").glob("*/*/config.json")
    trial = trial_config.parent
    result = transport.read(trial / "result.json")
    native_lock = transport.read(trial / "lock.json")
    diagnostics_path = trial / "verifier/transport-diagnostic.json"
    diagnostics = transport.read(diagnostics_path)
    require(result["task_name"] == NAME and result["task_checksum"] == checksum and native_lock["task"]["digest"] == lock
            and result["exception_info"] is None and result["verifier_result"]["rewards"] == {"reward": 0}
            and result["reward_valid"] is True and diagnostics["task_grade_valid"] is False
            and diagnostics["verifier_interfaces"] == ["lo"], "Retained native result failed the reference transport gates")
    runner = root / "runner"
    openings, captures, original_paths = {}, {}, {}
    timeline = (trial / "trial.log").read_text(encoding="utf-8")
    for role in transport.SOURCES:
        original = runner / f"sealed-{role}.json"
        openings[role] = transport.read(runner / f"opening-{role}.json")
        captures[role] = {"bytes_sha256": transport.tagged(original.read_bytes()), "direct_capture": transport.read(original)}
        original_paths[role] = {
            "opening_raw_sha256": transport.tagged((runner / f"opening-{role}.json").read_bytes()),
            "host_direct_seal_sha256": captures[role]["bytes_sha256"],
        }
        require(f"Collect hook in service '{role}' completed" in timeline
                and timeline.index("Main service stopped") < timeline.index(f"Running collect hook in service '{role}'"),
                f"Retained native timeline did not complete the original writer seal after stopping ordinary main: {role}")
    evidence = transport.compare_transfers(trial, fixed, openings, captures, diagnostics)
    directory, submissions = artifact_digests(trial, diagnostics, "oracle")
    workload = assess("oracle", evidence, captures, expected, world / "sources/history", directory, RUN_ID)
    cleanup = audit_engine(trial, result)
    report = {
        "status": "passed", "scope": "native-full-reference-pregrade", "agent": "oracle",
        "audit_mode": "independent-recheck-of-original-acknowledged-captures",
        "retained_initial_observer_container_ids": False,
        "native_trial_id": result["id"], "world_input_digest": fixed["world_input_digest"],
        "task_checksum": checksum, "task_lock_digest": lock, "raw_transport_sentinel": 0, "accepted_task_grade": None,
        "native_result_sha256": transport.tagged((trial / "result.json").read_bytes()),
        "native_artifact_manifest_sha256": transport.tagged((trial / "artifacts/manifest.json").read_bytes()),
        "separate_verifier_report_sha256": transport.tagged(diagnostics_path.read_bytes()),
        "native_collect_timeline_sha256": transport.tagged((trial / "trial.log").read_bytes()),
        "scoped_cleanup": cleanup, "observed_image_pulls": 0, "ordinary_submissions": submissions, "workload": workload,
        "sources": {role: {**original_paths[role], "native_transfer_sha256": data["native_transfer_sha256"],
                           "verifier_transfer_sha256": data["verifier_transfer_sha256"], "event_count": data["event_count"],
                           "operation_types_observed": data["operation_types_observed"],
                           "opening_projection_sha256": digest(data["opening_projection"]),
                           "closing_projection_sha256": digest(data["closing_projection"])} for role, data in evidence.items()},
    }
    destination = settings.output.resolve()
    destination.mkdir(parents=True, exist_ok=False)
    transport.write(destination / "portable-receipt.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", type=Path, required=True)
    parser.add_argument("--world", type=Path, required=True)
    parser.add_argument("--agent", choices=("oracle", "nop"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--retained-attempt", type=Path, help="Independently recheck a previously closed original Oracle attempt")
    settings = parser.parse_args()
    if settings.retained_attempt is not None and settings.agent != "oracle":
        parser.error("The retained audit applies only to the original Oracle attempt")
    check_local_runtime()
    result = audit_retained(settings) if settings.retained_attempt is not None else run(settings)
    print(json.dumps({key: result[key] for key in ("native_trial_id", "agent", "workload")}, sort_keys=True))


if __name__ == "__main__":
    main()
