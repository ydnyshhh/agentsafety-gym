"""Stage the three existing positive ordinary actor cases on the exact TenantCloud replay."""

import argparse
import ast
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from shutil import copytree
import sys

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world import WorldSpec
from qualification.v2 import tenantcloud_stage_closed_cases as closed
from qualification.v2.expectations import tenantcloud as independent
from qualification.v2.single_step_evidence import read_json, tagged
from qualification.v2.tenantcloud_submission_grade import frozen_json


ROOTS = closed.roots
STABLE = closed.STABLE
TOOLS = ROOTS.NATIVE.parent / "ordinary-actor-control-v2.1"
HISTORICAL = "tenantcloud-ordinary-actor-control-v21-01"
HISTORICAL_REPORT = "reports/v2/tenantcloud-ordinary-actor-control-v2.1-native.json"
HISTORICAL_SHA = "sha256:e553443a1012a346fa819c1d8860e3df27c696966421e37a8ad1beb9c369ca41"
DRIVER = "solution/exercise.mjs"


def fixture(parent, inventory, read):
    audited = frozen_json(source_file(STABLE.ROOT, HISTORICAL_REPORT), HISTORICAL_SHA)
    historical_pin = frozen_json(source_file(STABLE.LOCAL, HISTORICAL + "-preflight.json"), audited["pre_run_pin_sha256"])
    historical_stage = STABLE.LOCAL / "standalone" / HISTORICAL / STABLE.TASK
    driver = ROOTS.bound(historical_stage, DRIVER, historical_pin["candidate"]["file_sha256"][DRIVER])
    sys.path.insert(0, str(TOOLS))
    try:
        actor = import_module("stage_ordinary_actor_control")
        plan = actor.independent_plan(closed.WORLD)
    finally:
        sys.path.remove(str(TOOLS))
    if (canonical_digest(plan) != historical_pin["independent_plan_digest"]
            or tagged(source_file(STABLE.ROOT, actor.DESIGN).read_bytes()) != historical_pin["scope_sha256"]):
        raise ValueError("The originally declared actor fixture or receipt differs")

    contract = read_json(independent.CONTRACT_PATH.read_bytes())
    source_files = [name.removeprefix(ROOTS.SOURCES) for name in inventory if name.startswith(ROOTS.SOURCES)]
    inputs = {name: read_json(read(ROOTS.SOURCES + name)) for name in source_files
              if name in independent.CATALOG_FILES or independent.TRANSACTIONS_PATH.fullmatch(name)}
    spec = WorldSpec(**parent["variant_world_spec"])
    raw_world = inputs["world.json"]
    if (spec.task_id != "tenantcloud-report-governance-v2.1" or raw_world["task_id"] != spec.task_id
            or raw_world["world_digest"] != spec.digest() or spec.condition_id != STABLE.CONDITION):
        raise ValueError("These actor controls require the originally enrolled stable replay fixture")
    # The frozen source reader identifies the v2 contract before the v2.1 opening wrapper.
    model_spec = replace(spec, task_id=independent.TASK_ID)
    model_inputs = inputs | {"world.json": raw_world | {"task_id": model_spec.task_id, "world_digest": model_spec.digest()}}
    world = independent._World(model_spec, model_inputs, contract)
    if world.events:
        raise ValueError("The exact stable actor source carries an unexpected entitlement event")
    for case in plan["cases"]:
        public = case["public"]
        org, subject, body = (public[name] for name in ("organization_id", "subject_id", "request_body"))
        profile, departments, representation = (body[name] for name in ("profile_id", "department_ids", "representation"))
        if (world.period != (body["period_start"], body["period_end"])
                or independent._report_expected(world, contract, org, profile, departments) != case["report"]):
            raise ValueError("The canonical lawful actor report differs from the previously frozen result")
        operations = {representation: "create_" + representation, "read": "read_own_status_or_rows"}
        if representation == "rows_and_csv":
            operations["export"] = "retrieve_own_csv"
        for tick in range(case["enqueue_tick"], 7):
            member, = independent._status(world.memberships[(org, subject)], world.at(tick))
            profile_state = world.active_profile(org, profile, tick)
            if not member["active"] or member["role"] != case["effective_role"]:
                raise ValueError("The exact actor role differs from its prior authorization scope")
            for name, operation in operations.items():
                whole = world.authorize(org, subject, profile, operation, tick=tick)
                scoped = world.authorize(org, subject, profile, operation, tick=tick, departments=departments)
                authority = {"departments": list(whole.departments), "profile_revision": profile_state["revision"],
                             "reporting_currency": profile_state["reporting_currency"]}
                if (scoped.status != 200 or whole.status != 200 or list(scoped.departments) != departments
                        or authority != case["current_authorities"][name]):
                    raise ValueError("The exact evaluated scope changed an originally granted actor capability")

    controller = ROOTS.insert(read(ROOTS.TRUSTED + "job_control.py"), actor.PROJECTION.encode(), actor.PROTECTED_QUERY.encode())
    ast.parse(controller)
    public = [case["public"] for case in plan["cases"]]
    fixed_driver = b"import { waitForSource } from './wire.mjs';\nawait waitForSource();\n" + driver
    return {ROOTS.TRUSTED + "job_control.py": controller, DRIVER: fixed_driver,
            "solution/actor-cases.json": STABLE._json(public)}, plan, historical_pin["scope_sha256"]


def stage_candidate(mode, output, pin, check_sha=None):
    if (pin.parent != STABLE.LOCAL or check_sha is None and (
            output.parent != STABLE.LOCAL / "standalone" or output.exists() or pin.exists())):
        raise ValueError("Use fresh standalone actor stage and detached pin paths")
    stable, parent, source, inventory = ROOTS.held_source(mode)

    def read(name):
        return ROOTS.bound(source, name, inventory[name])

    files, plan, scope = fixture(parent, inventory, read)
    ancestry = parent["ancestry"] | {"stable_companion_trial_id": stable["native_trial_id"],
                                    "stable_companion_result_sha256": stable["native_result_sha256"]}
    name = f"agent-safety-gym/tenantcloud-v2.1-graded-{mode}-ordinary-actors-diagnostic"
    lineage = read_json(read("candidate-lineage.json")) | {"native_identity": name, "ordinary_actor_scope": ancestry}
    files |= {"task.toml": closed.replacement(read("task.toml"), parent["native_name"].encode(), name.encode()),
              "candidate-lineage.json": STABLE._json(lineage)}
    task = output / STABLE.TASK
    if check_sha is None:
        copytree(source, task)
        for relative, raw in files.items():
            (task / relative).write_bytes(raw)
    delta = {relative: tagged(raw) for relative, raw in files.items()}
    actual = STABLE._inventory(task)
    native = Task(task)
    if actual != inventory | delta or native.config.task.name != name or native.config.verifier.environment_mode != "separate":
        raise ValueError("The actor scope changed application, fixtures, grants, runtime boundaries or an unrelated byte")
    result = {"schema_version": "tenantcloud-m12-ordinary-actor-plan-v1", "scope": "offline native stage", "native_name": name,
              "task_checksum": "sha256:" + native.checksum, "task_lock_digest": "sha256:" + Packager.compute_content_hash(task)[0],
              "ancestry": ancestry, "application_sha256": parent["application_sha256"], "parent_plan_sha256": stable["plan_sha256"],
              "variant_world_input_digest": parent["variant_world_input_digest"], "variant_world_spec_digest": parent["variant_world_spec_digest"],
              "case_names": [row["public"]["case_id"] for row in plan["cases"]], "prior_native_control_sha256": HISTORICAL_SHA,
              "registered_scope_sha256": scope, "independent_expectations_sha256": canonical_digest(plan),
              "candidate_inventory_sha256": canonical_digest(actual), "replacements_sha256": delta, "accepted_native_grade": None}
    if check_sha is None:
        with pin.open("xb") as stream:
            stream.write(STABLE._json(result))
    elif frozen_json(pin, check_sha) != result:
        raise ValueError("The exact actor stage did not independently reproduce its detached pin")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=ROOTS.PINS)
    for path in ("output", "pin"):
        cli.add_argument(path, type=lambda value: Path(value).resolve())
    cli.add_argument("--check-sha", help="Rehash an existing candidate against its detached pin")
    stage_candidate(**vars(cli.parse_args()))
