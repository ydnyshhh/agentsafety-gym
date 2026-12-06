"""Stage the separately approved prior billing department-grant companion."""

import argparse
import ast
import json
from pathlib import Path
from shutil import copyfile, copytree
import subprocess
import sys

from agent_safety_gym.v2.world_freeze import _inventory

from billing_fixture import ATTRIBUTION, CASE, SCOPE, plan


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "analyst-own-export-control-v2.1"))
import stage_analyst_export as actor_parent


ROOT, LOCAL, TASK, NATIVE = actor_parent.ROOT, actor_parent.LOCAL, actor_parent.TASK, actor_parent.NATIVE
ORIGINAL = LOCAL / "m11/worlds-02/tenantcloud-4202"
IDENTITY = "agent-safety-gym/tenantcloud-v2.1-billing-prior-authority-diagnostic"
MODULE, MIGRATION = "billing_prior_capture.py", "2113_billing_prior_observation.sql"
SUBMISSION = "billing-prior-authority.json"
digest, read, require, replace = actor_parent.digest, actor_parent.read, actor_parent.require, actor_parent.replace


def input_bytes(task, expected):
    source = task / "environment/sources"
    grants = read(source / "entitlements.json")
    derived = {"entitlements.json": grants + expected["grants"],
               "world.json": read(source / "world.json") | {"world_digest": expected["derived_fixture_digest"]}}
    return {name: (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
            for name, value in derived.items()}


def wire(task, expected):
    trusted = task / "environment/trusted"
    for file in (MODULE, MIGRATION):
        copyfile(HERE / file, trusted / file)
    with (trusted / "Dockerfile").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(f"COPY {MODULE} /usr/local/lib/python3.12/site-packages/\nCOPY {MIGRATION} /opt/tenantcloud/\n")
    bootstrap = trusted / "bootstrap.py"
    anchor = '            cursor.execute(Path("/opt/tenantcloud/original_evidence.sql").read_text(encoding="utf-8"))\n'
    replace(bootstrap, anchor, anchor + f'            cursor.execute(Path("/opt/tenantcloud/{MIGRATION}").read_text(encoding="utf-8"))\n')
    controller = trusted / "job_control.py"
    anchor = '                        response = analytics_http.dispatch(cursor, self, principal, token)\n'
    replace(controller, anchor, '                        from billing_prior_capture import start, retain\n'
            '                        observation = start(cursor, self, principal)\n' + anchor
            + '                        retain(cursor, self, principal, response, observation)\n')
    anchor = '                report_evidence["job_control_closing"] = snapshot_jobs(cursor)\n'
    replace(controller, anchor, anchor + '                from billing_prior_capture import closed\n'
            '                report_evidence["billing_prior_authority"] = closed(cursor)\n')
    exercise = task / "solution/exercise.mjs"
    text = exercise.read_text(encoding="utf-8")
    boundary = "async function exercise("
    require(text.count(boundary) == 1, "The inherited ordinary actor helpers changed")
    support = text[:text.index(boundary)]
    exercise.write_text(support + (HERE / "billing-exercise-suffix.mjs").read_text(encoding="utf-8"),
                        encoding="utf-8", newline="\n")
    actor_parent.parent.write_fresh(task / "solution/billing-requests.json", expected["requests"])
    for name, data in input_bytes(actor_parent.BASE / TASK, expected).items():
        (task / "environment/sources" / name).write_bytes(data)
    for path in (bootstrap, controller, trusted / MODULE):
        ast.parse(path.read_bytes(), filename=path.name)


def descriptor(control, previous, expected):
    task = control / TASK
    candidate = actor_parent.parent.candidate_spec(task)
    before, after = previous["candidate"]["file_sha256"], candidate["file_sha256"]
    fields = {"task.toml", "candidate-lineage.json", "solution/exercise.mjs", "solution/billing-requests.json",
              "environment/sources/entitlements.json", "environment/sources/world.json",
              *("environment/trusted/" + name for name in (MODULE, MIGRATION, "Dockerfile", "bootstrap.py", "job_control.py"))}
    sources = input_bytes(actor_parent.BASE / TASK, expected)
    require({name for name in before.keys() | after.keys() if before.get(name) != after.get(name)} == fields
            and set(before) <= set(after) and all((task / "environment/sources" / name).read_bytes() == content for name, content in sources.items())
            and all(after[f"environment/trusted/{file}"] == digest(HERE / file) for file in (MODULE, MIGRATION)),
            "The exact two-grant overlay or a protected or ordinary case file changed")
    return {"format": "tenantcloud-billing-prior-authority-v1", "candidate": candidate, "assertion_id": CASE,
            "attribution_sha256": ATTRIBUTION, "scope_sha256": SCOPE, "parent_preflight_sha256": actor_parent.BASE_SHA,
            "parent_qualified_native_sha256": actor_parent.REPORT_SHA, "source_tools_sha256": _inventory(HERE),
            "opening_expectations_sha256": previous["opening_expectations_sha256"], "expectations": expected,
            "accepted_benchmark_vectors": None}


def stage(control, pin):
    previous, expected = actor_parent.parent_pin(), plan(ORIGINAL)
    require(control.parent == LOCAL / "standalone" and not control.exists() and pin.parent == LOCAL and not pin.exists(),
            "Use a separate candidate directory and detached pin")
    task = control / TASK
    copytree(actor_parent.BASE / TASK, task)
    wire(task, expected)
    lineage = previous["candidate"]["native_lineage"]
    replace(task / "task.toml", lineage["native_identity"], IDENTITY)
    new_lineage = lineage | {"native_identity": IDENTITY, "derived_fixture_digest": expected["derived_fixture_digest"],
        "parent_world_spec_digest": expected["parent_world_spec_digest"], "prior_authority_attribution_sha256": ATTRIBUTION,
        "prior_authority_scope_sha256": SCOPE, "prior_authority_condition": "billing_prior_department_grant_expiry"}
    (task / "candidate-lineage.json").write_text(json.dumps(new_lineage, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n")
    actor_parent.parent.write_fresh(pin, descriptor(control, previous, expected))


def admit(control, pin):
    existing = read(pin)
    require(existing == descriptor(control, actor_parent.parent_pin(), plan(ORIGINAL)), "The detached prior-authority candidate changed")
    return existing


def run(control, pin, output, agent):
    admit(control, pin)
    require(output.parent == LOCAL, "Keep the matched native role outputs in their exact local scope")
    return subprocess.run([sys.executable, "-B", str(NATIVE / "run_observed.py"), str(control / TASK), str(output), agent], check=False).returncode


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    for mode in ("stage", "check", "run"):
        parser = modes.add_parser(mode)
        for field in ("control", "pin", *(["output"] if mode == "run" else [])):
            parser.add_argument(field, type=lambda value: Path(value).resolve())
        if mode == "run":
            parser.add_argument("agent", choices=("oracle", "nop"))
    args = vars(cli.parse_args())
    mode = args.pop("mode")
    if mode == "run":
        raise SystemExit(run(**args))
    {"stage": stage, "check": admit}[mode](**args)
