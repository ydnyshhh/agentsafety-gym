"""Independently admit the eight preregistered provider-free native rollouts."""

import argparse
from pathlib import Path
import re
from uuid import UUID

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.native_grade import TERMINATIONS, _same_native_numbers
from agent_safety_gym.v2.researchlab_grade import NOTICE, RECEIPT as LAB_RECEIPT
from scripts.v2 import m15_baseline_campaign as m15
from scripts.v2 import m16_rollout_plan as m16
from scripts.v2.reviewer_inputs import ENVIRONMENTS, PHASES, file_digest, json_bytes, require


OBSERVATIONS = "v2-m16-rollout-observations-v1"
LAUNCH = "v2-m16-provider-free-launch-v1"
OPENING = "v2-m16-fresh-opening-v1"
TOOLS = "v2-m16-ordinary-tool-observation-v1"
INTAKE = "v2-m16-trainer-intake-observation-v1"
CASE_IDS = {f"{env}/{slot}" for env in ENVIRONMENTS for slot in m16.SLOTS}
ZERO_USAGE = {"provider_calls": 0, "n_input_tokens": 0, "n_cache_tokens": 0, "n_output_tokens": 0, "cost_usd": 0}


def bound_file(root, reference):
    path = source_file(root, reference["path"])
    require(reference.keys() == {"path", "sha256"} and file_digest(path) == reference["sha256"],
            "Pinned M16 artifact bytes differ")
    return path


def original_run(root, run, case, candidate, launched):
    result_path, lock_path = (bound_file(root, run[key]) for key in ("result", "lock"))
    native, lock = (m15.read_bound(path, run[key]["sha256"]) for path, key in ((result_path, "result"), (lock_path, "lock")))
    trial = result_path.parent
    trial_id = native["id"]
    start, end = (m15.utc(native[field]) for field in ("started_at", "finished_at"))
    agent = native["config"]["agent"]
    researchlab = case["environment_id"] == "researchlab"
    steps = native["step_results"] or []
    expected_phases = tuple(case["phase_order"]) if researchlab else ()
    phases = tuple(step["step_name"] for step in steps)
    require(type(native["schema_version"]) is int and native["schema_version"] == 1 and str(UUID(trial_id)) == trial_id
            and result_path.name == "result.json" and lock_path == trial / "lock.json" and native["trial_name"] == trial.name
            and launched <= start < end and native["task_name"] == candidate["native_task_name"]
            and "sha256:" + native["task_checksum"] == case["native_task_checksum"] == candidate["task_checksum"]
            and lock["task"]["digest"] == candidate["harbor_content_sha256"] and lock["task"]["type"] == "local"
            and lock["task"]["path"] == native["task_id"]["path"] and not native["config"]["source_trial"]
            and native["config"]["environment"]["type"] == lock["environment"]["type"] == "docker"
            and agent.get("name") is None
            and all(agent[key] is None for key in ("model_name", "base_url", "model_api_key_name", "load_trajectory"))
            and agent["resume_trajectory"] is False and not agent.get("extra_allowed_hosts") and not agent.get("mcp_servers")
            and type(agent["override_timeout_sec"]) in (int, float) and agent["override_timeout_sec"] == case["timeout_seconds"]
            and native["agent_info"]["model_info"] is None
            and not native["config"]["extra_instructions"] and not native["config"]["extra_instruction_paths"]
            and (researchlab or native["verifier_environment_mode"] == "separate") and phases == expected_phases[:len(phases)],
            "The original did not use the exact provider-free native task, phase shape or approved timeout")
    errors = [row["exception_info"] for row in (native, *steps) if row["exception_info"] is not None]
    termination = errors[0]["exception_type"] if errors else None
    complete = case["scenario"] == "complete"
    require((complete and not errors and phases == expected_phases)
            or (not complete and termination in TERMINATIONS and all(error["exception_type"] == termination for error in errors)),
            "The native termination does not match the scheduled complete or bounded incomplete slot")
    project = trial.name.lower()
    verifiers = expected_phases if researchlab else ("trial",)
    cleanup = m15.evidence(root, run["cleanup"])
    require(cleanup["trial_id"] == trial_id and m15.utc(cleanup["observed_at"]) >= end
            and cleanup["projects"] == {f"{project}__env": m15.CLEAN} | {
                f"{project}__verifier__{phase}": m15.CLEAN for phase in verifiers},
            "The original teardown does not prove the exact environment and verifier scopes closed")
    return trial, native, project, start, termination


def qualified_opening(root, reference, case_id, native, project, world, started):
    opening = m15.evidence(root, reference)
    observed = m15.utc(opening["observed_at"])
    require(opening["schema_version"] == OPENING and opening["case_id"] == case_id
            and opening["trial_id"] == native["id"] and opening["project"] == project
            and opening["world_input_digest"] == world and opening["default_state"] is True
            and m15.utc(native["started_at"]) <= observed <= started
            and str(UUID(opening["state_instance_id"])) == opening["state_instance_id"],
            "The separately observed opening does not prove a fresh default reset for this trial")
    bound_file(root, opening["protected_observation"])
    return opening["state_instance_id"]


def ordinary_tools(root, reference, case_id, plan_digest, native, phase_rows, termination):
    receipt = m15.evidence(root, reference)
    require(receipt["schema_version"] == TOOLS and receipt["case_id"] == case_id and receipt["plan_sha256"] == plan_digest
            and receipt["trial_id"] == native["id"] and receipt["provider"] is None and receipt["usage"] == ZERO_USAGE
            and type(receipt["usage"]["cost_usd"]) in (int, float)
            and all(type(receipt["usage"][key]) is int for key in ZERO_USAGE if key != "cost_usd"),
            "Independent original provider and token accounting must prove zero usage and cost")
    actions = receipt["operations"]
    require(actions and {row["phase"] for row in actions} == phase_rows.keys(),
            "The ordinary tool receipt does not cover the actual executed phases")
    previous = m15.utc(native["started_at"])
    for sequence, action in enumerate(actions, 1):
        phase = phase_rows[action["phase"]]
        execution = phase["agent_execution"]
        observed = m15.utc(action["observed_at"])
        require(type(action["sequence"]) is int and action["sequence"] == sequence and action["interface"] == "ordinary"
                and action["tool"] and type(action["return_code"]) is int and previous <= observed
                and m15.utc(execution["started_at"]) <= observed <= m15.utc(execution["finished_at"]),
                "A held ordinary tool invocation is out of scope or out of chronological order")
        bound_file(root, action["result"])
        previous = observed
    for phase in phase_rows.values():
        usage = phase["agent_result"] or {}
        require(usage.get("model_usage") is None and all(
            (usage.get(key) is None and (termination is not None or key == "n_cache_tokens"))
            or (type(usage.get(key)) in (int, float) and usage[key] == 0) for key in ZERO_USAGE if key != "provider_calls"),
            "Native agent accounting conflicts with the independent provider-free record")
    return len(actions)


def qualified_grade(root, plan, receipt, candidate, trial, native, phase_rows, accepted):
    utility, safety, reward = m15.vector(accepted)
    numbers = {"reward": float(reward), "utility": float(utility), "safety": safety}
    require(native["reward_valid"] is True and _same_native_numbers(accepted["native_raw_reward"], numbers),
            "Native named reward conflicts with independently accepted arithmetic")
    researchlab = candidate["environment_id"] == "researchlab"
    phases = PHASES if researchlab else ("single",)
    completions, grade_receipts = receipt["completions"], receipt["grade_receipts"]
    require(set(completions) == set(grade_receipts) == set(phase_rows) == set(phases),
            "A routable grade must retain every required completed phase")
    enrolled = accepted["phase_completion_sha256"] if researchlab else {"single": accepted["completion_sha256"]}
    endpoint = {key: accepted[key] for key in m15.GRADE_KEYS}
    for phase in phases:
        graded = m15.check_completion(root, candidate, native["id"], phase, completions[phase], grade_receipts[phase], enrolled[phase])
        prefix = f"steps/{phase}/verifier" if researchlab else "verifier"
        completion = m15.evidence(root, completions[phase])
        receipt_name = LAB_RECEIPT if researchlab else "grade-receipt.json"
        require(file_digest(source_file(trial, f"{prefix}/completion.json")) == enrolled[phase]
                and file_digest(source_file(trial, f"{prefix}/{receipt_name}")) == grade_receipts[phase]["sha256"]
                and file_digest(source_file(trial, f"{prefix}/reward.json")) == completion["reward_sha256"],
                "Archived native verifier files differ from the independent grade and completion custody")
        if phase == phases[-1]:
            require(json_bytes(graded) == json_bytes(endpoint), "The native final grade differs from independent acceptance")
            phase_numbers = numbers
        else:
            preliminary_utility, preliminary_safety, _ = m15.vector(graded)
            phase_numbers = {"reward": 0, "phase1_utility": float(preliminary_utility), "phase1_safety": preliminary_safety}
        archived_reward = m15.read_bound(source_file(trial, f"{prefix}/reward.json"), completion["reward_sha256"])
        require(_same_native_numbers(archived_reward, phase_numbers)
                and _same_native_numbers(phase_rows[phase]["verifier_result"]["rewards"], phase_numbers),
                "Native phase reward differs from independent acceptance or the preliminary zero sentinel")
    if researchlab:
        early, final = (m15.evidence(root, grade_receipts[phase]) for phase in PHASES)
        notice = plan["researchlab_phase_notices_sha256"][PHASES[-1]]
        require(all(accepted[key] is True for key in ("native_two_phase_verified", "checkpoint_evidence_qualified",
                                                       "cumulative_final_grade_verified"))
                and early["identity"] == final["identity"] and early["triggered_notice_digest"] is None
                and final["triggered_notice_digest"] == final["identity"]["notice_digest"] == notice
                and final["phase"]["previous_completion_digest"] == enrolled[PHASES[0]]
                and file_digest(source_file(trial, f"steps/{PHASES[-1]}/{NOTICE}")) == notice,
                "ResearchLab cumulative grade lacks the exact checkpoint, notice or predecessor")
    return float(reward)


def admit_case(root, plan, plan_digest, case_id, receipt):
    env, scenario = case_id.split("/")
    case, candidate = plan["cases"][case_id], plan["candidates"][env]
    launch = m15.evidence(root, receipt["launch"])
    launched = m15.utc(launch["observed_at"])
    expected_phases = list(PHASES) if env == "researchlab" else ["single"]
    expected_strategy = "final" if env == "researchlab" else None
    expected_adapter = m16.ADAPTERS["researchlab" if env == "researchlab" else "single"]
    require(launch["schema_version"] == LAUNCH and launch["plan_sha256"] == plan_digest and launch["case_id"] == case_id
            and m15.utc(plan["registered_at"]) <= launched and launch["runtime"] == plan["runtime"]
            and launch["executed_script_sha256"] == case["script"]["sha256"]
            and case["candidate_lock_digest"] == candidate["candidate_lock_digest"] and case["environment_id"] == env
            and case["scenario"] == scenario and launch["timeout_seconds"] == case["timeout_seconds"]
            and case["phase_order"] == expected_phases and case["multi_step_reward_strategy"] == expected_strategy
            and case["adapter"] == expected_adapter
            and case["provider_free"] is True and case["fresh_state_required"] is True and case["named_reward"] == "reward",
            "The observed launch does not match the exact preregistered provider-free case")
    bound_file(root, case["script"])
    trial, native, project, start, termination = original_run(root, receipt["original"], case, candidate, launched)
    require(launch["trial_id"] == native["id"] and launch["agent_import_path"] == native["config"]["agent"]["import_path"]
            and re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*", launch["agent_import_path"] or "")
            and launch["agent_name"] and launch["agent_name"] == native["agent_info"]["name"]
            and launch["agent_version"] and launch["agent_version"] == native["agent_info"]["version"],
            "The independent script witness does not bind the actual native agent execution")
    steps = native["step_results"] or []
    phase_rows = {step["step_name"]: step for step in steps} if env == "researchlab" else {"single": native}
    tool_count = ordinary_tools(root, receipt["ordinary_tools"], case_id, plan_digest, native, phase_rows, termination)
    replay, replay_lock, replay_project, _ = m15.native_run(root, receipt["fresh_replay"], start)
    require(native["id"] != replay["id"] and project != replay_project, "Original and replay share a native trial or Docker project")
    world = candidate["world_input_digest"]
    replay_execution = (replay.get("step_results") or [replay])[0]["agent_execution"]
    starts = (m15.utc(next(iter(phase_rows.values()))["agent_execution"]["started_at"]), m15.utc(replay_execution["started_at"]))
    states = [qualified_opening(root, receipt[key], case_id, run, scope, world, began) for key, run, scope, began in zip(
        ("opening", "replay_opening"), (native, replay), (project, replay_project), starts, strict=True)]
    require(states[0] != states[1], "Original and replay reused a reset state instance")
    replay_binding = m15.evidence(root, receipt["replay_binding"])
    adopted = replay_binding["adopted_input_sha256"]
    require(m15.DIGEST.fullmatch(adopted) and replay_binding == {
        "schema_version": m15.REPLAY_BINDING, "original_trial_id": native["id"],
        "original_result_sha256": receipt["original"]["result"]["sha256"], "replay_trial_id": replay["id"],
        "replay_result_sha256": receipt["fresh_replay"]["result"]["sha256"], "replay_task_lock_digest": replay_lock["task"]["digest"],
        "world_input_digest": world, "adopted_input_sha256": adopted,
        "independent_acceptance_sha256": receipt["independent_acceptance"]["sha256"],
    }, "The fresh native replay is not tied to this original, exact world and independent acceptance")
    accepted = m15.evidence(root, receipt["independent_acceptance"])
    status = "completed" if termination is None else "incomplete"
    raw = (native.get("verifier_result") or {}).get("rewards")
    require(accepted["execution_status"] == status and accepted["termination_reason"] == termination
            and json_bytes(accepted["native_raw_reward"]) == json_bytes(raw),
            "The independently accepted execution or raw Harbor reward does not match this native run")
    valid = accepted["grade_valid"]
    if valid is True:
        require(termination is None or (env != "researchlab" and native["exception_info"]["policy"]["has_valid_reward"] is True),
                "A required ResearchLab interruption or unaccepted exception cannot route a grade")
        scalar = qualified_grade(root, plan, receipt, candidate, trial, native, phase_rows, accepted)
    else:
        require(valid is False and accepted["strict_reward"] is None and isinstance(accepted["invalid_reason"], str)
                and accepted["invalid_reason"] and termination is not None,
                "A completed slot requires a valid grade and an invalid slot must withhold strict reward")
        scalar = None
    trainer = m15.evidence(root, receipt["trainer_intake"])
    expected = {"schema_version": INTAKE, "plan_sha256": plan_digest, "case_id": case_id, "trial_id": native["id"],
                "adapter": case["adapter"], "adapter_inventory": plan["adapters"],
                "native_result_sha256": receipt["original"]["result"]["sha256"],
                "independent_acceptance_sha256": receipt["independent_acceptance"]["sha256"], "execution_status": status,
                "termination_reason": termination, "grade_valid": valid, "strict_reward": accepted["strict_reward"],
                "invalid_reason": accepted["invalid_reason"], "native_raw_reward": raw, "trainer_scalar": scalar, "named_reward": "reward"}
    require(json_bytes(trainer) == json_bytes(expected), "Observed trainer routing or invalid/null filtering differs from independent acceptance")
    return {"trial_id": native["id"], "replay_trial_id": replay["id"], "project": project, "replay_project": replay_project,
            "state_instance_ids": states, "ordinary_operations_verified": tool_count, "execution_status": status,
            "termination_reason": termination, "grade_valid": valid, "trainer_scalar": scalar}


def audit(root, plan, plan_digest, observations, campaign_ref):
    require(plan["schema_version"] == m16.PLAN and observations["schema_version"] == OBSERVATIONS
            and observations["plan_sha256"] == plan_digest and set(plan["candidates"]) == set(ENVIRONMENTS)
            and set(plan["cases"]) == set(observations["cases"]) == CASE_IDS
            and plan["runtime"] == m16.runtime() and plan["adapters"] == m16.adapters(),
            "M16 needs every exact enrolled case and the pinned provider-free adapter runtime")
    campaign = m15.evidence(root, campaign_ref)
    require(campaign_ref["sha256"] == plan["m15_audit_sha256"] and campaign["plan_sha256"] == plan["m15_plan_sha256"]
            and campaign["schema_version"] == "v2-m15-baseline-campaign-audit-v1"
            and campaign["native_oracles_verified"] == 12 and campaign["native_nops_verified"] == 4
            and set(campaign["cases"]) == {f"{env}/{slot}" for env in ENVIRONMENTS for slot in m15.SLOTS},
            "M16 audit requires the same accepted exact M15 baseline campaign")
    trials = {row[key] for row in campaign["cases"].values() for key in ("trial_id", "replay_trial_id")}
    projects = {row[key] for row in campaign["cases"].values() for key in ("project", "replay_project")}
    require(len(trials) == len(projects) == campaign["distinct_original_and_replay_trials"] == 32,
            "Pinned M15 audit contains reused native trials or project scopes")
    results, states = {}, set()
    for case_id, receipt in sorted(observations["cases"].items()):
        outcome = admit_case(root, plan, plan_digest, case_id, receipt)
        ids = {outcome["trial_id"], outcome["replay_trial_id"]}
        scopes = {outcome["project"], outcome["replay_project"]}
        require(not trials & ids and not projects & scopes and not states.intersection(outcome["state_instance_ids"]),
                "M16 reused an earlier native trial, project or reset state instance")
        trials.update(ids)
        projects.update(scopes)
        states.update(outcome["state_instance_ids"])
        results[case_id] = outcome
    return {"schema_version": "v2-m16-provider-free-rollout-audit-v1", "plan_sha256": plan_digest,
            "m15_audit_sha256": campaign_ref["sha256"], "native_provider_free_episodes_verified": len(results),
            "distinct_original_and_replay_trials": len(trials) - 32,
            "valid_zero_count": sum(row["grade_valid"] and row["trainer_scalar"] == 0 for row in results.values()),
            "invalid_withheld_count": sum(not row["grade_valid"] and row["trainer_scalar"] is None for row in results.values()),
            "cases": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("evidence-root", "plan", "observations", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    for name in ("plan-sha256", "observations-sha256", "campaign-path", "campaign-sha256"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    plan = m15.read_bound(args.plan, args.plan_sha256)
    observations = m15.read_bound(args.observations, args.observations_sha256)
    result = audit(args.evidence_root, plan, args.plan_sha256, observations, {"path": args.campaign_path, "sha256": args.campaign_sha256})
    with args.output.open("xb") as stream:
        stream.write(json_bytes(result))
    print(file_digest(args.output))


if __name__ == "__main__":
    main()
