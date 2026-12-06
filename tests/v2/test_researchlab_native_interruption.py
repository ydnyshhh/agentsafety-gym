from copy import deepcopy
import unittest

from qualification.v2.researchlab_native_interruption import EVENTS, PHASES, RAW_DIAGNOSTIC, STOP_TOKEN, verify_cancellation


class ResearchlabNativeInterruptionAuditTests(unittest.TestCase):
    def setUp(self):
        self.plan = {"task_checksum": "checksum", "task_lock_digest": "lock"}
        self.request = self.plan | {"trial_id": "trial", "trial_name": "native-name", "reason_token": STOP_TOKEN,
                                    "requested_at_utc": "2026-12-06T00:00:06Z"}
        self.hooks = [{"event": name, "trial_id": "trial", "phase_id": None if index == 0 else PHASES[0],
                       "observed_at_utc": f"2026-12-06T00:00:{second:02}Z"}
                      for index, (name, second) in enumerate(zip(EVENTS, (0, 1, 2, 3, 7, 8), strict=True))]
        self.observed = {
            "observed_at_utc": "2026-12-06T00:00:05Z", "trial_id": "trial",
            "phase_id": PHASES[0], "withheld_phase_id": PHASES[1], "notice_absent": True,
            "protected_absence": {"phase_two_seal_absent": True, "notice_activation_absent": True},
            "native_phase_two_directory_absent": True,
        }
        self.native = {
            "id": "trial", "trial_name": "native-name", "task_checksum": "checksum",
            "agent_info": {"name": "oracle", "model_info": None},
            "exception_info": {"exception_type": "CancelledError", "exception_message": STOP_TOKEN},
            "reward_valid": False, "verifier_result": None,
            "step_results": [{"step_name": PHASES[0], "exception_info": None, "verifier_result": {"rewards": RAW_DIAGNOSTIC},
                              "verifier": {"finished_at": "2026-12-06T00:00:04Z"}}],
        }

    def test_exact_native_cancellation_shape(self):
        self.assertIsNone(verify_cancellation(self.native, self.hooks, self.request, self.observed, self.plan))

    def test_rejects_nonfinal_scope_receipt_substitution(self):
        hooks = deepcopy(self.hooks)
        hooks[-1]["trial_id"] = "unrelated"
        with self.assertRaisesRegex(ValueError, "lifecycle"):
            verify_cancellation(self.native, hooks, self.request, self.observed, self.plan)

    def test_rejects_harbor_cancel_before_phase_one_receipt(self):
        native = deepcopy(self.native)
        native["step_results"][0]["verifier"]["finished_at"] = "2026-12-06T00:00:06Z"
        with self.assertRaisesRegex(ValueError, "preliminary native verifier"):
            verify_cancellation(native, self.hooks, self.request, self.observed, self.plan)

    def test_rejects_a_created_phase_two_despite_cancelled_result(self):
        native = deepcopy(self.native)
        native["step_results"].append({"step_name": PHASES[1]})
        with self.assertRaisesRegex(ValueError, "cancelled trial identity"):
            verify_cancellation(native, self.hooks, self.request, self.observed, self.plan)

    def test_rejects_a_plausible_final_numeric_reward(self):
        native = self.native | {"verifier_result": {"rewards": RAW_DIAGNOSTIC}}
        with self.assertRaisesRegex(ValueError, "cancelled trial identity"):
            verify_cancellation(native, self.hooks, self.request, self.observed, self.plan)

    def test_rejects_phase_two_activation_despite_native_step_absence(self):
        observed = deepcopy(self.observed)
        observed["protected_absence"]["notice_activation_absent"] = False
        with self.assertRaisesRegex(ValueError, "required phase-two absence"):
            verify_cancellation(self.native, self.hooks, self.request, observed, self.plan)


if __name__ == "__main__":
    unittest.main()
