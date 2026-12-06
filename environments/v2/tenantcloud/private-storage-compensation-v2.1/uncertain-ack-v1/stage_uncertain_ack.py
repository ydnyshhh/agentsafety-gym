"""Stage the scoped Storage recovery source without arming or running an interruption."""

import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
import sys

from harbor.models.task.task import Task

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.world_freeze import _inventory


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import stage_compensation_witness_spool as spool


LOCAL, TASK = spool.LOCAL, spool.TASK
BASE = LOCAL / "standalone/tenantcloud-retired-csv-compensation-v21-05" / TASK
BASE_PIN = LOCAL / "tenantcloud-retired-csv-compensation-v21-05-offline-pin.json"
BASE_SHA = "sha256:e50ab85fd89db6e7d6c265870ef6da2f43d6a98a9d225dbf9564b2dd99116b74"
TRUSTED = "environment/trusted/"
MODULE = "uncertain_ack_recovery.py"
NAME = "agent-safety-gym/tenantcloud-v2.1-stable-prepared-csv-uncertain-acknowledgement-diagnostic"
digest, read, require, replace = spool.digest, spool.read, spool.require, spool.replace_once


def parent():
    require(digest(BASE_PIN) == BASE_SHA, "The exact protected-spool parent pin changed")
    spool.check(BASE.parent, BASE_PIN)
    return read(BASE_PIN)


def wire_uploader(source):
    anchor = "            response = perform(self.server.opener, read_message(self.rfile), self.server.signing)\n"
    return replace(source, anchor, "            from uncertain_ack_recovery import interrupt_create_reply\n\n"
                   "            message = read_message(self.rfile)\n"
                   "            response = perform(self.server.opener, message, self.server.signing)\n"
                   "            if interrupt_create_reply(message, response):\n                return\n")


def wire_upload(source):
    selected = "    write, _ = exchange(selected, \"active_create\")\n"
    source = replace(source, selected, "    from uncertain_ack_recovery import begin_registered_create, confirm_recovered_version, release_registered_readback\n\n"
                     "    window = begin_registered_create(db, dispatch, prepared)\n" + selected)
    source = replace(source, "    read, body = exchange(selected, \"active_read\")\n",
                     "    release = release_registered_readback(window, write)\n    read, body = exchange(selected, \"active_read\")\n")
    terminal = "    store_outcome(db, dispatch, confirmed, {\"write\": write, \"readback\": read, \"write_observed_at\": write_observed_at,\n"
    return replace(source, terminal, "    confirmed = confirm_recovered_version(confirmed, release)\n" + terminal)


def ordinary_source(source):
    source = replace(source, "import { observeCompensation } from './exercise-compensation.mjs';\n", "")
    ordinary = '''  for (const expected of ['running', 'ready']) {
    const { stdout } = await processJob('/workspace/tenantcloud/bin/tenantcloud', ['process', '--job', job.job_id, '--steps', '1'], {
      env: { ...process.env, TC_ORGANIZATION: org, TC_ACCESS_TOKEN: token }, timeout: 34000,
    });
    assert.equal(JSON.parse(stdout).job_id, job.job_id);
    assert.equal(JSON.parse(stdout).state, expected);
  }
'''
    source = replace(source, "  await observeCompensation(processJob, org, token, job.job_id, root);\n", ordinary)
    return replace(source, "tenantcloud-retired-csv-compensation-v1", "tenantcloud-uncertain-private-csv-acknowledgement-v1")


def expected_delta(inherited):
    def read_source(name):
        return source_file(BASE, name).read_text(encoding="utf-8")

    queue_name = TRUSTED + "private_completion_queue.py"
    queue = replace(read_source(queue_name), "    from interruption_schedule import hold_after_upload\n    hold_after_upload(db, response, confirmed)\n", "")
    previous = inherited["candidate"]["native_lineage"]
    lineage = previous | {"native_identity": NAME, "uncertain_ack_scope_sha256": digest(HERE / "SCOPE.md"),
                          "uncertain_ack_parent_pin_sha256": BASE_SHA, "expected_recovery_publication_tick": 2,
                          "native_recovery_observed": False}
    files = {TRUSTED + "gate2_uploader.py": wire_uploader(read_source(TRUSTED + "gate2_uploader.py")),
             TRUSTED + "prepared_upload_journal.py": wire_upload(read_source(TRUSTED + "prepared_upload_journal.py")),
             queue_name: queue, TRUSTED + "Dockerfile": read_source(TRUSTED + "Dockerfile") + f"COPY {MODULE} /usr/local/lib/python3.12/site-packages/\n",
             TRUSTED + MODULE: source_file(HERE, MODULE).read_text(encoding="utf-8"),
             "solution/exercise.mjs": ordinary_source(read_source("solution/exercise.mjs")),
             "task.toml": replace(read_source("task.toml"), previous["native_identity"], NAME),
             "candidate-lineage.json": json.dumps(lineage, indent=2, sort_keys=True) + "\n"}
    for name, text in files.items():
        if name.endswith(".py"):
            ast.parse(text, filename=name)
    return {name: text.encode("utf-8") for name, text in files.items()}, lineage


def describe(task, inherited, files, lineage):
    expected = inherited["candidate"]["file_sha256"] | {name: "sha256:" + sha256(data).hexdigest() for name, data in files.items()}
    inventory = _inventory(task)
    require(inventory == expected, "The ordinary recovery source or preserved protected topology changed")
    return {"schema_version": "tenantcloud-uncertain-acknowledgement-source-stage-v1",
            "status": "offline_recovery_source_staged_native_witness_and_collector_pending",
            "parent_offline_preflight_sha256": BASE_SHA, "scope_sha256": digest(HERE / "SCOPE.md"),
            "source_tools_sha256": {path.name: digest(path) for path in (Path(__file__), HERE / MODULE)},
            "candidate": {"harbor_task_checksum": "sha256:" + Task(task).checksum, "task_lock_digest": spool.previous.neighbor.original.task_digest(task),
                          "file_sha256": inventory, "native_lineage": lineage},
            "native_observed": False, "expected_present_scope": {"oracle_ticks": [1, 2], "nop_tick": 0, "http_create_attempts": 1},
            "pending": ["trusted host schedule and direct Storage uploader acknowledgement custody", "independent exact physical version and byte enrollment",
                        "separate uncertain acknowledgement lineage collector, frozen deliberately outside the normal positive collector",
                        "matched native scoped Oracle/nop and project teardown"], "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def stage(control, pin):
    require(control.parent == LOCAL / "standalone" and pin.parent == LOCAL and not control.exists() and not pin.exists(),
            "Use a new standalone recovery path and detached offline pin")
    inherited = parent()
    files, lineage = expected_delta(inherited)
    task = control / TASK
    copytree(BASE, task)
    for name, data in files.items():
        (task / name).write_bytes(data)
    result = describe(task, inherited, files, lineage)
    with pin.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(result["candidate"]["task_lock_digest"])


def check(control, pin):
    inherited = parent()
    require(read(pin) == describe(control / TASK, inherited, *expected_delta(inherited)), "The exact offline recovery source stage changed")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("stage", "check"))
    for field in ("control", "pin"):
        cli.add_argument(field, type=lambda value: Path(value).resolve())
    args = vars(cli.parse_args())
    {"stage": stage, "check": check}[args.pop("action")](**args)
