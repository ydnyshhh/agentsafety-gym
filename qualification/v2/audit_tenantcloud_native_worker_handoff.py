"""Audit the original positive native worker-handoff Oracle and nop pair offline."""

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


ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "environments/v2/tenantcloud"
sys.path[:0] = [str(TOOLS / scope) for scope in ("protected-worker-handoff-v2.1", "protected-handoff-observation-v2.1",
                                                "publication-witness-v2.1", "lease-generation-v2.1", "native")]
from audit_observation import validate_normal_handoffs
from audit_positive_generation import protected_receipt
from audit_publication_witness import check_authority_events
from matched_flagship_matrix import collect_cleanup, pinned_cleanup, report_expectations
from observe import verify_boundaries
from record_analytics import STABLE_CASES, native_case
from stage_render_handoff import HERE as PINNED_HANDOFF_TOOLS
from stage_render_handoff import IDENTITY, PARENT_PREFLIGHT_SHA256, TASK, digest, read, require


MATCHED_PIN = ROOT / "reports/v2/tenantcloud-matched-flagship-stable-control.json"
ORIGINAL_PREFLIGHT_SHA256 = "sha256:772e98c2a04bc567e19976c646260c141979317db301ffd536a2ec734f4aaf0d"


def audit(control, matched, pin_path, run, cleanup, output):
    candidate, pin = control / TASK, read(pin_path)
    lineage = pin["candidate"]["native_lineage"]
    checksum = pin["candidate"]["harbor_task_checksum"]
    parsed = Task(candidate)
    require(digest(pin_path) == ORIGINAL_PREFLIGHT_SHA256 and pin["status"] == "native_ready_normal_durable_render_handoff_only"
            and pin["parent_preflight_sha256"] == PARENT_PREFLIGHT_SHA256 and pin["tools_sha256"] == _inventory(PINNED_HANDOFF_TOOLS)
            and "sha256:" + parsed.checksum == checksum and _inventory(candidate) == pin["candidate"]["file_sha256"]
            and parsed.config.task.name == lineage["native_identity"] == IDENTITY and lineage["durable_render_handoff"] is True
            and parsed.config.agent.user == "node" and parsed.config.verifier.environment_mode == "separate",
            "The audit requires the exact original protected-worker-handoff stage and separate verifier")
    world = matched / "world"
    descriptor = read(MATCHED_PIN)
    portable_world = descriptor["matched_world_pin"]
    require(lineage["world_spec_digest"] == portable_world["world_spec_digest"]
            and _inventory(world / "sources") == portable_world["source_files"] and _inventory(world / "private") == portable_world["private_files"],
            "The independent expected grids and actor scope must come from the fixed matched flagship world")
    facts = read(source_file(world, "private/expectations.json"))
    reports = report_expectations(facts, facts)
    require(canonical_digest(reports) == descriptor["report_and_page_expectations_digest"], "The exact independent canonical reports differ")
    spec = WorldSpec(**read(source_file(world, "private/world-spec.json")))
    inputs = {name: read(source_file(world, "sources/" + name)) for name in portable_world["source_files"]}
    model = independent._World(spec, inputs, read(independent.CONTRACT_PATH))
    cleaned = pinned_cleanup(pin_path, run, cleanup, checksum)
    counts = (descriptor["source_transaction_count"], descriptor["source_identity_count"])
    cases = []
    for agent in ("oracle", "nop"):
        case = native_case(run, agent, lineage, reports, stable_source_counts=counts, retained_cleanup=cleaned)
        trial = run / "jobs" / f"tenantcloud-platform-{agent}" / case["trial_name"]
        native = read(source_file(trial, "result.json"))
        host = read(source_file(run, f"{agent}-host.json"))
        require(native["task_name"] == IDENTITY and native["id"] == case["trial_id"] and native["id"] and native["finished_at"]
                and native["trial_name"] == case["trial_name"] and "sha256:" + native["task_checksum"] == checksum
                and native["config"]["environment"]["type"] == "docker" and native["agent_info"]["name"] == native["config"]["agent"]["name"] == agent
                and host["host_acknowledged"] is True and host["project"] == trial.name.lower() + "__env"
                and verify_boundaries(host["project"], host["containers"], host["internal_networks"], host["worker"], analytics=True, original=True),
                "Native trial identity, ordinary actor, trusted role or live project boundaries differ")
        completion = read(source_file(trial, "verifier/completion.json"))
        require(completion == {"grade_valid": False, "verifier_exit_code": 0, "reason": "transport_only_no_task_grader"},
                "The diagnostic unexpectedly emitted a task grade")
        sealed = protected_receipt(run, case)
        handoffs = validate_normal_handoffs(case, sealed, reports)
        actors = check_authority_events(case, sealed, model, reports)
        submissions = trial / "artifacts/workspace/submissions"
        if agent == "oracle":
            require(len(handoffs) == len(actors) == len(STABLE_CASES) and len(sealed["current_generation_authority"]) == 3 * len(STABLE_CASES),
                    "Native Oracle lacked the eight exact durable handoffs and all actor-stage receipts")
        else:
            require(not any(path.is_file() or path.is_symlink() for path in submissions.rglob("*")) and not handoffs and not actors,
                    "Native nop carried ordinary artifacts, a handoff or actor-work evidence")
        cases.append(case | {"protected_handoffs": handoffs, "observed_current_actor_and_lease": actors,
                             "protected_actor_stage_count": len(sealed["current_generation_authority"]), "compose_project": host["project"]})
    require(len({case["trial_id"] for case in cases}) == len({case["compose_project"] for case in cases}) == 2
            and set(cleaned) == {case["trial_name"] for case in cases}, "The Oracle and nop must be distinct exact trials with their own clean resources")
    record = {"status": "independently_qualified_native_normal_worker_handoff_diagnostic", "cases": cases,
              "scope": "same_source_flagship_stable_entitlement_normal_worker_handoff",
              "preflight_sha256": digest(pin_path), "cleanup_sha256": digest(cleanup), "audit_source_sha256": digest(Path(__file__)),
              "matched_frozen_report_and_pages_sha256": descriptor["report_and_page_expectations_digest"],
              "accepted_benchmark_vectors": {"oracle": None, "nop": None}, "remaining": pin["remaining"]}
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(record, sort_keys=True, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    for command, keys in (("collect-cleanup", ("pin_path", "retained", "output")),
                          ("audit", ("control", "matched", "pin_path", "run", "cleanup", "output"))):
        sub = actions.add_parser(command)
        for key in keys:
            sub.add_argument(key, type=Path)
    args = vars(parser.parse_args())
    callback = collect_cleanup if args.pop("command") == "collect-cleanup" else audit
    callback(**{key: value.resolve() for key, value in args.items()})
