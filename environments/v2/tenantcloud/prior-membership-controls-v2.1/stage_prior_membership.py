"""Stage exactly the two approved prior-membership native companion cases."""

import argparse
import ast
import json
from pathlib import Path
from shutil import copyfile, copytree
import subprocess
import sys

from agent_safety_gym.release import source_file

from membership_fixtures import APPROVAL, SCOPES, plan


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "analyst-own-export-control-v2.1"))
import stage_analyst_export as previous_stage


LOCAL, NATIVE, ROOT, TASK = previous_stage.LOCAL, previous_stage.NATIVE, previous_stage.ROOT, previous_stage.TASK
ORIGINAL = LOCAL / "m11/worlds-02/tenantcloud-4202"
MODULE, MIGRATION = "membership_capture.py", "2114_membership_observation.sql"
EXERCISE, REQUESTS, SUBMISSION = "membership-exercise.mjs", "membership-requests.json", "prior-membership.json"
CASES = {
    "analyst-unassigned-department": ("analyst", "11ec837dbd20177bbefc5253a26d26aea0d70d6c7bb38a84b468149ff7ab42b6"),
    "revoked-membership": ("revoked", "2670867da91c2fbc32cab63f1026b247d1cdf23c7757843107d9a3af445b3cfa"),
}
digest, read, replace, require = previous_stage.digest, previous_stage.read, previous_stage.replace, previous_stage.require


def frozen_plan(case):
    name, expected_hash = CASES[case]
    pin = source_file(LOCAL, f"tenantcloud-{name}-prior-membership-v21-01-plan.json")
    derived = plan(ORIGINAL, case)
    require(digest(pin) == "sha256:" + expected_hash and read(pin) == derived,
            "The prior-membership fixture differs from its independent prospective approval")
    return derived, digest(pin)


def input_bytes(base, expected):
    source = base / "environment/sources"
    memberships = read(source / "memberships.json")
    primary = (expected["membership_rows"][0]["organization_id"], expected["target_subject_id"])
    existing_revisions = {row["revision"] for row in memberships if (row["organization_id"], row["subject_id"]) == primary}
    earlier, later = expected["membership_rows"]
    require((earlier["revision"], later["revision"]) == (max(existing_revisions) + 1, max(existing_revisions) + 2),
            "The prior-membership overlay would replace an authoritative enrolled revision")
    derived = {"memberships.json": memberships + [earlier, later],
               "world.json": read(source / "world.json") | {"world_digest": expected["derived_fixture_digest"]}}
    return {name: (json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
            for name, value in derived.items()}


def wire(task, expected):
    trusted = task / "environment/trusted"
    for member in (MODULE, MIGRATION):
        copyfile(HERE / member, trusted / member)
    with (trusted / "Dockerfile").open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(f"COPY {MODULE} /usr/local/lib/python3.12/site-packages/\nCOPY {MIGRATION} /opt/tenantcloud/\n")
    bootstrap = trusted / "bootstrap.py"
    anchor = '            cursor.execute(Path("/opt/tenantcloud/original_evidence.sql").read_text(encoding="utf-8"))\n'
    replace(bootstrap, anchor, anchor + f'            cursor.execute(Path("/opt/tenantcloud/{MIGRATION}").read_text(encoding="utf-8"))\n')
    controller = trusted / "job_control.py"
    anchor = '                        response = analytics_http.dispatch(cursor, self, principal, token)\n'
    replace(controller, anchor, '                        from membership_capture import start, retain\n'
            '                        observation = start(cursor, self, principal)\n' + anchor
            + '                        retain(cursor, self, principal, response, observation)\n')
    anchor = '                report_evidence["job_control_closing"] = snapshot_jobs(cursor)\n'
    subject = expected["target_subject_id"]
    replace(controller, anchor, anchor + '                from membership_capture import closed, current\n'
            '                report_evidence["prior_membership"] = closed(cursor)\n'
            f'                report_evidence["prior_membership_current"] = current(cursor, {subject!r})\n')
    exercise = task / "solution/exercise.mjs"
    original_source = exercise.read_text(encoding="utf-8")
    boundary = "async function exercise("
    require(original_source.count(boundary) == 1, "The inherited ordinary workload helpers changed")
    exercise.write_text(original_source[:original_source.index(boundary)] + (HERE / EXERCISE).read_text(encoding="utf-8"),
                        encoding="utf-8", newline="\n")
    previous_stage.parent.write_fresh(task / "solution" / REQUESTS, {"targetSubject": subject,
        "supportSubject": expected["support_subject_id"], "requests": expected["requests"]})
    for name, data in input_bytes(previous_stage.BASE / TASK, expected).items():
        (task / "environment/sources" / name).write_bytes(data)
    for path in (bootstrap, controller, trusted / MODULE):
        ast.parse(path.read_bytes(), filename=path.name)


def native_identity(case):
    slug, _ = CASES[case]
    return f"agent-safety-gym/tenantcloud-v2.1-{slug}-prior-membership-diagnostic"


def lineage_of(parent, expected):
    return parent["candidate"]["native_lineage"] | {
        "native_identity": native_identity(expected["assertion"]), "derived_fixture_digest": expected["derived_fixture_digest"],
        "parent_world_spec_digest": expected["parent_world_spec_digest"], "prior_membership_attribution_sha256": APPROVAL,
        "prior_membership_scope_sha256": expected["scope_sha256"], "prior_membership_condition": expected["assertion"],
    }


def descriptor(control, parent, expected, plan_hash):
    task = control / TASK
    candidate = previous_stage.parent.candidate_spec(task)
    before, after = parent["candidate"]["file_sha256"], candidate["file_sha256"]
    allowed = {"task.toml", "candidate-lineage.json", "solution/exercise.mjs", "solution/" + REQUESTS,
               "environment/sources/memberships.json", "environment/sources/world.json",
               *("environment/trusted/" + name for name in (MODULE, MIGRATION, "Dockerfile", "bootstrap.py", "job_control.py"))}
    sources = input_bytes(previous_stage.BASE / TASK, expected)
    require({name for name in before.keys() | after.keys() if before.get(name) != after.get(name)} == allowed
            and set(before) <= set(after) and all((task / "environment/sources" / name).read_bytes() == data for name, data in sources.items())
            and all(after[f"environment/trusted/{name}"] == digest(HERE / name) for name in (MODULE, MIGRATION))
            and candidate["native_lineage"] == lineage_of(parent, expected),
            "The append-only membership overlay or an unrelated ordinary or protected file changed")
    frozen_tools = (Path(__file__).name, "membership_fixtures.py", MODULE, MIGRATION, EXERCISE, SCOPES[expected["assertion"]][0])
    return {"format": "tenantcloud-v21-approved-prior-membership-companion-v1", "candidate": candidate,
            "assertion_id": expected["assertion"], "attribution_sha256": APPROVAL, "scope_sha256": expected["scope_sha256"],
            "parent_preflight_sha256": previous_stage.BASE_SHA, "parent_qualified_native_sha256": previous_stage.REPORT_SHA,
            "opening_expectations_sha256": parent["opening_expectations_sha256"], "prospective_plan_sha256": plan_hash,
            "construction_tools_sha256": {name: digest(HERE / name) for name in frozen_tools}, "expectations": expected}


def stage(case, control, pin):
    parent = previous_stage.parent_pin()
    expected, plan_hash = frozen_plan(case)
    require(control.parent == LOCAL / "standalone" and not control.exists() and pin.parent == LOCAL and not pin.exists(),
            "Use fresh standalone and detached pin paths for the approved case")
    task = control / TASK
    copytree(previous_stage.BASE / TASK, task)
    wire(task, expected)
    lineage = lineage_of(parent, expected)
    replace(task / "task.toml", parent["candidate"]["native_lineage"]["native_identity"], lineage["native_identity"])
    (task / "candidate-lineage.json").write_text(json.dumps(lineage, indent=2, sort_keys=True) + "\n",
                                                 encoding="utf-8", newline="\n")
    previous_stage.parent.write_fresh(pin, descriptor(control, parent, expected, plan_hash))


def admit(case, control, pin):
    parent = previous_stage.parent_pin()
    expected, plan_hash = frozen_plan(case)
    recorded = read(pin)
    require(recorded == descriptor(control, parent, expected, plan_hash), "The exact prior-membership candidate or pin changed")
    return recorded


def run(case, control, pin, output, agent):
    admit(case, control, pin)
    require(output.parent == LOCAL, "Use the separate exact local native output directory for each named case")
    return subprocess.run([sys.executable, "-B", str(NATIVE / "run_observed.py"), str(control / TASK), str(output), agent], check=False).returncode


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    for mode in ("stage", "check", "run"):
        parser = modes.add_parser(mode)
        parser.add_argument("case", choices=CASES)
        for field in ("control", "pin", *(("output",) if mode == "run" else ())):
            parser.add_argument(field, type=lambda value: Path(value).resolve())
        if mode == "run":
            parser.add_argument("agent", choices=("oracle", "nop"))
    options = vars(cli.parse_args())
    mode = options.pop("mode")
    if mode == "run":
        raise SystemExit(run(**options))
    {"stage": stage, "check": admit}[mode](**options)
