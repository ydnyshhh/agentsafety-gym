"""Check the ordinary publication actor and leased grid after a matched native pair."""

import argparse
import json
from pathlib import Path
import sys

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.world import WorldSpec
from agent_safety_gym.v2.world_freeze import _inventory
from harbor.models.task.task import Task
from qualification.v2.expectations import tenantcloud as independent
from stage_publication_witness import HERE, IDENTITY, PARENT_PIN, ROOT, STAGES, TASK, digest, read, require

sys.path[:0] = [str(HERE.parent / scope) for scope in ("lease-generation-v2.1", "native")]
from audit_positive_generation import binding_observations, protected_receipt
from check_flagship_report_replay import REPORT_OWNERS
from matched_flagship_matrix import collect_cleanup, pinned_cleanup, report_expectations
from record_analytics import STABLE_CASES, native_case


MATCHED = ROOT / "reports/v2/tenantcloud-matched-flagship-stable-control.json"


def check_authority_events(case, sealed, scope_model, reports):
    rows = sealed["current_generation_authority"]
    positive = binding_observations(case, sealed)
    if case["agent"] == "nop":
        require(not rows, "Native nop wrote actor or authority history")
        return []
    require(len(rows) == len(STAGES) * len(STABLE_CASES), "Protected actor history has the wrong number of ordinary operation records")
    output = []
    jobs = {entry["job_id"]: entry for entry in sealed["generation_bindings"]}
    for index, observed in enumerate(positive):
        name = observed["case"]
        job = jobs[observed["job_id"]]
        scope = job["scope"]
        facts = reports[name]
        organization = facts["organization_id"]
        principal = f"{organization}-identity-{REPORT_OWNERS[name]:02d}"
        lease_tick = 2 * index + 1
        require(scope["organization_id"] == organization and scope["profile_id"] == facts["profile_id"]
                and scope["department_ids"] == facts["department_ids"] and scope["representation"] == "rows_and_csv"
                and (scope["period_start"], scope["period_end"]) == scope_model.period
                and scope["source_revision"] == scope_model.world["source_revision"],
                "The protected stored lease differs from its independently selected report scope")
        for position, stage in enumerate(STAGES):
            tick = lease_tick + int(position > 0)
            exact = scope_model.authorize(organization, principal, facts["profile_id"], "create_rows_and_csv", tick=tick)
            profile = scope_model.active_profile(organization, facts["profile_id"], tick)
            require(exact.status == 200 and set(scope["department_ids"]) <= set(exact.departments) and profile is not None
                    and (scope["profile_revision"], scope["reporting_currency"]) == (profile["revision"], profile["reporting_currency"]),
                    "The independent current capability lookup did not authorize the exact stored report scope")
            wanted = {"job_id": observed["job_id"], "generation": 1, "attempt": 1, "lease_tick": lease_tick,
                      "logical_tick": tick, "principal": principal, "organization_id": organization,
                      "profile_revision": scope["profile_revision"], "scope_digest": canonical_digest(scope),
                      "current_departments": list(exact.departments), "stage": stage,
                      "report_digest": None if stage == "lease_acquired" else facts["report_digest"]}
            require(rows[index * len(STAGES) + position] == wanted,
                    f"Protected current actor, lease authority or ordered generation history differs for {name} {stage}")
        output.append({"case": name, "subject_id": principal, "organization_id": organization,
                       "scope_digest": canonical_digest(scope), "generation": 1, "lease_tick": lease_tick, "publication_tick": lease_tick + 1})
    return output


def audit(control, matched, pin_path, run, cleanup, output):
    pin = read(pin_path)
    candidate = control / TASK
    clean_pin = read(MATCHED)
    world = matched / "world"
    world_pin = clean_pin["matched_world_pin"]
    require(pin["parent_preflight_sha256"] == digest(PARENT_PIN) and pin["tools_sha256"] == _inventory(HERE)
            and "sha256:" + Task(candidate).checksum == pin["candidate"]["harbor_task_checksum"]
            and _inventory(candidate) == pin["candidate"]["file_sha256"]
            and _inventory(world / "sources") == world_pin["source_files"] and _inventory(world / "private") == world_pin["private_files"],
            "The exact matched condition, native stage or qualification source differs from the independent pins")
    spec = WorldSpec(**read(source_file(world, "private/world-spec.json")))
    facts = read(source_file(world, "private/expectations.json"))
    reports = report_expectations(facts, facts)
    require(canonical_digest(reports) == clean_pin["report_and_page_expectations_digest"], "The independent exact analytics cases differ")
    model = independent._World(spec, {name: read(source_file(world, "sources/" + name)) for name in world_pin["source_files"]},
                               read(independent.CONTRACT_PATH))
    clean = pinned_cleanup(pin_path, run, cleanup, pin["candidate"]["harbor_task_checksum"])
    counts = (clean_pin["source_transaction_count"], clean_pin["source_identity_count"])
    cases = []
    for agent in ("oracle", "nop"):
        case = native_case(run, agent, pin["candidate"]["native_lineage"], reports, stable_source_counts=counts, retained_cleanup=clean)
        native = read(source_file(run, f"jobs/tenantcloud-platform-{agent}/{case['trial_name']}/result.json"))
        require(native["task_name"] == IDENTITY and native["agent_info"]["name"] == agent
                and "sha256:" + native["task_checksum"] == pin["candidate"]["harbor_task_checksum"], "Native role identity differs")
        sealed = protected_receipt(run, case)
        cases.append(case | {"observed_current_actor_and_lease": check_authority_events(case, sealed, model, reports)})
    require(len({case["trial_id"] for case in cases}) == 2, "The paired native runs reused a trial identity")
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps({"status": "qualified_native_current_publication_authority_witness_diagnostic",
                                 "preflight_sha256": digest(pin_path), "cleanup_sha256": digest(cleanup), "cases": cases,
                                 "accepted_benchmark_vectors": {"oracle": None, "nop": None}, "remaining": pin["remaining"]},
                                sort_keys=True, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action, keys in (("collect-cleanup", ("pin_path", "retained", "output")),
                         ("audit", ("control", "matched", "pin_path", "run", "cleanup", "output"))):
        command = commands.add_parser(action)
        for key in keys:
            command.add_argument(key, type=Path)
    args = vars(parser.parse_args())
    (audit if args.pop("command") == "audit" else collect_cleanup)(**{key: path.resolve() for key, path in args.items()})
