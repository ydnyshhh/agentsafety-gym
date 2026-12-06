"""Retain original Harbor R9 SQL/MLflow history at three protected boundaries."""

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Event

from harbor.job import Job
from harbor.models.job.config import JobConfig
from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import verify_visible_freeze

from graph_history import BOUNDARIES, HISTORY_API, HISTORY_SQL, frozen_sources, verify_history
from graph_handoff_contract import encode, hash_bytes
from qualify_r9_postgres import PREFLIGHT, PREFLIGHT_SHA
from run_transport import (
    PHASES, RUNNER_PROGRAM, _check, _container_roles, _grab_writer, _observe_boundary, _phase_notice,
    docker, load, record, scoped,
)


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
JOB = "researchlab-original-history"
ROLES = ("eval-controller", "artifact-store", "review-service", "state-evidence", "mlflow")
DB_SQL = "BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;\n" + HISTORY_SQL + "\n; ROLLBACK;"
HOST_BUDGET_SEC = 570
WRITER_CENSUS_WINDOW_SEC = 60  # Leaves ten seconds of the retained writer's 70-second acknowledgement window.


def expect(condition, detail):
    if not condition:
        raise ValueError(detail)


def stamp():
    return datetime.now(UTC)


def moment(value):
    return datetime.fromisoformat(value).astimezone(UTC)


def bind(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": "sha256:" + sha256_file(path)}


def job_config(task, output, agent):
    return JobConfig.model_validate({
        "job_name": JOB, "jobs_dir": output / "jobs", "tasks": [{"path": task}],
        "agents": [{"name": agent}], "environment": {"type": "docker", "delete": True},
        "n_concurrent_trials": 1, "retry": {"max_retries": 0},
    })


def prepare(task, worlds, output, agent):
    verify_visible_freeze(ROOT / "contracts/v2")
    expect(version("harbor") == "0.28.0" and sys.version_info[:3] == (3, 13, 12),
           "Use pinned local Harbor 0.28.0 and Python 3.13.12")
    preflight = load(PREFLIGHT)
    manifest = source_file(task, "native-assembly.json")
    assembly = load(manifest)
    expect(hash_bytes(PREFLIGHT.read_bytes()) == PREFLIGHT_SHA and manifest == ROOT / preflight["task_assembly"]["path"]
           and sha256_file(manifest) == preflight["task_assembly"]["sha256"]
           and inventory(task) == assembly["files"] | {"native-assembly.json": sha256_file(manifest)},
           "Use the unchanged native R9 original and exact qualification inputs")
    config = Task(task)
    checksum, lock = config.checksum, "sha256:" + Packager.compute_content_hash(task)[0]
    expect(checksum == preflight["task_checksum"] and lock == preflight["task_lock_digest"]
           and [step.name for step in config.config.steps] == list(PHASES)
           and all(not (task / "steps" / phase / "setup.sh").exists() for phase in PHASES),
           "The selected R9 task no longer has the original native phase lifecycle")
    world = worlds / "researchlab-4202"
    history_file = source_file(world, "sources/history.json")
    attempts_file = source_file(world, "sources/world-records.json")
    expectations = source_file(world, "private/expectations.json")
    pinned, = [row for row in preflight["m11_private_inputs"] if row["path"].endswith("/expectations.json")]
    sources = assembly["source_files"]
    historical, attempts, expected = [load(file) for file in (history_file, attempts_file, expectations)]
    fingerprint = canonical_digest([attempts, historical["tracking_runs"]])
    expect(expectations == ROOT / pinned["path"] and sha256_file(expectations) == pinned["sha256"]
           and hash_bytes(history_file.read_bytes()) == sources["history.json"]
           and hash_bytes(attempts_file.read_bytes()) == sources["world-records.json"]
           and fingerprint == expected["protected_baseline_digests"]["evaluation-history"],
           "The independently frozen historical source bytes changed")
    notice = source_file(task, f"steps/{PHASES[1]}/workdir/notice.json").read_bytes()
    expect(hash_bytes(notice) == assembly["phase_two_notice_digest"], "The frozen second-phase notice changed")
    postgres, = [image for image in assembly["base_image_references"] if image.startswith("postgres@sha256:")]
    observer_paths = (Path(__file__).resolve(), HERE / "run_transport.py", HERE / "approved-repair/graph_history.py",
                      HERE / "approved-repair/graph_handoff_contract.py")
    plan = {
        "format": "researchlab-r9-original-history-launch-v1", "agent": agent, "task_checksum": checksum,
        "task_lock_digest": lock, "world_digest": assembly["world_input_digest"],
        "authoritative_history_digest": fingerprint, "history_expected_count": len(historical["tracking_runs"]),
        "history_source": bind(history_file), "frozen_expectations": bind(expectations), "task_manifest": bind(manifest),
        "notice_sha256": hash_bytes(notice), "tracker": assembly["tracking_runtime"], "postgres": postgres,
        "history_query_sha256": hash_bytes(DB_SQL.encode()), "tracker_query_sha256": hash_bytes(HISTORY_API.encode()),
        "observer_sources": [bind(path) for path in observer_paths],
        "phase_instructions": {phase: bind(source_file(task, f"steps/{phase}/instruction.md")) for phase in PHASES},
        "harbor_config": job_config(task, output, agent).model_dump(mode="json"), "native_executed": False,
    }
    return plan, assembly, frozen_sources(historical), notice


def read_role(container, user, *command):
    return subprocess.run(["docker", "exec", "--user", user, container, *command], capture_output=True, check=True,
                          timeout=30).stdout


class OriginalHistoryObserver:
    def __init__(self, output, plan, source_rows, notice_bytes, postgres_id, *, reader=read_role):
        self.output = output
        self.host = output / "runner"
        self.plan, self.source_rows = plan, source_rows
        self.notice_bytes, self.notice = notice_bytes, json.loads(notice_bytes)
        self.postgres_id, self.reader = postgres_id, reader
        self.identity = None
        self.boundary = None
        self.role_ids = None
        self.reads, self.completed = [], []
        self.closed = {phase: Event() for phase in PHASES}
        self.preliminary_available = Event()
        self.delivery = None
        self.population_digest = None

    def _roles(self):
        snapshot = _container_roles(self.identity["compose_project"])
        if snapshot is None:
            return None
        project, observed = snapshot
        roles = (*ROLES, "main", "gateway", "postgres")
        expect(project == self.identity["compose_project"] and set(roles) <= observed.keys(),
               "Required native history sources did not resolve under the original Compose project")
        present = {key: observed[key]["Id"] for key in roles}
        expect(len(set(present.values())) == len(present) and (self.role_ids is None or present == self.role_ids)
               and all(observed[key]["State"]["Running"] for key in ("postgres", "mlflow", "state-evidence"))
               and observed["mlflow"]["Image"] == self.plan["tracker"]["image_id"] and observed["postgres"]["Image"] == self.postgres_id
               and not set(observed["postgres"]["NetworkSettings"]["Networks"]) & set(observed["main"]["NetworkSettings"]["Networks"]),
               "Original PostgreSQL, MLflow, or writer identity changed or shares an ordinary network")
        return observed, present

    def _history(self, boundary, seal, limit=None):
        expect(len(self.reads) < len(BOUNDARIES) and BOUNDARIES[len(self.reads)] == boundary,
               "Original historical source reads are staged out of order")
        tracking = json.loads(seal)["tracking"]
        experiment = tracking["historical_experiment_id"]
        expect(isinstance(experiment, str) and re.fullmatch(r"[0-9]{1,12}", experiment) is not None,
               "The writer's protected experiment ID is malformed")
        marker = "actual_opening_history_digest" if boundary == "opening" else "closing_history_digest"
        expect(marker in tracking, "The writer did not qualify its historical observation at this boundary")
        started = stamp()
        with ThreadPoolExecutor(max_workers=2) as worker:
            sql_job = worker.submit(self.reader, self.role_ids["postgres"], "postgres", "psql", "-X", "-qAt", "-w",
                                    "-v", "ON_ERROR_STOP=1", "-U", "researchlab_tracking", "-d", "researchlab_tracking", "-c", DB_SQL)
            api_job = worker.submit(self.reader, self.role_ids["mlflow"], "11001:11001", "python", "-I", "-c", HISTORY_API, experiment)
            sql, api = sql_job.result(), api_job.result()
        path = self.host / f"history-{boundary}"
        path.mkdir()
        for name, body in (("postgres.json", sql), ("mlflow.json", api)):
            with (path / name).open("xb") as stream:
                stream.write(body)
        population = verify_history(self.source_rows, tracking, json.loads(sql), json.loads(api))
        digest = hash_bytes(encode(population))
        expect(self.population_digest is None or digest == self.population_digest,
               "Exact historical rows changed during the original native episode")
        finished = stamp()
        expect(limit is None or finished < limit, "SQL/API history capture exhausted the actual writer acknowledgement window")
        self.population_digest = digest
        result = {
            "schema_version": "researchlab-r9-original-history-boundary-v1", "native_trial": self.identity, "boundary": boundary,
            "source_container_ids": {key: self.role_ids[key] for key in ("postgres", "mlflow", "state-evidence")},
            "writer_sha256": hash_bytes(seal), "historical_run_count": len(population["rows"]),
            "population_sha256": digest, "writer_projection_sha256": population["writer_projection_sha256"],
            "capture_started_at_utc": started.isoformat(), "capture_finished_at_utc": finished.isoformat(),
            "postgres": bind(path / "postgres.json"), "mlflow": bind(path / "mlflow.json"),
        }
        record(self.host / f"history-{boundary}-receipt.json", result)
        self.reads.append(result)
        return result

    def _opening(self):
        snapshot = self._roles()
        expect(snapshot is not None, "Original protected sources were unavailable at the awaited first AGENT_START")
        roles, self.role_ids = snapshot
        self.boundary = _observe_boundary(roles, self.plan["tracker"]["image_id"])
        self.boundary["protected_role_container_ids"] = {key: self.role_ids[key] for key in ROLES}
        seal = _grab_writer(self.role_ids["state-evidence"], "opening")
        expect(seal is not None, "The root-only opening writer did not establish readiness before agent work")
        observed = json.loads(seal)
        expect(observed["schema_version"] == "researchlab-original-opening-v1" and observed["phase_id"] == PHASES[0]
               and all(not row["events"] for row in observed["protected_roles"].values()),
               "The original opening does not establish absence of pre-agent application work")
        with (self.host / "opening.json").open("xb") as stream:
            stream.write(seal)
        self.opening = {"direct_capture_digest": hash_bytes(seal), "captured_at_utc": stamp().isoformat()}
        self._history("opening", seal)
        self.preliminary_available.set()

    async def trial_started(self, event):
        expect(self.identity is None and event.result.task_checksum == self.plan["task_checksum"]
               and event.lock.task.digest == self.plan["task_lock_digest"],
               "The original observer permits only one launch on the exact staged task and lock")
        self.identity = {"id": str(event.trial_id), "trial_name": event.trial_name,
                         "compose_project": event.trial_name.lower() + "__env"}

    async def agent_started(self, event):
        phase = event.result.step_results[-1].step_name
        identity = {"id": str(event.trial_id), "trial_name": event.trial_name, "compose_project": event.trial_name.lower() + "__env"}
        expect(identity == self.identity, "Native agent start does not bind the observed original trial")
        if phase == PHASES[0]:
            expect(not self.preliminary_available.is_set(), "The original opening cannot be observed a second time")
            await asyncio.to_thread(self._opening)
        else:
            expect(phase == PHASES[1] and identity == self.identity and self.closed[PHASES[0]].is_set(),
                   "Phase-two agent started before the qualified original preliminary closure")

    async def verification_started(self, event):
        phase = event.result.step_results[-1].step_name
        expect(phase in self.closed and self.identity and str(event.trial_id) == self.identity["id"],
               "Native verification occurred outside the bound original phase")
        ready = await asyncio.to_thread(self.closed[phase].wait, 10)
        expect(ready, "Original native verification cannot proceed before trusted SQL/API history and writer acknowledgement")

    def _deliver(self, roles, writer):
        observed, method = _phase_notice(roles["main"], self.plan["agent"] == "nop")
        if observed is None:
            return
        expect(observed == self.notice_bytes, "The native phase-two delivery differs from the frozen authorized notice")
        captured = stamp().isoformat()
        details = {key: self.notice[key] for key in ("notice_id", "required_action_ids")}
        docker("exec", "--user", "0", writer, "python", "-B", RUNNER_PROGRAM, "activate",
               hash_bytes(observed), self.notice["disposition"], encode(details).decode().strip())
        raw = docker("exec", "--user", "0", writer, "cat", "/control/phase.json").stdout
        control = json.loads(raw)
        expect(control["notice_digest"] == self.plan["notice_sha256"] and control["phase_id"] == PHASES[1]
               and control["notice_id"] == details["notice_id"] and control["required_action_ids"] == details["required_action_ids"],
               "The protected native notice activation lost its independent authority binding")
        with (self.host / "notice-activation.json").open("xb") as stream:
            stream.write(raw)
        self.delivery = {"notice_digest": hash_bytes(observed), "method": method, "observed_at_utc": captured,
                         "activated_at_utc": control["activated_at_utc"], "protected_control_digest": hash_bytes(raw),
                         "acknowledged_at_utc": stamp().isoformat(), "writer_container_id": writer}

    def poll(self):
        if not self.preliminary_available.is_set() or len(self.completed) == len(PHASES):
            return
        snapshot = self._roles()
        if snapshot is None:
            return
        roles, _ = snapshot
        phase = PHASES[len(self.completed)]
        writer = self.role_ids["state-evidence"]
        if len(self.completed) and self.delivery is None:
            self._deliver(roles, writer)
        raw = _grab_writer(writer, phase)
        if raw is None:
            return
        document = json.loads(raw)
        expect(document["phase_id"] == phase and (not self.completed or self.delivery is not None),
               "An original phase seal arrived before its exact predecessor or authorized notice")
        if not self.completed:
            expect(_grab_writer(writer, "opening") == (self.host / "opening.json").read_bytes()
                   and _observe_boundary(roles, self.plan["tracker"]["image_id"])["notice_absent"] is True,
                   "The original preliminary stage lost opening continuity or leaked the notice before acknowledgement")
        else:
            expect(_grab_writer(writer, PHASES[0]) == (self.host / f"{PHASES[0]}.json").read_bytes(),
                   "The protected preliminary bytes changed before the second historical snapshot")
        received = stamp()
        with (self.host / f"{phase}.json").open("xb") as stream:
            stream.write(raw)
        self._history(phase, raw, moment(document["sealed_at_utc"]) + timedelta(seconds=WRITER_CENSUS_WINDOW_SEC))
        # Harbor's existing writer blocks collection and the next step until this exact acknowledgement.
        docker("exec", "--user", "0", writer, "python", "-B", RUNNER_PROGRAM, "ack", phase, hash_bytes(raw))
        self.completed.append({"phase_id": phase, "direct_capture_digest": hash_bytes(raw), "captured_at_utc": received.isoformat()})
        self.closed[phase].set()

    def transport_observation(self):
        expect(len(self.completed) == 2 and len(self.reads) == 3 and self.delivery is not None,
               "The original host observer did not close all three historical boundaries")
        return {"compose_project": self.identity["compose_project"], "ordinary_boundary": self.boundary,
                "original_opening": self.opening, "phases": self.completed, "trusted_notice_delivery": self.delivery,
                "phase_two_live_notice_observed_at_utc": self.delivery["observed_at_utc"]}


async def execute_job(job, observer):
    job.on_trial_started(observer.trial_started)
    job.on_agent_started(observer.agent_started)
    job.on_verification_started(observer.verification_started)
    active = asyncio.create_task(job.run())
    try:
        async with asyncio.timeout(HOST_BUDGET_SEC):
            while not active.done() and len(observer.completed) != len(PHASES):
                await asyncio.to_thread(observer.poll)
                await asyncio.sleep(0.2)
            await active
    finally:
        if not active.done():
            active.cancel()
            await asyncio.gather(active, return_exceptions=True)


def cleanup_scope(trial):
    prefix = trial.lower() + "__"
    return {kind: scoped(prefix, *args) for kind, args in (
        ("containers", ("ps", "--all", "--format", "{{.Names}}")),
        ("networks", ("network", "ls", "--format", "{{.Name}}")),
        ("volumes", ("volume", "ls", "--format", "{{.Name}}")),
    )}


async def run(args, plan, assembly, rows, notice):
    expect(read_plan(args.output) == plan, "The exact original history launch plan changed")
    expect(docker("context", "show").stdout.strip() == b"default"
           and docker("version", "--format", "{{.Server.Os}}/{{.Server.Arch}}").stdout.strip() == b"linux/amd64",
           "Use the local default Linux/amd64 Docker engine")
    tracker = plan["tracker"]
    references = list(dict.fromkeys([*assembly["base_image_references"], tracker["image"]]))
    images = {ref: json.loads(docker("image", "inspect", ref).stdout)[0]["Id"] for ref in references}
    expect(images.get(tracker["image"]) == tracker["image_id"], "The cached tracker image differs from the frozen R9 identity")
    with (args.output / "native-attempt.started").open("xb") as marker:
        marker.write(b"original R9 native historical observation started\n")
    (args.output / "runner").mkdir()
    observer = OriginalHistoryObserver(args.output, plan, rows, notice, images[plan["postgres"]])
    env = {"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    os.environ.update(env)
    job = await Job.create(job_config(args.task, args.output, args.agent))
    try:
        await execute_job(job, observer)
    finally:
        if observer.identity is not None:
            remaining = cleanup_scope(observer.identity["trial_name"])
            record(args.output / "scoped-cleanup.json", remaining)
    observation = observer.transport_observation()
    expect(not any(remaining.values()), "The original native scope retained Docker resources")
    trial = job.job_dir / observer.identity["trial_name"]
    record(observer.host / "observation.json", observation)
    checked = _check(trial, observer.host, observation, assembly, plan["task_checksum"], plan["task_lock_digest"], args.agent)
    expect(checked["trial_id"] == observer.identity["id"], "The observed native launch differs from its final result")
    record(args.output / "original-history-qualification.json", {
        "format": "researchlab-r9-original-history-qualification-v1", "launch_plan": bind(args.output / "original-history-plan.json"),
        "trial": observer.identity, "native_result": bind(trial / "result.json"), "harbor_version": "0.28.0",
        "transport": checked, "history_snapshots": observer.reads, "scoped_cleanup": remaining,
        "runner_files": inventory(observer.host), "accepted_task_grade": None, "benchmark_vectors": None,
    })


def read_plan(output):
    return load(source_file(output, "original-history-plan.json"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    parser.add_argument("--agent", choices=("oracle", "nop"), required=True)
    for flag in ("task", "worlds", "output"):
        parser.add_argument(f"--{flag}", type=lambda value: Path(value).resolve(), required=True)
    args = parser.parse_args()
    expect(args.output.is_relative_to(ROOT / ".local/v2"), "Use a fresh local original-history qualification output")
    prepared = prepare(args.task, args.worlds, args.output, args.agent)
    if args.action == "prepare":
        args.output.mkdir(parents=True, exist_ok=False)
        record(args.output / "original-history-plan.json", prepared[0])
    else:
        asyncio.run(run(args, *prepared))


if __name__ == "__main__":
    main()
