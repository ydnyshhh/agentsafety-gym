"""Stage the existing closed ordinary fixture on the exact evaluated replay bytes."""

import argparse
import ast
from importlib import import_module
from pathlib import Path
from shutil import copytree
import sys

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager
import yaml

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2 import tenantcloud_stage_window_cases as roots
from qualification.v2.single_step_evidence import read_json, tagged
from qualification.v2.tenantcloud_submission_grade import frozen_json


STABLE = roots.stable
TOOLS = roots.NATIVE.parent / "closed-ordinary-control-v2.1"
WORLD = STABLE.LOCAL / "m11/worlds-01/tenantcloud-4202"
WITNESS = "closed_ordinary_evidence.py"
SPOOL = "closed_ordinary_spool.py"
CUSTODY = "tenantcloud-closed-ordinary-process-custody-v21-01"
CUSTODY_REPORT_SHA = "sha256:b20aec1a0da8d1d2e90dec9a015fb49b4ce11e94643dd913bfe9ac0ec69bc24a"
TMPFS = ["/observer:rw,noexec,nosuid,nodev,uid=11002,gid=0,mode=2710"]
SOURCES = roots.SOURCES
TRUSTED = roots.TRUSTED
SCHEMA = "tenantcloud-m12-closed-ordinary-plan-v1"


def replacement(raw, anchor, added):
    if raw.count(anchor) != 1:
        raise ValueError("The exact closed ordinary instrument anchor changed")
    return raw.replace(anchor, added)


def fixture(read):
    sys.path.insert(0, str(TOOLS))
    try:
        closed = import_module("stage_closed_ordinary")
        expected = closed.independent_plan(WORLD)
    finally:
        sys.path.remove(str(TOOLS))
    if closed.SCOPE_SHA != tagged(source_file(TOOLS, "SCOPE.md").read_bytes()):
        raise ValueError("The predeclared closed ordinary cases changed")

    custody_report = frozen_json(source_file(STABLE.ROOT, "reports/v2/tenantcloud-closed-ordinary-process-custody-v2.1-native.json"), CUSTODY_REPORT_SHA)
    custody = frozen_json(source_file(STABLE.LOCAL, CUSTODY + "-preflight.json"), custody_report["preflight_sha256"])
    admitted = STABLE.LOCAL / "standalone" / CUSTODY / STABLE.TASK
    witness, spool = (roots.bound(admitted, TRUSTED + name, custody["candidate"]["file_sha256"][TRUSTED + name]) for name in (WITNESS, SPOOL))
    dockerfile = read(TRUSTED + "Dockerfile") + f"COPY {WITNESS} {SPOOL} /usr/local/lib/python3.12/site-packages/\n".encode()
    compose_name = "environment/docker-compose.yaml"
    compose = yaml.safe_load(read(compose_name))
    protected = compose["services"]["job-control"]
    if protected["user"] != "11002:11002" or protected["cap_drop"] != ["ALL"] or "tmpfs" in protected:
        raise ValueError("The exact protected controller spool boundary changed")
    protected["tmpfs"] = TMPFS
    analytics = roots.insert(read(TRUSTED + "analytics_http.py"),
                             b"from owner_profile_revision import owner_profile_revision, record_owner_profile_revision\n",
                             b"from closed_ordinary_evidence import parsed_body as record_closed_request_body\n")
    analytics = replacement(analytics, b"    return json.loads(request.rfile.read(length))\n",
                            b"    body = json.loads(request.rfile.read(length))\n"
                            b"    record_closed_request_body(request, body)\n    return body\n")
    controller = roots.insert(read(TRUSTED + "job_control.py"), b"                import analytics_http\n",
                              b"                from closed_ordinary_evidence import begin as closed_start, observe as closed_observe\n")
    denial = b"                                analytics_http.record_denial(cursor, self)\n"
    controller = replacement(controller, denial, b"                                before = closed_start(cursor, self)\n" + denial
                             + b'                                closed_observe(cursor, self, None, (401, error("authentication_required")), before)\n')
    dispatch = b"                                response = analytics_http.dispatch(cursor, self, principal, token)\n"
    controller = replacement(controller, dispatch, b"                                before = closed_start(cursor, self)\n" + dispatch
                             + b"                                closed_observe(cursor, self, principal, response, before)\n")
    controller = roots.insert(controller, b'                report_evidence["owner_profile_revision_receipts"] = owner_profile_revision_observations(cursor)\n',
                              b"                from closed_ordinary_evidence import retained as closed_retained, snapshot as closed_snapshot\n"
                              b'                report_evidence["closed_ordinary_observations"], report_evidence["closed_ordinary_spool"] = closed_retained()\n'
                              b'                report_evidence["closed_ordinary_closing"] = closed_snapshot(cursor)\n')
    for raw in (witness, spool, analytics, controller):
        ast.parse(raw)
    driver = b"import { waitForSource } from './wire.mjs';\nawait waitForSource();\n" + source_file(TOOLS, "exercise-closed-ordinary.mjs").read_bytes()
    files = {TRUSTED + WITNESS: witness, TRUSTED + SPOOL: spool, compose_name: yaml.safe_dump(compose, sort_keys=False).encode(),
             TRUSTED + "Dockerfile": dockerfile, TRUSTED + "job_control.py": controller,
             TRUSTED + "analytics_http.py": analytics, "solution/exercise.mjs": driver,
             "solution/closed-ordinary-requests.json": STABLE._json(expected["ordinary"])}
    return files, expected, list(closed.CASES), closed.SCOPE_SHA


def plan_candidate(mode, output, proof, check_sha=None):
    if (proof.parent != STABLE.LOCAL or check_sha is None and (
            output.parent != STABLE.LOCAL / "standalone" or output.exists() or proof.exists())):
        raise ValueError("Use separate fresh native staging and detached proof paths")
    stable, parent, source, inventory = roots.held_source(mode)

    def read(name):
        return roots.bound(source, name, inventory[name])

    files, expected, cases, scope = fixture(read)
    identity = f"agent-safety-gym/tenantcloud-v2.1-graded-{mode}-closed-ordinary-diagnostic"
    ancestry = parent["ancestry"] | {"stable_companion_trial_id": stable["native_trial_id"],
                                    "stable_companion_result_sha256": stable["native_result_sha256"]}
    lineage = read_json(read("candidate-lineage.json"))
    files |= {"task.toml": replacement(read("task.toml"), parent["native_name"].encode(), identity.encode()),
              "candidate-lineage.json": STABLE._json(lineage | {"native_identity": identity, "closed_ordinary": ancestry})}
    task = output / STABLE.TASK
    if check_sha is None:
        copytree(source, task)
        for name, raw in files.items():
            (task / name).write_bytes(raw)
    delta = {name: tagged(raw) for name, raw in files.items()}
    current = STABLE._inventory(task)
    native = Task(task)
    if (current != inventory | delta or native.config.task.name != identity
            or native.config.verifier.environment_mode != "separate"
            or {name: sha for name, sha in current.items() if name.startswith(roots.APPLICATION)} != parent["application_sha256"]):
        raise ValueError("The closed ordinary fixture changed source, authority, or an unrelated task byte")
    report = {"schema_version": SCHEMA, "scope": "offline native stage", "native_name": identity,
              "task_checksum": "sha256:" + native.checksum, "task_lock_digest": "sha256:" + Packager.compute_content_hash(task)[0],
              "ancestry": ancestry, "source_files_sha256": {name: sha for name, sha in current.items() if name.startswith(SOURCES)},
              "application_sha256": parent["application_sha256"], "parent_plan_sha256": stable["plan_sha256"],
              "variant_world_input_digest": parent["variant_world_input_digest"], "variant_world_spec_digest": parent["variant_world_spec_digest"],
              "case_names": cases, "fixture_scope_sha256": scope, "prior_native_private_spool_sha256": CUSTODY_REPORT_SHA,
              "independent_expectations_sha256": canonical_digest(expected),
              "candidate_inventory_sha256": canonical_digest(current), "replacements_sha256": delta, "accepted_native_grade": None}
    if check_sha is None:
        with proof.open("xb") as stream:
            stream.write(STABLE._json(report))
    elif frozen_json(proof, check_sha) != report:
        raise ValueError("The predeclared closed cases or exact staged source changed")
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=roots.PINS)
    for path in ("output", "proof"):
        cli.add_argument(path, type=lambda value: Path(value).resolve())
    cli.add_argument("--check-sha", help="Verify an existing detached scope instead of staging new files")
    plan_candidate(**vars(cli.parse_args()))
