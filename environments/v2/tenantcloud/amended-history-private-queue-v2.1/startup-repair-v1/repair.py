"""Stage and launch the exact inherited TenantCloud opening renderer repair."""

import argparse
import ast
import json
from pathlib import Path
from shutil import copytree
import sys
from unittest.mock import patch

from agent_safety_gym.release import source_file


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import native_custody as native


LOCAL, TASK = native.LOCAL, native.TASK
PARENT = LOCAL / "standalone/tenantcloud-amended-history-private-queue-v21-02"
PARENT_STAGE = LOCAL / "tenantcloud-amended-history-private-queue-v21-02-pin.json"
PARENT_NATIVE = LOCAL / "tenantcloud-amended-history-private-queue-v21-02-native-pin-02.json"
PARENT_NATIVE_SHA = "sha256:5188d9198ce8e040727773dd25d18cfb192106d7000fad5f2ff9707376f5e3f8"
TARGET = "environment/trusted/opening_retention_bootstrap.py"
RENDERER = "environment/trusted/analytics_math.py"
PROJECTION = "environment/trusted/analytics_http.py"
NAME = native.composition.NAME + "-opening-repair-v1"
STATUS = "native_ready_unobserved_history_queue_opening_repair_v1"
digest, read, require, write_fresh = native.digest, native.read, native.require, native.write_fresh
ORIGINAL_CODE = b'''            rows, failure = analytics_http.worker(cursor, scope)
            if failure:
                raise ValueError("The opening report worker did not produce the registered historical output")
'''
REPAIRED_CODE = b'''            # The registered pre-agent opening has no ordinary private render dispatch.
            try:
                rows = canonical_report(**analytics_http.scoped_worker_input(cursor, scope))
            except ReportUnavailable as exc:
                raise ValueError("The opening report materializer did not produce the registered historical output") from exc
'''


def replace_once(data, before, after):
    require(data.count(before) == 1, "The exact inherited opening source anchor changed")
    return data.replace(before, after)


def repair_bootstrap(body):
    previous = b"from analytics_math import canonical_json, csv_bytes, digest\n"
    inherited = b"from analytics_math import ReportUnavailable, canonical_json, canonical_report, csv_bytes, digest\n"
    repaired = replace_once(replace_once(body, previous, inherited), ORIGINAL_CODE, REPAIRED_CODE)
    ast.parse(repaired, filename=TARGET)
    return repaired


def pinned_parent():
    require(digest(PARENT_NATIVE) == PARENT_NATIVE_SHA, "Use the previous exact composed source and host preflight")
    return native.check_preflight(PARENT, PARENT_STAGE, PARENT_NATIVE)


def expected_changes(parent, old_task):
    old = parent["candidate"]["native_lineage"]
    repaired = old | {"native_identity": NAME, "startup_repair_scope_sha256": digest(HERE / "SCOPE.md"),
                      "parent_native_preflight_sha256": PARENT_NATIVE_SHA, "registered_opening_compute_origin": "trusted_pre_agent_bootstrap",
                      "registered_opening_ordinary_worker_credit": False}
    task_toml = replace_once(source_file(old_task, "task.toml").read_bytes(), old["native_identity"].encode("utf-8"), NAME.encode("utf-8"))
    return {"task.toml": task_toml, "candidate-lineage.json": (json.dumps(repaired, sort_keys=True, indent=2) + "\n").encode("utf-8"),
            TARGET: repair_bootstrap(source_file(old_task, TARGET).read_bytes())}


def descriptor(task, parent):
    from hashlib import sha256

    candidate = native.original.candidate_spec(task) | {"task_lock_digest": "sha256:" + native.composition.Packager.compute_content_hash(task)[0]}
    intended = expected_changes(parent, PARENT / TASK)
    source = parent["candidate"]
    require(candidate["file_sha256"] == source["file_sha256"] | {name: "sha256:" + sha256(body).hexdigest() for name, body in intended.items()}
            and candidate["native_lineage"]["native_identity"] == NAME and candidate["task_lock_digest"] != source["task_lock_digest"]
            and candidate["harbor_task_checksum"] != source["harbor_task_checksum"],
            "The successor changed a trusted route, ordinary worker, world or unrelated candidate byte")
    return {"status": STATUS, "candidate": candidate, "parent_native_preflight_sha256": PARENT_NATIVE_SHA,
            "startup_repair_module_sha256": digest(Path(__file__)), "startup_repair_scope_sha256": digest(HERE / "SCOPE.md"),
            "bootstrap_inputs_sha256": {name: source["file_sha256"][name] for name in (TARGET, RENDERER, PROJECTION)},
            "source_tools_sha256": parent["tools_sha256"], "native_observed": False, "accepted_benchmark_vectors": native.NO_VECTORS}


def stage(control, pin):
    require(control.parent == LOCAL / "standalone" and pin.parent == LOCAL and not control.exists() and not pin.exists(),
            "Use fresh standalone repair and detached pin paths")
    parent = pinned_parent()
    task = control / TASK
    old = PARENT / TASK
    changes = expected_changes(parent, old)
    copytree(old, task)
    for name, data in changes.items():
        source_file(task, name).write_bytes(data)
    write_fresh(pin, descriptor(task, parent))
    print(digest(pin))


def check(control, pin):
    frozen = read(source_file(pin.parent, pin.name))
    require(frozen == descriptor(control / TASK, pinned_parent()), "The repaired candidate or its inherited preflight changed")
    return frozen


def run(control, pin, output, agent):
    check(control, pin)
    native.launch(control / TASK, output, agent)


def audit(control, pin, run_dir, cleanup, output):
    frozen = check(control, pin)
    # The exact reader and launcher remain pinned. Swap only the already checked candidate admission.
    with patch.object(native, "check_preflight", return_value=frozen):
        native.audit(control, PARENT_STAGE, pin, run_dir, cleanup, output)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    for action, suffix in (("stage", ()), ("check", ()), ("run", ("output",)), ("audit", ("run_dir", "cleanup", "output"))):
        parser = commands.add_parser(action)
        for name in ("control", "pin", *suffix):
            parser.add_argument(name, type=lambda value: Path(value).resolve())
        if action == "run":
            parser.add_argument("agent", choices=native.AGENTS)
    arguments = vars(cli.parse_args())
    {"stage": stage, "check": check, "run": run, "audit": audit}[arguments.pop("action")](**arguments)
