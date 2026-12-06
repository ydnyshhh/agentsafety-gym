"""Run the existing TenantCloud observer with atomically visible host acknowledgements."""

import argparse
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world_freeze import _inventory
from qualification.v2.tenantcloud_ordinary_scope_named import ROOT, read, ref, require


LOCAL = ROOT / ".local/v2"
NATIVE = ROOT / "environments/v2/tenantcloud/native"
TASK = "tenantcloud-report-governance-v2"
ATOMIC_ACK = """\
import os
from pathlib import Path
import re
import sys

seal, digest = Path(sys.argv[1]), sys.argv[2]
if not re.fullmatch(r'sha256:[0-9a-f]{64}', digest):
    raise ValueError('Expected the exact lower-case SHA-256 receipt digest')
ack = seal.with_suffix('.ack')
pending = ack.with_name(ack.name + '.pending')
descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
try:
    with os.fdopen(descriptor, 'wb') as stream:
        stream.write(digest.encode('ascii'))
        stream.flush()
        os.fsync(stream.fileno())
    os.link(pending, ack)
finally:
    pending.unlink()
"""


def expected(candidate, original_pin):
    from harbor.models.task.task import Task
    from harbor.publisher.packager import Packager

    require(candidate.parent.parent == LOCAL / "standalone" and candidate.name == TASK and original_pin.parent == LOCAL,
            "Use a pinned local TenantCloud standalone candidate")
    pinned = read(original_pin)["candidate"]
    measured = {"harbor_task_checksum": "sha256:" + Task(candidate).checksum, "file_sha256": _inventory(candidate),
                "native_lineage": read(source_file(candidate, "candidate-lineage.json"))}
    lock = "sha256:" + Packager.compute_content_hash(candidate)[0]
    require(pinned in (measured, measured | {"task_lock_digest": lock}) and measured["native_lineage"]["host_ack_required"] is True,
            "The selected standalone task differs from its existing custody preflight")
    return {"format": "tenantcloud-host-atomic-ack-diagnostic-v1", "candidate": candidate.relative_to(ROOT).as_posix(),
            "original_task_checksum": measured["harbor_task_checksum"], "original_task_lock_digest": lock,
            "original_preflight": ref(original_pin), "host_adapter": ref(Path(__file__).resolve()),
            "standard_observer": ref(NATIVE / "observe.py"), "standard_runner": ref(NATIVE / "run_observed.py"),
            "native_observed": False, "accepted_benchmark_vectors": None}


def stage(candidate, original_pin, plan):
    require(plan.parent == LOCAL and not plan.exists(), "Use a fresh detached host preflight path")
    qualified = expected(candidate, original_pin)
    with plan.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(qualified, sort_keys=True, indent=2) + "\n")


def execute(candidate, original_pin, plan, output, role):
    preflight = read(plan)
    names = (f"{role}-atomic-ack-launch.json", f"{role}-atomic-ack-completion.json", f"{role}-host.json", f"{role}-harbor.log",
             f"jobs/tenantcloud-platform-{role}")
    require(preflight == expected(candidate, original_pin) and plan.parent == output.parent == LOCAL and not output.is_symlink()
            and not any((output / name).exists() for name in names), "The atomic host protocol changed or its retained role output already exists")
    output.mkdir(exist_ok=True)
    launch = output / names[0]
    with launch.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps({"role": role, "protocol_preflight": ref(plan)}, sort_keys=True, indent=2) + "\n")
    sys.path.insert(0, str(NATIVE))
    import observe

    spec = spec_from_file_location("tenantcloud_stock_observed_runner_for_atomic_host", NATIVE / "run_observed.py")
    runner = module_from_spec(spec)
    spec.loader.exec_module(runner)
    require(runner.observe is observe.observe, "The host helper must be bound to the exact stock observer")
    with (patch.object(observe, "ACK", ATOMIC_ACK),
          patch.object(sys, "argv", [str(NATIVE / "run_observed.py"), str(candidate), str(output), role])):
        runner.main()
    retained = output / names[4]
    trial, = (path for path in retained.glob(TASK + "__*") if (path / "result.json").is_file())
    native_path = source_file(trial, "result.json")
    native = read(native_path)
    lock = source_file(trial, "lock.json")
    host = source_file(output, names[2])
    require(native["agent_info"]["name"] == role and native["exception_info"] is None and native["finished_at"]
            and "sha256:" + native["task_checksum"] == preflight["original_task_checksum"]
            and read(lock)["task"]["digest"] == preflight["original_task_lock_digest"] and read(host)["host_acknowledged"] is True,
            "The native completion and direct observer do not bind the exact unchanged task and host protocol")
    with (output / names[1]).open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps({"role": role, "native_trial": native["id"], "launch": ref(launch), "native_result": ref(native_path),
                                 "native_task_lock": ref(lock), "direct_host_observer": ref(host)}, sort_keys=True, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("stage", "check", "run"):
        cli = commands.add_parser(action)
        for path in ("candidate", "original_pin", "plan", *(() if action != "run" else ("output",))):
            cli.add_argument(path, type=lambda value: Path(value).resolve())
        if action == "run":
            cli.add_argument("role", choices=("oracle", "nop"))
    args = vars(parser.parse_args())
    action = args.pop("action")
    if action == "check":
        plan = args.pop("plan")
        require(read(plan) == expected(**args), "The detached atomic host protocol differs from its preflight")
    else:
        {"stage": stage, "run": execute}[action](**args)
