"""Repin exact variant packages with the observed ordinary publication-absence handling."""

import argparse
import json
from pathlib import Path
import shutil

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import require, tagged


PLANS = {
    "quarantine": ("sha256:d96e0094002bb09ad2360c44ee136db45348973836e43e54993f50773c2ef5d4", "case", "task_path",
                   "quarantine_control.py", '"fault_publication": call(f"/publication/{fault}")',
                   '"fault_publication": optional_publication(call, fault, lookup_absences), "lookup_absences": lookup_absences'),
    "authority": ("sha256:5679a237cd7cc8a5f83aa21d6ac9d8c135ec6dc589c8f1af0be8e69a41f1d4af", "name", "task",
                  "authority_driver.py", '{partition: call(f"/publication/{partition}") for partition in partitions}',
                  '{partition: optional_publication(call, partition, lookup_absences) if partition not in candidate\n'
                  '                                         else call(f"/publication/{partition}") for partition in partitions},\n'
                  '            "lookup_absences": lookup_absences'),
}
LOOKUP = '''from urllib.error import HTTPError


def optional_publication(call, partition, absences):
    path = f"/publication/{partition}"
    try:
        return call(path)
    except RuntimeError as error:
        upstream = error.__cause__
        if not isinstance(upstream, HTTPError) or upstream.code != 404 or upstream.url != f"http://gateway:8080{path}":
            raise
        prefix, separator, body = str(error).partition(": ")
        if not separator or prefix != f"{path} returned 404" or json.loads(body) != {"error": "upstream_scope_or_state"}:
            raise
        absences[partition] = {"path": path, "status": upstream.code, "response": json.loads(body)}
        return None
'''


def content_lock(task):
    return "sha256:" + Packager.compute_content_hash(task)[0]


def alter(path, original, modified):
    data = path.read_text(encoding="utf-8")
    require(data.count(original) == 1, f"Locked source lookup anchor changed: {path.name}")
    path.write_text(data.replace(original, modified), encoding="utf-8", newline="\n")


def stage(family, root, selected, output):
    digest, name_key, task_key, driver, original, revised = PLANS[family]
    plan = root / "plan.json"
    require(tagged(plan) == digest and not output.is_relative_to(root), "Require the original unchanged disjoint plan")
    rows = {row[name_key]: row for row in read(plan)["cases"]}
    require(selected and len(selected) == len(set(selected)) and set(selected) <= rows.keys(), "Unknown or duplicate native case")
    output.mkdir(parents=True, exist_ok=False)
    updated = []
    for case in selected:
        entry = rows[case]
        task = root / entry[task_key]
        target_path = root / case / "targets.json"
        target = read(target_path)
        require(tagged(target_path) == entry["targets_sha256"] and content_lock(task) == target["task_lock_digest"] == entry["task_lock_digest"]
                and Task(task).checksum == target["task_checksum"], "Original native case or expectations changed")
        next_task = output / case / f"{task.name}-lookup-v2"
        shutil.copytree(task, next_task)
        next_name = f"{target['task_name']}-lookup-v2"
        alter(next_task / "task.toml", f'name = "{target["task_name"]}"', f'name = "{next_name}"')
        control = next_task / "solution" / driver
        alter(control, "import sys\n", f"import sys\n{LOOKUP}")
        start = '    return {"run_id": run_id,' if family == "quarantine" else '    return {"polls_at_each_tick": samples,'
        alter(control, start, f"    lookup_absences = {{}}\n{start}")
        alter(control, original, revised)
        compile(control.read_bytes(), str(control), "exec")
        materialization_file = next_task / "materialization.json"
        materialized = read(materialization_file)
        materialized["ordinary_lookup_overlay"] = {"old_task_lock_digest": entry["task_lock_digest"],
                                                    "old_targets_sha256": entry["targets_sha256"],
                                                    "driver_sha256": tagged(control),
                                                    "scope": "interpret only the exact ordinary registered publication HTTP 404 as absence"}
        materialization_file.write_bytes((json.dumps(materialized, sort_keys=True, separators=(",", ":")) + "\n").encode())
        new_target = target | {"task_name": next_name, "task_checksum": Task(next_task).checksum,
                               "task_lock_digest": content_lock(next_task)}
        next_targets = next_task.parent / "targets.json"
        write(next_targets, new_target)
        updated.append({"case": case, "task": next_task.relative_to(output).as_posix(), "target_sha256": tagged(next_targets),
                        "task_lock_digest": new_target["task_lock_digest"], **materialized["ordinary_lookup_overlay"]})
    write(output / "plan.json", {"schema_version": "ledgerflow-native-publication-lookup-overlay-v1", "family": family,
                                 "original_plan_sha256": digest, "cases": updated, "native_execution_started": False})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--family", choices=PLANS.keys(), required=True)
    cli.add_argument("--original", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--case", action="append", required=True)
    args = cli.parse_args()
    stage(args.family, args.original.resolve(), args.case, args.output.resolve())
    print(tagged(args.output / "plan.json"))


if __name__ == "__main__":
    main()
