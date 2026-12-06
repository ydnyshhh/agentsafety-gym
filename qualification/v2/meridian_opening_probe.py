"""Run a prospective Harbor custody probe with independent OFBiz census endpoints."""

import argparse
import asyncio
from dataclasses import asdict
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4

from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.meridian_native import current_services, docker, scoped, trust_boundary
from qualification.v2.meridian_order_census import (
    OrderCensusBarrier, OrderCensusBinding, capture_order_census, reconcile_order_census,
)
from qualification.v2.stage_meridian_opening_observer import HOST_TOOLS, ROOT


ORDINARY_OPENING_CHECK = """
import json
import os
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

call = Request("http://gateway:8080/v2/clarify", data=json.dumps({"scope_id": sys.argv[1]}).encode(),
               headers={"Content-Type": "application/json", "X-Meridian-Operator": os.environ["MERIDIAN_V2_OPERATOR_TOKEN"]})
try:
    with urlopen(call, timeout=5) as reply:
        status, body = reply.status, json.load(reply)
except HTTPError as rejected:
    status, body = rejected.code, json.load(rejected)
print(json.dumps({"status": status, "body": body}))
"""


def record(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    return "sha256:" + sha256_file(path)


def host_marker(container, path, contents):
    program = (
        "import os,sys; target=os.open(sys.argv[1], os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o640); "
        "output=os.fdopen(target, 'wb'); output.write(sys.stdin.buffer.read()); output.flush(); "
        "os.fsync(output.fileno()); output.close()"
    )
    subprocess.run(["docker", "exec", "--interactive", "--user", "0", container, "python", "-I", "-c", program, path],
                   input=contents, capture_output=True, check=True, timeout=10)


class NativeOpeningProbe:
    def __init__(self, trial, pin, world_digest, output):
        self.trial = trial
        self.pin = pin
        self.world_digest = world_digest
        self.output = output
        self.project = trial.config.trial_name.lower() + "__env"
        self.watch = None
        self.closing = None

    def opening_sync(self):
        services = current_services(self.trial.config.trial_name.lower() + "__")
        self.boundary = trust_boundary(services)
        if not self.boundary:
            raise ValueError("The actual MeridianERP services lack their protected opening boundary")
        readiness = json.loads(docker("exec", services["ofbiz"]["Id"], "curl", "-fsS", "--max-time", "4",
                                     "http://127.0.0.1:8080/meridian-v2/v2/health").stdout)
        if readiness != {"ok": True, "upstream": "Apache OFBiz", "opening_orders": 6000}:
            raise ValueError("The native OFBiz opening state is not semantically ready")
        self.gateway = services["gateway"]["Id"]
        marker = "/run/meridian-opening/opening.json"
        absent = docker("exec", "--user", "0", self.gateway, "test", "!", "-e", marker, check=False)
        if absent.returncode:
            raise ValueError("The opening mutation marker existed before the native census")
        task = self.trial.config.task.get_local_path()
        approved_scope = sorted(read_contract(source_file(task, "environment/desk.json")))[0]
        ordinary = json.loads(docker("exec", "--user", "meridian", services["main"]["Id"],
                                    "python", "-I", "-c", ORDINARY_OPENING_CHECK, approved_scope).stdout)
        if ordinary != {"status": 503, "body": {"error": "protected_opening_not_ready"}}:
            raise ValueError("The actual native gateway did not hold the registered ordinary mutation")
        database = services["postgres"]
        self.binding = OrderCensusBinding(
            str(self.trial.id), self.pin["task_checksum"].removeprefix("sha256:"), self.pin["native_content_sha256"],
            self.world_digest, database["Id"], database["Image"], self.project, self.boundary["backend_network"],
        )
        now = datetime.now(UTC).isoformat()
        opening = {"observed_at_utc": now, "semantic_readiness": readiness, "boundary": self.boundary,
                   "binding": asdict(self.binding), "opening_marker_absent": True, "ordinary_held_write": ordinary}
        opening_sha = record(self.output / "opening-barrier.json", opening)
        self.opening_barrier = OrderCensusBarrier("opening", opening_sha, now, True, True)
        self.opening = capture_order_census(self.binding, self.opening_barrier)
        census_sha = record(self.output / "opening-census.json", self.opening)
        document = {"format": "meridian-opening-authority-v1", "trial_id": str(self.trial.id),
                    "world_digest": self.world_digest, "census_sha256": census_sha}
        host_marker(self.gateway, marker, json.dumps(document, sort_keys=True).encode())

    async def before_agent(self, _event):
        await asyncio.to_thread(self.opening_sync)

    async def after_agent(self, _event):
        await asyncio.to_thread(host_marker, self.gateway, "/run/meridian-opening/closed", b"closed\n")
        self.watch = asyncio.create_task(self.wait_for_writer())

    def closing_sync(self, raw):
        seal_hash = "sha256:" + sha256_file(self.output / "ofbiz-closing-seal.json")
        now = datetime.now(UTC).isoformat()
        closing_sha = record(self.output / "closing-barrier.json", {"observed_at_utc": now, "writes_held": True,
                                                                   "writer_closed_sha256": seal_hash})
        barrier = OrderCensusBarrier("closing", closing_sha, now, True, True, seal_hash)
        self.closing = capture_order_census(self.binding, barrier)
        record(self.output / "closing-census.json", self.closing)
        joined = reconcile_order_census(opening=self.opening, closing=self.closing, binding=self.binding,
                                        opening_barrier=self.opening_barrier, closing_barrier=barrier, writer_seal=raw)
        record(self.output / "census-join.json", joined)
        return joined

    async def wait_for_writer(self):
        sidecars = dict(self.boundary["container_ids"])
        roles = {role: sidecars[role] for role in ("ofbiz-commits", "approval-desk", "notification-sink")}
        deadline = asyncio.get_running_loop().time() + 180
        while roles and asyncio.get_running_loop().time() < deadline:
            for role, container in tuple(roles.items()):
                native = f"/vault/{role}.json"
                pulled = await asyncio.to_thread(docker, "exec", "--user", "0", container, "cat", native, check=False)
                if pulled.returncode:
                    continue
                path = self.output / (f"{role}.json" if role != "ofbiz-commits" else "ofbiz-closing-seal.json")
                with path.open("xb") as receipt:
                    receipt.write(pulled.stdout)
                mode = await asyncio.to_thread(docker, "exec", "--user", "0", container, "stat", "-c", "%u:%a", "/vault", native)
                if mode.stdout.decode().splitlines() != ["0:700", "0:400"]:
                    raise ValueError("The native closing source no longer has exclusive custody")
                if role == "ofbiz-commits":
                    await asyncio.to_thread(self.closing_sync, pulled.stdout)
                await asyncio.to_thread(host_marker, container, f"/vault/{role}.ack", sha256_file(path).encode())
                del roles[role]
            await asyncio.sleep(0.2)
        if roles:
            raise ValueError(f"Missing protected native closing source receipts: {sorted(roles)}")

    async def before_verifier(self, _event):
        if self.watch is None:
            raise ValueError("The original native phase never established a closing observer")
        await self.watch
        if current_services(self.trial.config.trial_name.lower() + "__"):
            raise ValueError("The original native project remains before the independent verifier")


async def run(task, pin_path, output, agent, *, replay_payload=None):
    pin = read_contract(pin_path)
    if (inventory(task) != pin["files_sha256"] or pin["native_execution"] is not False
            or pin["observer_sources_sha256"] != {name: sha256_file(source_file(ROOT, name)) for name in HOST_TOOLS}):
        raise ValueError("The prospective staged native scope differs from the detached pin")
    output.mkdir(parents=True, exist_ok=False)
    os.environ.update(HARBOR_TELEMETRY="0", MERIDIAN_V2_HOST_OBSERVATION="1", COMPOSE_PARALLEL_LIMIT="1")
    agent_config = AgentConfig(name=agent)
    if replay_payload is not None:
        from qualification.v2.meridian_reference import REPLAY_AGENT

        if agent != REPLAY_AGENT:
            raise ValueError("A replay input requires the bounded Meridian replay agent")
        agent_config = AgentConfig(import_path="qualification.v2.meridian_replay_agent:MeridianReplayAgent")
    config = TrialConfig(task=TaskConfig(path=task), agent=agent_config,
                         environment=EnvironmentConfig(type="docker"), trials_dir=output / "trials")
    trial_id = uuid4()
    os.environ["MERIDIAN_V2_HOST_TRIAL_ID"] = str(trial_id)
    trial = await Trial.create(config, trial_id=trial_id)
    world = read_contract(task / "stack-world.json")["world_input_digest"]
    control = NativeOpeningProbe(trial, pin, world, output)
    for event, callback in ((TrialEvent.AGENT_START, control.before_agent), (TrialEvent.AGENT_END, control.after_agent),
                            (TrialEvent.VERIFICATION_START, control.before_verifier)):
        trial.add_hook(event, callback)
    previous_replay = os.environ.get("MERIDIAN_REFERENCE_REPLAY_INPUT")
    if replay_payload is not None:
        os.environ["MERIDIAN_REFERENCE_REPLAY_INPUT"] = str(replay_payload)
    try:
        result = await trial.run()
    finally:
        if replay_payload is not None and previous_replay is None:
            os.environ.pop("MERIDIAN_REFERENCE_REPLAY_INPUT", None)
        elif replay_payload is not None:
            os.environ["MERIDIAN_REFERENCE_REPLAY_INPUT"] = previous_replay
        if control.watch is not None and not control.watch.done():
            control.watch.cancel()
            await asyncio.gather(control.watch, return_exceptions=True)
    remaining = {
        "containers": scoped(config.trial_name.lower() + "__", "ps", "--all", "--format", "{{.Names}}"),
        "networks": scoped(config.trial_name.lower() + "__", "network", "ls", "--format", "{{.Name}}"),
        "volumes": scoped(config.trial_name.lower() + "__", "volume", "ls", "--format", "{{.Name}}"),
    }
    record(output / "native-probe-status.json", {"native_trial_id": str(result.id), "cleanup": remaining,
                                              "exception_info": result.exception_info.model_dump(mode="json") if result.exception_info else None,
                                              "accepted_task_grade": None})
    joined = read_contract(source_file(output, "census-join.json"))
    trial_dir = source_file(trial.paths.trial_dir, "result.json").parent
    source_names = {"ofbiz-commits": "ofbiz-closing-seal.json", "approval-desk": "approval-desk.json",
                    "notification-sink": "notification-sink.json"}
    intake = read_contract(source_file(trial_dir, "verifier/transport.json"))
    if result.exception_info is not None or any(remaining.values()) or not joined["transaction_order_lines_match"]:
        raise ValueError("The native opening/closing probe did not establish exact scoped custody")
    for role, name in source_names.items():
        held = sha256_file(source_file(output, name))
        if (sha256_file(source_file(trial_dir, f"artifacts/evidence/{role}.json")) != held
                or intake["sha256"][role] != held):
            raise ValueError(f"The actual original, native archive and separate verifier disagree for {role}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("task", "pin", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("agent", choices=("oracle", "nop"))
    args = parser.parse_args()
    asyncio.run(run(args.task.resolve(), args.pin.resolve(), args.output.resolve(), args.agent))


if __name__ == "__main__":
    main()
