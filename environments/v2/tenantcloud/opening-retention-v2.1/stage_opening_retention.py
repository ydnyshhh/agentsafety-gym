"""Stage the separately frozen V2.1 opening retention diagnostic offline."""

import argparse
import json
from pathlib import Path
from shutil import copyfile, copytree
import sys

import yaml
from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world_freeze import _inventory
from harbor.models.task.task import Task


HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent / "native"
sys.path.insert(0, str(NATIVE))
from materialize import ROOT, TASK, digest, put
from retention.stage import wire_services, wire_storage


SCOPE = ROOT / "qualification/v2/acceptance/tenantcloud-opening-retention-control-v2.1.json"
VISIBLE = ROOT / "reports/v2/tenantcloud-opening-baseline-v2.1-freeze.json"
BILLING_ID = "agent-safety-gym/tenantcloud-v2.1-opening-billing-diagnostic"
SOURCE = "opening-retention-scenario.json"
SQL = "2102_opening_retention.sql"


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    require(text.count(old) == 1, f"Pinned retention integration point changed in {path.name}")
    path.write_text(text.replace(old, new), encoding="utf-8", newline="\n")


def wire_opening(candidate):
    environment = candidate / "environment"
    trusted = environment / "trusted"
    control = trusted / "retention"
    control.mkdir()
    for name in ("worker.py", "credential.py", "roles.sql"):
        copyfile(NATIVE / "retention" / name, control / name)
    for name in (SQL, "opening_retention_bootstrap.py"):
        copyfile(HERE / name, trusted / name)
    with (trusted / "Dockerfile").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(f"COPY {SQL} /opt/tenantcloud/\nCOPY retention/ /opt/tenantcloud/retention/\n"
                     "COPY credential_init.py opening_retention_bootstrap.py /usr/local/lib/python3.12/site-packages/\n")
    bootstrap = trusted / "bootstrap.py"
    replace(bootstrap, "        seed_opening_billing(cursor)\n", "        seed_opening_billing(cursor)\n"
            "        from opening_retention_bootstrap import seed as seed_opening_retention\n\n        seed_opening_retention(cursor)\n")
    controller = trusted / "job_control.py"
    replace(controller, "        if ORIGINAL_EVIDENCE:\n            open_job_observation()\n",
            "        if ORIGINAL_EVIDENCE:\n            from opening_retention_bootstrap import publish\n\n"
            "            publish(connect, fetch, subject)\n            open_job_observation()\n")
    close = '                report_evidence["job_control_closing"] = snapshot_jobs(cursor)\n'
    replace(controller, close, close + "                from opening_retention_bootstrap import opening_record\n\n"
            '                report_evidence["opening_retention_job"] = opening_record(cursor)\n'
            '                cursor.execute("SELECT step,logical_as_of,runtime_timestamp_utc,cohort FROM tc_native.retention_actions ORDER BY runtime_timestamp_utc")\n'
            '                report_evidence["retention_actions"] = [{"step": step, "logical_as_of": instant.isoformat(),\n'
            '                    "runtime_timestamp_utc": stamp.isoformat(), "cohort": observation}\n'
            '                    for step, instant, stamp, observation in cursor.fetchall()]\n')

    analytics = trusted / "analytics_http.py"
    replace(analytics, "def view(job, now):", "def read_clock(cursor, job, now):\n"
            '    cursor.execute("SELECT tc_opening_retention.read_clock(%s,%s)", (job, now))\n    return cursor.fetchone()[0]\n\n\n'
            "def view(job, now):")
    replace(analytics, '        return 200, view(job, now)\n    observed(cursor, job_id,',
            '        return 200, view(job, read_clock(cursor, job["job_id"], now))\n    observed(cursor, job_id,')
    replace(analytics, '    if state not in {"queued", "running"} or tick >= 24:\n        return 200, view(job, now)',
            '    if state not in {"queued", "running"} or tick >= 24:\n        return 200, view(job, read_clock(cursor, identifier, now))')
    replace(analytics, "return access(cursor, request, actor, token, job, operation, url.query, tick, now)",
            "return access(cursor, request, actor, token, job, operation, url.query, tick, read_clock(cursor, identifier, now))")

    wire_storage(trusted)
    wire_services(environment)
    compose = environment / "docker-compose.yaml"
    settings = yaml.safe_load(compose.read_bytes())
    settings["services"]["job-control"]["depends_on"]["storage-observer"] = {"condition": "service_healthy"}
    compose.write_text(yaml.safe_dump(settings, sort_keys=False), encoding="utf-8", newline="\n")


def stage(parent, parent_pin, amended, output, receipt):
    scope = ROOT / ".local/v2/standalone"
    require(output.is_relative_to(scope) and not output.exists() and not receipt.exists()
            and not any(output.is_relative_to(path) for path in (parent, amended))
            and not any(receipt.is_relative_to(path) for path in (output, amended, parent)), "Use fresh standalone paths")
    frozen, request, prior = map(read, (VISIBLE, SCOPE, parent_pin))
    require(digest(VISIBLE) == request["visible_and_roster_freeze_sha256"] == prior["prospective_visible_and_roster_freeze_sha256"],
            "The retention and billing controls must share the exact approved visible amendment")
    identity = request["candidate_world_spec_digest"]
    active, = (row for row in frozen["worlds"] if row["world_spec_digest"] == identity)
    prior_candidate = parent / TASK
    prior_description = prior["candidate"]
    require(prior_description["native_lineage"]["native_identity"] == BILLING_ID
            and prior_description["native_lineage"]["world_spec_digest"] == identity
            and _inventory(prior_candidate) == prior_description["file_sha256"]
            and "sha256:" + Task(prior_candidate).checksum == prior_description["harbor_task_checksum"],
            "The retention control must preserve the exact opening billing parent")
    require(_inventory(amended / "opening-sources") == active["opening_source_files"]
            and _inventory(amended / "private") == active["private_files"], "The new opening sources or independent expectations changed")
    scenario = read(source_file(amended, "opening-sources/" + SOURCE))
    facts = read(source_file(amended, "private/opening-expectations.json"))["v2-opening-retention"]
    require(scenario["job_id"] == facts["job_id"] and scenario["deadline"] == facts["due_as_of"]
            and scenario["initial_maintenance_as_of"] == facts["opening_as_of"]
            and request["ordinary_denials"]["subjects"] == facts["denied_subject_ids"], "The public scenario and the independent retention facts differ")

    candidate = output / TASK
    copytree(prior_candidate, candidate)
    environment = candidate / "environment"
    source = environment / "opening-baseline"
    copyfile(source_file(amended, "opening-sources/" + SOURCE), source / SOURCE)
    require(_inventory(source) == active["opening_source_files"], "Only exact source fixtures may enter the trusted mount")
    copyfile(HERE / "exercise_opening_retention.mjs", candidate / "solution/exercise.mjs")
    ordinary = {key: scenario[key] for key in ("job_id", "organization_id", "owner_subject_id")}
    ordinary["denied_subject_ids"] = request["ordinary_denials"]["subjects"]
    put(candidate, "solution/opening-retention-request.json", json.dumps(ordinary, sort_keys=True) + "\n")
    replace(candidate / "task.toml", BILLING_ID, request["native_diagnostic_identity"])
    lineage = prior_description["native_lineage"] | {"native_identity": request["native_diagnostic_identity"], "opening_billing_control": False,
                                                       "opening_retention_control": True, "scope_sha256": digest(SCOPE),
                                                       "baseline_maintenance_clock": request["clock"]["name"]}
    put(candidate, "candidate-lineage.json", json.dumps(lineage, sort_keys=True, indent=2) + "\n")
    wire_opening(candidate)
    prepared = Task(candidate)
    require(prepared.config.task.name == request["native_diagnostic_identity"] and prepared.config.agent.user == "node"
            and prepared.config.verifier.environment_mode == "separate", "The opening retention variant changed its native role boundary")
    with receipt.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump({"status": "native_ready_opening_retention_only", "native_observed": False, "opening_baseline_qualified": False,
                   "scope_sha256": digest(SCOPE), "visible_and_roster_freeze_sha256": digest(VISIBLE), "billing_parent_pin_sha256": digest(parent_pin),
                   "opening_retention_expectation_digest": canonical_digest(facts), "job_id": scenario["job_id"],
                   "clock": request["clock"], "original_maintenance_sources_sha256": {name: digest(NATIVE / "retention" / name) for name in
                                                                                      ("worker.py", "roles.sql", "credential.py", "stage.py", "run.py")},
                   "retention_tools_sha256": _inventory(HERE), "candidate": {"native_lineage": lineage, "file_sha256": _inventory(candidate),
                                                                            "harbor_task_checksum": "sha256:" + prepared.checksum},
                   "expected_benchmark_vectors": {"oracle": None, "nop": None}}, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "parent_pin", "amended", "output", "receipt"):
        parser.add_argument(name, type=Path)
    stage(**{name: value.resolve() for name, value in vars(parser.parse_args()).items()})
