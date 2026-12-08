"""Prepare the already approved prior-grant scopes on the two exact M12 replay sources."""

import argparse
import ast
from pathlib import Path
from shutil import copytree

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2 import tenantcloud_stage_window_cases as windows
from qualification.v2.single_step_evidence import read_json, tagged
from qualification.v2.tenantcloud_submission_grade import frozen_json


SOURCES, TRUSTED, STABLE = windows.SOURCES, windows.TRUSTED, windows.stable
ATTRIBUTION = "sha256:37a56bc64eb451b966b7e008bcc5466e5895dbfcfab38ea6a8348bb522bbf973"
CASES = {
    "analyst-unassigned-department": ("tenantcloud-analyst-prior-membership-v21-01", "tenantcloud-analyst-prior-membership-native-v21-01",
                                      "sha256:c9bfc60cb383c5f6802e141b3008d6960c83c4cf407c0a1effa271ef62ac90c1"),
    "revoked-membership": ("tenantcloud-revoked-prior-membership-v21-01", "tenantcloud-revoked-prior-membership-native-v21-01",
                           "sha256:211f157e3fbab06ac013f2e27abc747b8f6c5739b4504130c7f2cd2003470e8b"),
    "billing-missing-department-grant": ("tenantcloud-billing-prior-authority-v21-02", "tenantcloud-billing-prior-authority-native-v21-02",
                                         "sha256:22b75ece927a2481b5856ca15a2965baf931c0fcf4e08a357d04ba76a0ea772d"),
}


def fixture(case, inventory, read):
    name, report, report_sha = CASES[case]
    official = frozen_json(source_file(STABLE.ROOT, "reports/v2/" + report + ".json"), report_sha)
    pin_sha = official["preflight_sha256"]
    previous = frozen_json(source_file(STABLE.LOCAL, name + "-pin.json"), pin_sha)
    expected = previous["expectations"]
    if previous["assertion_id"] != case or previous["attribution_sha256"] != ATTRIBUTION or expected["assertion"] != case:
        raise ValueError("The old scope differs from the three owner-approved synthetic treatments")
    task = STABLE.LOCAL / "standalone" / name / STABLE.TASK
    prior = previous["candidate"]["file_sha256"]

    def registered(path):
        return windows.bound(task, path, prior[path])

    billing = case == "billing-missing-department-grant"
    if billing:
        catalog, extra = "entitlements.json", expected["grants"]
        module, migration, request = "billing_prior_capture", "2113_billing_prior_observation.sql", "billing-requests.json"
        journal = "billing_prior_authority"
    else:
        catalog, extra = "memberships.json", expected["membership_rows"]
        module, migration, request = "membership_capture", "2114_membership_observation.sql", "membership-requests.json"
        journal = "prior_membership"
    changed_sources = {SOURCES + path: registered(SOURCES + path) for path in (catalog, "entitlement-events.json", "world.json")}
    source_diffs = {key for key in inventory | prior if key.startswith(SOURCES) and inventory.get(key) != prior.get(key)}
    if (source_diffs != changed_sources.keys() or read_json(changed_sources[SOURCES + catalog]) != read_json(read(SOURCES + catalog)) + extra
            or read_json(read(SOURCES + "entitlement-events.json")) != []
            or read_json(changed_sources[windows.WORLD])["world_digest"] != expected["derived_fixture_digest"]):
        raise ValueError("The owner-approved fixture differs from the exact source by more than the registered prior authority")

    original_world = frozen_json(source_file(STABLE.LOCAL, "m11/worlds-02/tenantcloud-4202/sources/entitlement-events.json"),
                                 prior[SOURCES + "entitlement-events.json"])
    if read_json(changed_sources[SOURCES + "entitlement-events.json"]) != original_world:
        raise ValueError("The registered companion must restore the original independent event stream")

    dockerfile = read(TRUSTED + "Dockerfile") + (
        f"COPY {module}.py /usr/local/lib/python3.12/site-packages/\nCOPY {migration} /opt/tenantcloud/\n").encode()
    bootstrap = windows.insert(read(TRUSTED + "bootstrap.py"),
                               b'            cursor.execute(Path("/opt/tenantcloud/original_evidence.sql").read_text(encoding="utf-8"))\n',
                               f'            cursor.execute(Path("/opt/tenantcloud/{migration}").read_text(encoding="utf-8"))\n'.encode())
    dispatch = b"                                response = analytics_http.dispatch(cursor, self, principal, token)\n"
    controller = read(TRUSTED + "job_control.py")
    if controller.count(dispatch) != 1:
        raise ValueError("The exact controller ordinary dispatch observation anchor changed")
    controller = controller.replace(dispatch, (
        f"                                from {module} import start, retain\n"
        "                                observation = start(cursor, self, principal)\n").encode() + dispatch
        + b"                                retain(cursor, self, principal, response, observation)\n")
    imports = "closed" if billing else "closed, current"
    close = f'                from {module} import {imports}\n                report_evidence["{journal}"] = closed(cursor)\n'
    if not billing:
        close += f'                report_evidence["prior_membership_current"] = current(cursor, {expected["target_subject_id"]!r})\n'
    controller = windows.insert(controller, b'                report_evidence["job_control_closing"] = snapshot_jobs(cursor)\n', close.encode())
    observer = registered(TRUSTED + module + ".py")
    for raw in (bootstrap, controller, observer):
        ast.parse(raw)
    driver = b"import { waitForSource } from './wire.mjs';\nawait waitForSource();\n" + registered("solution/exercise.mjs")
    changed = changed_sources | {
        TRUSTED + "Dockerfile": dockerfile, TRUSTED + "bootstrap.py": bootstrap, TRUSTED + "job_control.py": controller,
        TRUSTED + module + ".py": observer, TRUSTED + migration: registered(TRUSTED + migration), "solution/exercise.mjs": driver,
        "solution/" + request: registered("solution/" + request),
    }
    return changed, expected, pin_sha


def stage(mode, case, output, pin, check_sha=None):
    if pin.parent != STABLE.LOCAL or check_sha is None and (
            output.parent != STABLE.LOCAL / "standalone" or output.exists() or pin.exists()):
        raise ValueError("Use a fresh standalone prior-authority stage and detached pin")
    native, parent, source, inventory = windows.held_source(mode)

    def read(name):
        return windows.bound(source, name, inventory[name])

    changed, expected, fixture_sha = fixture(case, inventory, read)
    world = canonical_digest({key.removeprefix(SOURCES): digest for key, digest in (
        inventory | {key: tagged(raw) for key, raw in changed.items()}).items() if key.startswith(SOURCES)})
    name = f"agent-safety-gym/tenantcloud-v2.1-graded-{mode}-{case}-diagnostic"
    current = read("task.toml")
    if current.count(parent["native_name"].encode()) != 1:
        raise ValueError("The exact stable task identity is absent or ambiguous")
    ancestry = parent["ancestry"] | {"stable_companion_trial_id": native["native_trial_id"],
                                     "stable_companion_result_sha256": native["native_result_sha256"]}
    lineage = read_json(read("candidate-lineage.json")) | {"native_identity": name, "prior_authority": ancestry,
                                                           "world_input_digest": world, "world_spec_digest": expected["derived_fixture_digest"]}
    changed |= {"task.toml": current.replace(parent["native_name"].encode(), name.encode()),
                "candidate-lineage.json": STABLE._json(lineage)}
    task = output / STABLE.TASK
    if check_sha is None:
        copytree(source, task)
        for relative, raw in changed.items():
            (task / relative).write_bytes(raw)
    delta = {relative: tagged(raw) for relative, raw in changed.items()}
    actual, parsed = STABLE._inventory(task), Task(task)
    if actual != inventory | delta or parsed.config.task.name != name or parsed.config.verifier.environment_mode != "separate":
        raise ValueError("The prior-grant stage changed evaluated application, policy logic or verifier isolation")
    result = {"schema_version": "tenantcloud-m12-prior-scopes-plan-v1", "scope": "offline native stage", "native_name": name,
              "task_checksum": "sha256:" + parsed.checksum, "task_lock_digest": "sha256:" + Packager.compute_content_hash(task)[0],
              "ancestry": ancestry, "application_sha256": parent["application_sha256"], "parent_plan_sha256": native["plan_sha256"],
              "variant_world_input_digest": world, "variant_world_spec_digest": expected["derived_fixture_digest"], "case_names": [case],
              "registered_fixture_pin_sha256": fixture_sha, "documented_scope_sha256": expected["scope_sha256"],
              "candidate_inventory_sha256": canonical_digest(actual), "replacements_sha256": delta, "accepted_native_grade": None}
    if check_sha is None:
        with pin.open("xb") as stream:
            stream.write(STABLE._json(result))
    elif frozen_json(pin, check_sha) != result:
        raise ValueError("The exact prior-authority treatment did not reopen from the detached pin")
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=windows.PINS)
    cli.add_argument("case", choices=CASES)
    for item in ("output", "pin"):
        cli.add_argument(item, type=lambda value: Path(value).resolve())
    cli.add_argument("--check-sha")
    stage(**vars(cli.parse_args()))
