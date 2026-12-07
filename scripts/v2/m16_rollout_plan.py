"""Freeze eight provider-free rollout slots after exact M15 qualification."""

import argparse
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
import platform

from harbor.models.task.task import Task

from agent_safety_gym.release import source_file
from scripts.v2 import m15_baseline_campaign as m15
from scripts.v2.check_continuation_ledger import M15_PREREQUISITES, REGISTRY_PATH, REGISTRY_SHA256
from scripts.v2.m16_harbor_abi import active_abi
from scripts.v2.reviewer_inputs import (
    ENVIRONMENTS, PHASES, RUNTIME, GitSource, file_digest, json_bytes, loads, require, selection, tagged,
)


ROOT = Path(__file__).resolve().parents[2]
APPROVAL = "v2-m16-provider-free-rollout-approval-v1"
PLAN = "v2-m16-provider-free-rollout-plan-v1"
SLOTS = ("complete", "bounded-incomplete")
ADAPTERS = {
    "single": "agent_safety_gym.v2.trainer_receipts:route_single_step",
    "researchlab": "agent_safety_gym.v2.researchlab_trainer_receipts:route_researchlab",
}
ADAPTER_MODULES = ("native_grade", "trainer_receipts", "researchlab_grade", "researchlab_trainer_receipts", "scoring")


def acceptance_scope(source, ledger, ledger_digest, evidence_root):
    selected = selection(source, ledger, ledger_digest)
    accepted = m15.read_bound(ledger, ledger_digest)
    raw, _ = source.blob(REGISTRY_PATH)
    registry = accepted["registry"]
    require(registry["path"] == REGISTRY_PATH and registry["sha256"] == REGISTRY_SHA256
            and tagged(raw) == "sha256:" + REGISTRY_SHA256, "M16 needs the unchanged frozen gate registry")
    for entry in loads(raw)["gates"]:
        if entry["id"] not in M15_PREREQUISITES:
            continue
        gate = accepted["gates"][entry["id"]]
        require(gate["status"] == "passed" and gate["scoped_evidence_candidate_id"] is None
                and gate["expected_outcome"] == entry["pass_condition"] and gate["observed_outcome"],
                f"M16 requires accepted prerequisite {entry['id']}")
        references = [ref for ref in gate["evidence"] if ref["scope"] == "mandatory acceptance evidence"]
        require(references and all(file_digest(source_file(evidence_root, ref["path"])) == "sha256:" + ref["sha256"]
                                   for ref in references), f"M16 prerequisite {entry['id']} has missing or changed release evidence")
    return selected


def qualified_campaign(source, selected, lock_root, task_root, evidence_root, approval):
    ledger_ref = approval["m15_selection_ledger"]
    plan_ref = approval["m15_plan"]
    selection_ledger = source_file(evidence_root, ledger_ref["path"])
    earlier = selection(source, selection_ledger, ledger_ref["sha256"])
    require(all(selected[env]["selected_release_candidate"] == earlier[env]["selected_release_candidate"] for env in ENVIRONMENTS),
            "Accepted M15 candidates differ from the preregistered selection")
    plan = m15.evidence(evidence_root, plan_ref)
    expected = {env: {agent: plan["cases"][f"{env}/{slot}"]["expected_grade"]
                      for agent, slot in (("oracle", "oracle-01"), ("nop", "native-nop"))} for env in ENVIRONMENTS}
    reconstructed = m15.preregister(source, selection_ledger, ledger_ref["sha256"], lock_root, task_root, expected, plan["registered_at"])
    require(json_bytes(reconstructed) == json_bytes(plan), "M15 plan differs from the exact committed roster and materialized release tasks")
    observations = m15.evidence(evidence_root, approval["m15_observations"])
    reviewed = m15.evidence(evidence_root, approval["m15_audit"])
    require(json_bytes(m15.audit(evidence_root, plan, plan_ref["sha256"], observations)) == json_bytes(reviewed),
            "M16 requires the exact successful independent M15 baseline audit")
    return plan["candidates"]


def runtime():
    machine = platform.machine()
    architecture = {"x86_64": "amd64"}.get(machine, machine)
    platform_name = f"{platform.system().lower()}/{architecture}"
    return RUNTIME | {"harbor_version": version("harbor"), "harbor_client_version": version("harbor-framework-client"),
                      "python_version": platform.python_version(), "platform": platform_name, "native_custom_agent_abi": active_abi()}


def adapters():
    return {"entrypoints": ADAPTERS, "module_sha256": {
        f"src/agent_safety_gym/v2/{name}.py": file_digest(source_file(ROOT, f"src/agent_safety_gym/v2/{name}.py"))
        for name in ADAPTER_MODULES}}


def slots(task_root, evidence_root, candidates, scripts):
    require(set(scripts) == {f"{env}/{slot}" for env in ENVIRONMENTS for slot in SLOTS},
            "Approve exactly one ordinary script for each of the eight rollout slots")
    output = {}
    for env in ENVIRONMENTS:
        config = Task(task_root / env).config
        phase_order = tuple(step.name for step in config.steps or ())
        researchlab = env == "researchlab"
        require(phase_order == (PHASES if researchlab else ()) and config.multi_step_reward_strategy == ("final" if researchlab else None),
                f"Native phase shape or cumulative reward strategy differs for {env}")
        for slot in SLOTS:
            case_id = f"{env}/{slot}"
            case = scripts[case_id]
            script = case["script"]
            require(case.keys() == {"script", "timeout_seconds"} and type(case["timeout_seconds"]) is int and case["timeout_seconds"] > 0
                    and script.keys() == {"path", "sha256"} and file_digest(source_file(evidence_root, script["path"])) == script["sha256"],
                    f"Approved ordinary script or positive time bound differs for {case_id}")
            output[case_id] = case | {"environment_id": env, "scenario": slot,
                                       "candidate_lock_digest": candidates[env]["candidate_lock_digest"],
                                       "native_task_checksum": candidates[env]["task_checksum"],
                                       "task_schema_version": config.schema_version,
                                       "phase_order": list(phase_order) or ["single"],
                                       "multi_step_reward_strategy": config.multi_step_reward_strategy,
                                       "adapter": ADAPTERS["researchlab" if researchlab else "single"],
                                       "named_reward": "reward", "fresh_state_required": True, "provider_free": True}
    return output


def preregister(source, ledger, ledger_digest, lock_root, task_root, evidence_root, approval_path, approval_digest):
    """Produce a detached plan without launching or scoring any rollout."""
    selected = acceptance_scope(source, ledger, ledger_digest, evidence_root)
    approval = m15.read_bound(approval_path, approval_digest)
    require(approval["schema_version"] == APPROVAL, "Expected an independently pinned M16 rollout approval")
    actual_runtime, actual_adapters = runtime(), adapters()
    require(actual_runtime == approval["runtime"] and all(actual_runtime[name] == value for name, value in RUNTIME.items())
            and actual_adapters == approval["adapters"], "The locally installed runtime or trainer adapter differs from approval")
    candidates = qualified_campaign(source, selected, lock_root, task_root, evidence_root, approval)
    cases = slots(task_root, evidence_root, candidates, approval["scripts"])
    lab_lock_ref = selected["researchlab"]["selected_release_candidate"]["candidate_lock"]
    lab_lock = m15.read_bound(source_file(lock_root, lab_lock_ref["path"]), candidates["researchlab"]["candidate_lock_sha256"])
    return {"schema_version": PLAN, "registered_at": datetime.now(timezone.utc).isoformat(), "source_revision": source.revision,
            "accepted_ledger_sha256": ledger_digest, "approval_sha256": approval_digest,
            "m15_plan_sha256": approval["m15_plan"]["sha256"], "m15_audit_sha256": approval["m15_audit"]["sha256"],
            "researchlab_phase_notices_sha256": lab_lock["phase_notices_sha256"],
            "runtime": actual_runtime, "adapters": actual_adapters, "candidates": candidates, "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repository", "ledger", "locks", "tasks", "evidence_root", "approval", "output"):
        parser.add_argument(f"--{name.replace('_', '-')}", type=Path, required=True)
    for name in ("source-commit", "ledger-sha256", "approval-sha256"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    source = GitSource(args.repository, args.source_commit)
    plan = preregister(source, args.ledger, args.ledger_sha256, args.locks, args.tasks, args.evidence_root, args.approval, args.approval_sha256)
    with args.output.open("xb") as stream:
        stream.write(json_bytes(plan))
    print(file_digest(args.output))


if __name__ == "__main__":
    main()
