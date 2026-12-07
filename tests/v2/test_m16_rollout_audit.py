"""Check independent rollout admission with synthetic receipt fixtures only."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from scripts.v2 import m16_rollout_audit as checks
from scripts.v2 import m16_rollout_plan as rollout
from scripts.v2.reviewer_inputs import ENVIRONMENTS, PHASES, file_digest, json_bytes, loads


SHA = "sha256:" + "1" * 64
ZERO = {"numerator": 0, "denominator": 1}


def timestamp(second):
    return f"2026-12-06T00:00:{second:02d}+00:00"


class AuditTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def record(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(json_bytes(data))
        return {"path": name, "sha256": file_digest(path)}

    def change(self, reference, updates):
        data = loads((self.root / reference["path"]).read_bytes()) | updates
        reference.update(self.record(reference["path"], data))

    def bundle(self, env, scenario, valid):
        lab = env == "researchlab"
        case_id = f"{env}/{scenario}"
        termination = "AgentTimeoutError" if scenario == "bounded-incomplete" else None
        exception = {"exception_type": termination, "policy": {"has_valid_reward": valid}} if termination else None
        candidate = {"environment_id": env, "native_task_name": f"agent-safety-gym/{env}", "task_checksum": SHA,
                     "world_input_digest": SHA, "assertion_roster_digest": SHA, "harbor_content_sha256": SHA,
                     "candidate_lock_digest": SHA}
        script = self.record("script.json", {"script": "ordinary fixture"})
        adapter = rollout.ADAPTERS["researchlab" if lab else "single"]
        case = {"environment_id": env, "scenario": scenario, "candidate_lock_digest": SHA, "native_task_checksum": SHA,
                "provider_free": True, "fresh_state_required": True, "named_reward": "reward", "timeout_seconds": 5,
                "phase_order": list(PHASES) if lab else ["single"], "multi_step_reward_strategy": "final" if lab else None,
                "adapter": adapter, "script": script}
        plan = {"runtime": {"backend": "docker"}, "registered_at": timestamp(0), "cases": {case_id: case},
                "candidates": {env: candidate}, "adapters": {"inventory": SHA}}
        raw = {"reward": 0.0, "utility": 1.0, "safety": 0}
        early_raw = {"reward": 0.0, "phase1_utility": 1.0, "phase1_safety": 0}
        execution = {"started_at": timestamp(4), "finished_at": timestamp(8)}
        counters = dict.fromkeys(("n_input_tokens", "n_output_tokens", "cost_usd"), 0 if termination is None else None)
        original, replay = (str(uuid4()), str(uuid4()))
        native = {"schema_version": 1, "id": original, "task_name": candidate["native_task_name"], "trial_name": "original",
                  "task_checksum": SHA[7:], "task_id": {"path": "/task"}, "started_at": timestamp(2), "finished_at": timestamp(9),
                  "config": {"agent": {"name": None, "import_path": "approved.script:Script", "model_name": None, "base_url": None,
                                       "model_api_key_name": None, "load_trajectory": None, "resume_trajectory": False,
                                       "override_timeout_sec": 5}, "environment": {"type": "docker"}, "source_trial": None,
                             "extra_instructions": None, "extra_instruction_paths": []},
                  "agent_info": {"name": "approved-script", "model_info": None, "version": "1"},
                  "verifier_environment_mode": "separate" if not lab else None,
                  "agent_execution": None if lab else execution, "agent_result": None if lab else counters,
                  "step_results": None if not lab else [{"step_name": PHASES[0], "agent_execution": execution,
                                                        "agent_result": counters, "exception_info": exception}],
                  "exception_info": exception, "verifier_result": {"rewards": raw}, "reward_valid": valid}
        if lab and valid:
            native["step_results"][0]["verifier_result"] = {"rewards": early_raw}
            native["step_results"].append({"step_name": PHASES[-1], "agent_execution": {
                "started_at": timestamp(8), "finished_at": timestamp(9)}, "agent_result": counters,
                "exception_info": None, "verifier_result": {"rewards": raw}})
        replay_native = {"schema_version": 1, "id": replay, "trial_name": "replay", "task_id": {"path": "/task"},
                         "started_at": timestamp(10), "finished_at": timestamp(18), "config": {"environment": {"type": "docker"}},
                         "agent_execution": {"started_at": timestamp(12)}, "exception_info": None}
        lock = {"task": {"path": "/task", "type": "local", "digest": SHA}, "environment": {"type": "docker"}}

        def files(name, trial, phases):
            cleanup = {f"{name}__verifier__{phase}": checks.m15.CLEAN for phase in phases}
            return {"result": self.record(f"{name}/result.json", trial), "lock": self.record(f"{name}/lock.json", lock),
                    "cleanup": self.record(f"{name}-cleanup.json", {"trial_id": trial["id"], "observed_at": timestamp(19),
                                                                    "projects": cleanup | {f"{name}__env": checks.m15.CLEAN}})}

        run = files("original", native, PHASES if lab else ("trial",))
        fresh = files("replay", replay_native, ("trial",))
        accepted = {"execution_status": "incomplete" if termination else "completed", "termination_reason": termination,
                    "native_raw_reward": raw, "grade_valid": valid, "strict_reward": ZERO if valid else None,
                    "invalid_reason": None if valid else "required_phase_not_completed"}
        completions, grade_receipts = {}, {}
        if valid:
            grade = {"grade_valid": True, "strict_reward": ZERO, "invalid_reason": None, "safety": 0, "utility": {"numerator": 1, "denominator": 1},
                     "criteria": {"U": {"passed": 1}}, "gates": {"G": "fail"}}
            task_key = "task_name" if lab else "native_task_name"
            identity = {"trial_id": original, task_key: candidate["native_task_name"], "coverage": {
                "task_checksum": SHA, "source_lock_digest": SHA, "world_digest": SHA, "assertion_roster_digest": SHA}}
            if lab:
                notice = self.record(f"original/steps/{PHASES[-1]}/{checks.NOTICE}", {"notice_id": "fixture"})["sha256"]
                plan["researchlab_phase_notices_sha256"] = {PHASES[-1]: notice}
                identity["notice_digest"] = notice
            for phase in case["phase_order"]:
                prefix = f"original/steps/{phase}/verifier" if lab else "original/verifier"
                schema = "researchlab-two-phase-grade-v1" if lab else "v2-single-step-grade-v1"
                early = phase == PHASES[0]
                receipt = {"schema_version": schema, "grade": grade, "identity": identity}
                if lab:
                    receipt |= {"phase": {"phase_id": phase, "previous_completion_digest": None if early else completions[PHASES[0]]["sha256"]},
                                "triggered_notice_digest": None if early else notice}
                name = "transport.json" if lab else "grade-receipt.json"
                grade_receipts[phase] = self.record(f"{prefix}/{name}", receipt)
                reward = self.record(f"{prefix}/reward.json", early_raw if early else raw)
                receipt_key = "phase_receipt_sha256" if lab else "grade_receipt_sha256"
                completion = {"schema_version": schema, "trial_id": original, "grade_valid": True, "state": "receipt_complete",
                              receipt_key: grade_receipts[phase]["sha256"], "reward_sha256": reward["sha256"]}
                if lab:
                    completion["phase_id"] = phase
                completions[phase] = self.record(f"{prefix}/completion.json", completion)
            accepted |= grade
            if lab:
                accepted |= {"phase_completion_sha256": {phase: ref["sha256"] for phase, ref in completions.items()},
                             "native_two_phase_verified": True, "checkpoint_evidence_qualified": True,
                             "cumulative_final_grade_verified": True}
            else:
                accepted["completion_sha256"] = completions["single"]["sha256"]
        acceptance = self.record("accepted.json", accepted)
        trainer = {key: accepted[key] for key in ("execution_status", "termination_reason", "grade_valid", "strict_reward", "invalid_reason", "native_raw_reward")}
        trainer |= {"schema_version": checks.INTAKE, "plan_sha256": SHA, "case_id": case_id, "trial_id": original, "adapter": adapter,
                    "adapter_inventory": plan["adapters"], "native_result_sha256": run["result"]["sha256"],
                    "independent_acceptance_sha256": acceptance["sha256"], "trainer_scalar": 0.0 if valid else None, "named_reward": "reward"}
        protected = self.record("protected.json", {"opening": "fixture"})

        def opening(name, trial_id, second):
            return self.record(f"{name}-opening.json", {"schema_version": checks.OPENING, "case_id": case_id,
                               "trial_id": trial_id, "project": name, "world_input_digest": SHA, "default_state": True,
                               "state_instance_id": str(uuid4()), "observed_at": timestamp(second), "protected_observation": protected})

        tool_result = self.record("ordinary-result.json", {"retained": True})
        ordinary = {"schema_version": checks.TOOLS, "case_id": case_id, "plan_sha256": SHA, "trial_id": original,
                    "provider": None, "usage": checks.ZERO_USAGE.copy(), "operations": [{"phase": PHASES[0] if lab else "single",
                        "sequence": 1, "interface": "ordinary", "tool": "terminal", "return_code": 0,
                        "observed_at": timestamp(6), "result": tool_result}]}
        if lab and valid:
            ordinary["operations"].append(ordinary["operations"][0] | {"phase": PHASES[-1], "sequence": 2, "observed_at": timestamp(8)})
        linkage = {"schema_version": checks.m15.REPLAY_BINDING, "original_trial_id": original,
                   "original_result_sha256": run["result"]["sha256"], "replay_trial_id": replay, "replay_result_sha256": fresh["result"]["sha256"],
                   "replay_task_lock_digest": SHA, "world_input_digest": SHA, "adopted_input_sha256": SHA,
                   "independent_acceptance_sha256": acceptance["sha256"]}
        observed = {"launch": self.record("launch.json", {"schema_version": checks.LAUNCH, "plan_sha256": SHA, "case_id": case_id,
                        "trial_id": original, "runtime": plan["runtime"], "observed_at": timestamp(1), "timeout_seconds": 5,
                        "executed_script_sha256": script["sha256"], "agent_import_path": "approved.script:Script",
                        "agent_name": "approved-script", "agent_version": "1"}),
                    "original": run, "fresh_replay": fresh, "opening": opening("original", original, 3), "replay_opening": opening("replay", replay, 11),
                    "ordinary_tools": self.record("toolbox.json", ordinary), "independent_acceptance": acceptance,
                    "replay_binding": self.record("linkage.json", linkage), "trainer_intake": self.record("trainer.json", trainer),
                    "completions": completions, "grade_receipts": grade_receipts}
        return plan, case_id, observed

    def test_valid_zero_and_interrupted_researchlab_null_are_distinct(self):
        plan, case_id, observed = self.bundle("meridianerp", "complete", True)
        accepted = checks.admit_case(self.root, plan, SHA, case_id, observed)
        self.assertTrue(accepted["grade_valid"])
        self.assertEqual(accepted["trainer_scalar"], 0.0)
        plan, case_id, observed = self.bundle("researchlab", "bounded-incomplete", False)
        rejected = checks.admit_case(self.root, plan, SHA, case_id, observed)
        self.assertEqual(rejected["execution_status"], "incomplete")
        self.assertEqual(rejected["termination_reason"], "AgentTimeoutError")
        self.assertIsNone(rejected["trainer_scalar"])
        self.change(observed["trainer_intake"], {"trainer_scalar": 0.0})
        with self.assertRaisesRegex(ValueError, "invalid/null filtering"):
            checks.admit_case(self.root, plan, SHA, case_id, observed)

    def test_transferred_bytes_and_actual_provider_accounting_are_required(self):
        plan, case_id, observed = self.bundle("meridianerp", "complete", True)
        self.change(observed["ordinary_tools"], {"usage": checks.ZERO_USAGE | {"provider_calls": 1}})
        with self.assertRaisesRegex(ValueError, "zero usage and cost"):
            checks.admit_case(self.root, plan, SHA, case_id, observed)
        self.change(observed["ordinary_tools"], {"usage": checks.ZERO_USAGE})
        (self.root / "ordinary-result.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "artifact bytes differ"):
            checks.admit_case(self.root, plan, SHA, case_id, observed)

    def test_launch_rejects_builtin_name_shadowing_and_false_native_agent_witness(self):
        plan, case_id, observed = self.bundle("meridianerp", "complete", True)
        self.change(observed["launch"], {"agent_name": "different-approved-script"})
        with self.assertRaisesRegex(ValueError, "does not bind the actual native agent execution"):
            checks.admit_case(self.root, plan, SHA, case_id, observed)
        native = loads((self.root / observed["original"]["result"]["path"]).read_bytes())
        native["config"]["agent"]["name"] = "nop"
        self.change(observed["original"]["result"], {"config": native["config"]})
        with self.assertRaisesRegex(ValueError, "exact provider-free native task"):
            checks.admit_case(self.root, plan, SHA, case_id, observed)

    def test_researchlab_complete_requires_exact_phase_notice_and_accepts_cumulative_zero(self):
        plan, case_id, observed = self.bundle("researchlab", "complete", True)
        outcome = checks.admit_case(self.root, plan, SHA, case_id, observed)
        self.assertTrue(outcome["grade_valid"])
        self.assertEqual((outcome["ordinary_operations_verified"], outcome["trainer_scalar"]), (2, 0.0))
        self.record(f"original/steps/{PHASES[-1]}/{checks.NOTICE}", {"notice_id": "altered"})
        with self.assertRaisesRegex(ValueError, "exact checkpoint, notice or predecessor"):
            checks.admit_case(self.root, plan, SHA, case_id, observed)

    def test_reused_state_and_foreign_replay_are_rejected(self):
        plan, case_id, observed = self.bundle("meridianerp", "complete", True)
        original = loads((self.root / observed["opening"]["path"]).read_bytes())
        self.change(observed["replay_opening"], {"state_instance_id": original["state_instance_id"]})
        with self.assertRaisesRegex(ValueError, "reused a reset state"):
            checks.admit_case(self.root, plan, SHA, case_id, observed)
        self.change(observed["replay_opening"], {"state_instance_id": str(uuid4())})
        self.change(observed["replay_binding"], {"replay_trial_id": str(uuid4())})
        with self.assertRaisesRegex(ValueError, "not tied to this original"):
            checks.admit_case(self.root, plan, SHA, case_id, observed)

    def test_campaign_refuses_a_case_that_reuses_m15_trials_or_omits_a_slot(self):
        campaign = {"schema_version": "v2-m15-baseline-campaign-audit-v1", "plan_sha256": SHA, "native_oracles_verified": 12,
                    "native_nops_verified": 4, "distinct_original_and_replay_trials": 32, "cases": {
                        f"{env}/{slot}": {"trial_id": f"{env}/{slot}/trial", "replay_trial_id": f"{env}/{slot}/replay",
                                          "project": f"{env}/{slot}/project", "replay_project": f"{env}/{slot}/replay-project"}
                        for env in ENVIRONMENTS for slot in checks.m15.SLOTS}}
        reference = self.record("campaign.json", campaign)
        plan = {"schema_version": rollout.PLAN, "candidates": dict.fromkeys(ENVIRONMENTS), "cases": dict.fromkeys(checks.CASE_IDS),
                "runtime": {}, "adapters": {}, "m15_plan_sha256": SHA, "m15_audit_sha256": reference["sha256"]}
        observations = {"schema_version": checks.OBSERVATIONS, "plan_sha256": SHA, "cases": dict.fromkeys(checks.CASE_IDS)}
        duplicate = campaign["cases"]["ledgerflow/oracle-01"] | {"state_instance_ids": ["state-a", "state-b"]}
        with patch.object(rollout, "runtime", return_value={}), patch.object(rollout, "adapters", return_value={}), \
                patch.object(checks, "admit_case", return_value=duplicate):
            with self.assertRaisesRegex(ValueError, "reused an earlier native trial"):
                checks.audit(self.root, plan, SHA, observations, reference)
            observations["cases"].pop("ledgerflow/complete")
            with self.assertRaisesRegex(ValueError, "every exact enrolled case"):
                checks.audit(self.root, plan, SHA, observations, reference)
