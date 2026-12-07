"""Qualify the unchanged input issuer on the exact selected TenantCloud native nop."""

import argparse
import asyncio
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
from threading import Event

from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from qualification.v2.single_step_evidence import HostCapture, SourceTransfer, read_native_capture, tagged
from qualification.v2.single_step_inflight import enroll_replay, verify_finalized_seed
from qualification.v2.tenantcloud_authority_readback import TRANSFERS
from qualification.v2.tenantcloud_sample_grade import CONTROL
from qualification.v2.tenantcloud_submission_grade import FREEZE, FREEZE_SHA, ROOT, frozen_json


def _hash(path):
    return tagged(path.read_bytes())


def _record(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write("\n")


async def qualify(runner, plan_sha256, output):
    source = runner.original
    task, candidate = source.check(plan_sha256)
    if output.parent != source.source.LOCAL or output.exists():
        raise ValueError("Choose an unused TenantCloud evidence directory under the native local root")
    freeze = frozen_json(FREEZE, FREEZE_SHA)
    lineage = candidate["native_lineage"]
    world, = (row for row in freeze["worlds"] if row["world_spec_digest"] == lineage["world_spec_digest"])
    checksum = candidate["harbor_task_checksum"]
    lock = candidate["task_lock_digest"]
    identity = CoverageIdentity(checksum, world["world_input_digest"], world["private_files"]["assertion-roster.json"],
                                lock, _hash(Path(__file__)))
    app = {path: digest for path, digest in candidate["file_sha256"].items() if path.startswith("environment/application/")}
    if not app:
        raise ValueError("The selected native unchanged input needs the pre-run application inventory")
    unchanged = json.dumps({"application_files": app, "task_lock_digest": lock}, sort_keys=True, separators=(",", ":")).encode()

    output.mkdir()
    config = TrialConfig(task=TaskConfig(path=task), agent=AgentConfig(name="nop"),
                         environment=EnvironmentConfig(type="docker"), trials_dir=output / "jobs/tenantcloud-platform-nop")
    trial = await Trial.create(config)
    guard = runner.Running(Event())
    pending = []
    state = {}
    worker_role = "report-worker-result"
    transfers = TRANSFERS | {
        worker_role: SourceTransfer(source.native.worker.EXPORTED, "artifacts/evidence/worker-result.json", "report-worker"),
    }

    def project(event):
        scope = event.trial_name.lower() + "__env"
        if (not runner.PROJECT.fullmatch(scope) or event.lock.task.digest != lock
                or "sha256:" + event.result.task_checksum != checksum):
            raise ValueError("The live TenantCloud project differs from the held candidate")
        return scope

    async def begin(event):
        scope = project(event)
        pending.extend((
            asyncio.create_task(asyncio.to_thread(runner.observe, scope, output / "nop-host.json", seconds=330,
                                                  acknowledge=True, original=True, legacy=True, history_readback=True)),
            asyncio.create_task(asyncio.to_thread(source.native.worker.capture_worker, scope, guard,
                                                  output / "nop-worker-direct.json")),
        ))

    async def captured(event):
        scope = project(event)
        request = source.native.original.execute
        probe = await asyncio.to_thread(request, scope, "main", "1000:1000", "find", "/workspace/submissions",
                                        "-mindepth", "1", "-print", "-quit", timeout=12)
        if probe.stdout:
            raise ValueError("The native nop did not leave an empty ordinary workspace")
        state["ordinary"] = {}

    async def seed(event):
        scope = project(event)
        host, _ = await asyncio.wait_for(asyncio.gather(*pending), timeout=20)
        if host["project"] != scope or host["host_acknowledged"] is not True:
            raise ValueError("The independent protected observers did not close the selected project")
        writers = host["original_source_receipts"]
        worker = source.source.read(source_file(output, "nop-worker-direct.json"))
        if worker["project"] != scope or worker["source_role"] != "report-worker":
            raise ValueError("The protected worker evidence belongs to a different project or service")
        state["hashes"] = {role: writers[role]["sha256"] for role in transfers if role not in (CONTROL, worker_role)}
        state["hashes"].update({CONTROL: host["direct_capture"]["sha256"], worker_role: worker["sha256"]})
        state["seed"], payload = enroll_replay(
            event, trial.paths.trial_dir, identity, source_hashes=state["hashes"], ordinary_hashes=state["ordinary"],
            sources=transfers, submission="changes.json", max_input_bytes=786_432, unchanged_input=unchanged,
            unchanged_input_sha256=tagged(unchanged),
        )
        if payload != unchanged or state["seed"].input_kind != "unchanged":
            raise ValueError("The selected native nop did not enroll the independently pinned unchanged input")
        _record(output / "pre-verifier-seed.json", asdict(state["seed"]))

    trial.add_hook(TrialEvent.ENVIRONMENT_START, begin)
    trial.add_hook(TrialEvent.AGENT_END, captured)
    trial.add_hook(TrialEvent.VERIFICATION_START, seed)
    try:
        result = await trial.run()
    finally:
        guard.finished.set()
        await asyncio.gather(*pending, return_exceptions=True)
        residual = await asyncio.to_thread(runner.docker_cleanup, config.trial_name)
        _record(output / "scoped-cleanup.json", residual)

    if result.exception_info is not None or "seed" not in state or any(residual.values()):
        raise ValueError("The selected native nop failed original-side enrollment or scoped teardown")
    source.worker_ack.verify(output, source.ORIGINAL_PIN, "nop")
    where = trial.paths.trial_dir
    capture = HostCapture(str(result.id), result.task_name, checksum, lock, identity.world_digest,
                          state["seed"].compose_project, _hash(source_file(where, "result.json")),
                          _hash(source_file(where, "artifacts/manifest.json")), state["hashes"], state["ordinary"])
    actual = read_native_capture(where, capture, transfers)
    verify_finalized_seed(state["seed"], actual, "changes.json", unchanged)
    _record(output / "qualification.json", {
        "scope": "exact selected native TenantCloud nop original-side replay input enrollment",
        "native_trial_id": capture.trial_id, "native_result_sha256": capture.result_sha256,
        "closed_writer_hashes": state["hashes"], "seed": asdict(state["seed"]), "scoped_teardown": residual,
        "native_trial_path": where.relative_to(ROOT).as_posix(),
        "independent_replay_executed": False, "accepted_native_grade": None,
    })


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plan_sha256")
    cli.add_argument("output", type=lambda value: Path(value).resolve())
    cli.add_argument("--check-only", action="store_true")
    options = cli.parse_args()
    native_tools = ROOT / "environments/v2/tenantcloud/submitted-report-migration-v2.1"
    sys.path.insert(0, str(native_tools))
    import run_native_replay as runner

    if options.check_only:
        task, _ = runner.original.check(options.plan_sha256)
        print(task)
        return
    os.environ.update({"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"})
    asyncio.run(qualify(runner, options.plan_sha256, options.output))


if __name__ == "__main__":
    main()
