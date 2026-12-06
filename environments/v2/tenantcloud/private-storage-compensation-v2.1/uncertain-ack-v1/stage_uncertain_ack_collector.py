"""Stage the separate exact native uploader acknowledgement collector candidate."""

import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree

from harbor.models.task.task import Task

import stage_uncertain_ack as source
from uncertain_ack_collector import MARKER


HERE, LOCAL, TASK, TRUSTED = source.HERE, source.LOCAL, source.TASK, source.TRUSTED
BASE = LOCAL / "standalone/tenantcloud-uncertain-private-upload-ack-v21-01" / TASK
BASE_PIN = LOCAL / "tenantcloud-uncertain-private-upload-ack-v21-01-offline-pin.json"
BASE_SHA = "sha256:4e0c38754a06bc812bed57719ff64f9d7fd7d1fcf67c0de403a242a3c0059032"
NAME = source.NAME + "-protected-collector"
MODULE = "uncertain_ack_collector.py"
STATUS = "native_ready_offline_only"
digest, read, require, replace = source.digest, source.read, source.require, source.replace


def parent():
    require(digest(BASE_PIN) == BASE_SHA, "The exact earlier recovery source pin changed")
    source.check(BASE.parent, BASE_PIN)
    return read(BASE_PIN)


def delta(inherited):
    def code(name):
        return source.source_file(BASE, name).read_text(encoding="utf-8")

    def trusted(name):
        return code(TRUSTED + name)

    uploader = replace(trusted("gate2_uploader.py"),
                       "    native = request_from(message, secret)\n    try:\n",
                       "    from uncertain_ack_collector import reserve_registered_create\n\n"
                       "    native = request_from(message, secret)\n    reserve_registered_create(message, native.method)\n    try:\n")
    observer = replace(trusted("original_observer.py"),
                       "    committed, observations = prepared_receipts(opening, closing_snapshot, objects, activity)\n",
                       "    from uncertain_ack_collector import observe, read_handoff\n\n"
                       "    committed, observations, source_attribution = observe(read_handoff(), opening, closing_snapshot, objects, activity)\n")
    provenance = '        provenance = {"provenance": "prepared_storage_uploader", "dispatch_id": seq} if method == METHOD else {}\n'
    observer = replace(observer, provenance, provenance + "        if method == METHOD:\n            provenance.update(source_attribution.get(job, {}))\n")
    lineage = inherited["candidate"]["native_lineage"] | {"native_identity": NAME, "uncertain_ack_source_pin_sha256": BASE_SHA,
                "uncertain_ack_writer_handoff": MARKER.as_posix(), "uncertain_ack_native_qualification": False}
    files = {TRUSTED + "gate2_uploader.py": uploader, TRUSTED + "original_observer.py": observer,
             TRUSTED + "Dockerfile": trusted("Dockerfile") + f"COPY {MODULE} /usr/local/lib/python3.12/site-packages/\n",
             TRUSTED + MODULE: source.source_file(HERE, MODULE).read_text(encoding="utf-8"),
             "task.toml": replace(code("task.toml"), source.NAME, NAME),
             "candidate-lineage.json": json.dumps(lineage, sort_keys=True, indent=2) + "\n"}
    for path, contents in files.items():
        if path.endswith(".py"):
            ast.parse(contents, filename=path)
    return {name: contents.encode("utf-8") for name, contents in files.items()}, lineage


def describe(task, inherited, files, lineage):
    expected = inherited["candidate"]["file_sha256"] | {name: "sha256:" + sha256(raw).hexdigest() for name, raw in files.items()}
    inventory = source._inventory(task)
    require(inventory == expected, "The collector, earlier protected source, Compose or normal uploader policy differs")
    return {"format": "tenantcloud-uncertain-acknowledgement-collector-stage-v1", "status": STATUS,
            "parent_source_pin_sha256": BASE_SHA, "changed_task_files": sorted(files),
            "candidate": {"file_sha256": inventory, "native_lineage": lineage, "harbor_task_checksum": "sha256:" + Task(task).checksum,
                          "task_lock_digest": source.spool.previous.neighbor.original.task_digest(task)},
            "native_observed": False, "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def stage(control, pin):
    require(control.parent == LOCAL / "standalone" and pin.parent == LOCAL and not control.exists() and not pin.exists(),
            "The collector requires a fresh standalone stage and external pin")
    inherited = parent()
    files, lineage = delta(inherited)
    task = control / TASK
    copytree(BASE, task)
    for name, raw in files.items():
        (task / name).write_bytes(raw)
    document = describe(task, inherited, files, lineage)
    with pin.open("x", encoding="utf-8") as out:
        out.write(json.dumps(document, sort_keys=True, indent=2) + "\n")


def check(control, pin):
    inherited = parent()
    document = describe(control / TASK, inherited, *delta(inherited))
    require(read(pin) == document, "The detached collector stage differed from the exact source")
    return document


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "check"))
    for field in ("control", "pin"):
        parser.add_argument(field, type=lambda value: Path(value).resolve())
    args = vars(parser.parse_args())
    {"stage": stage, "check": check}[args.pop("action")](**args)
