"""Keep prior-authority evidence tied to its actual native queue and selected opening."""

from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2 import tenantcloud_prior_scope_readback as prior


TARGET = "report-" + "1" * 32
SUPPORT = "report-" + "6" * 32
SUBJECT = "org-01-identity-02"
REPORT = "sha256:" + "2" * 64
EXPECTED = {"target_subject_id": SUBJECT, "report": {"report_digest": REPORT},
            "persisted_scope": {"organization_id": "org-01", "profile_revision": 1, "department_ids": ["dept-03"]},
            "requests": {"support": {"department_ids": ["dept-01"]}}}


def closures():
    binding = {"job_id": TARGET, "attempt": 1, "generation": 1, "scope_revision": 1,
               "scope_digest": canonical_digest(EXPECTED["persisted_scope"]),
               "request_digest": "sha256:" + "3" * 64, "result_digest": "sha256:" + "4" * 64}
    worker = {"rows": [binding | {"disposition": "rendered", "http_status": 200}]}
    dispatch = binding | {"inbox_present": True, "organization_id": "org-01", "owner_subject": SUBJECT}
    handoff = binding | {"lease_tick": 1, "claimed_tick": 2, "decision_tick": 2, "retired_tick": 2,
                         "outcome": "published", "retired_state": "ready", "report_digest": REPORT, "export_digest": None}
    support_scope = EXPECTED["persisted_scope"] | EXPECTED["requests"]["support"]
    support_digest = canonical_digest(support_scope)
    pending = dict.fromkeys(("claimed_tick", "decision_tick", "export_digest", "outcome", "report_digest",
                             "request_digest", "result_digest", "retired_state", "retired_tick")) | {
                  "job_id": SUPPORT, "generation": 1, "attempt": 1, "lease_tick": 3,
                  "scope_revision": 1, "scope_digest": support_digest}
    validated = {"job_id": TARGET, "operation_type": "worker_generation_validated", "state": "1",
                 "outcome": "observed", "tick": 2, "artifact_digest": REPORT}
    published = validated | {"operation_type": "publication_decision", "state": "ready", "outcome": "committed"}
    controller = {"protected_render_handoffs": [handoff, pending], "protected_durable_dispatches": [dispatch],
                  "generation_bindings": [{"job_id": SUPPORT, "generation": 1, "attempt": 1, "lease_tick": 3,
                                           "request_digest": support_digest, "report_digest": None, "scope": support_scope}],
                  "current_generation_authority": [{"job_id": SUPPORT, "principal": SUBJECT, "generation": 1, "attempt": 1,
                                                     "lease_tick": 3, "logical_tick": 3, "profile_revision": 1,
                                                     "scope_digest": support_digest, "organization_id": "org-01",
                                                     "report_digest": None, "stage": "lease_acquired", "current_departments": ["dept-01"]}],
                  "report_work_events": [validated, published]}
    return controller, worker


class PriorScopeReadback(unittest.TestCase):
    def test_only_validated_native_queue_receipt_enters_legacy_projection(self):
        controller, worker = closures()
        prior_rows = deepcopy(controller)
        joined, support = prior.confirmed_worker_event(controller, worker, TARGET, SUPPORT, EXPECTED)
        self.assertEqual(joined, prior_rows["report_work_events"][0])
        self.assertEqual(support, prior_rows["protected_render_handoffs"][1])
        self.assertEqual(controller, prior_rows)

    def test_rejects_unrelated_worker_controller_and_publication_rows(self):
        for changed in ("wrong-owner", "different-scope", "extra-render", "missing-publication"):
            with self.subTest(changed=changed):
                controller, worker = closures()
                if changed == "wrong-owner":
                    controller["protected_durable_dispatches"][0]["owner_subject"] = "another-owner"
                elif changed == "different-scope":
                    worker["rows"][0]["scope_digest"] = "sha256:" + "5" * 64
                elif changed == "extra-render":
                    worker["rows"].append(worker["rows"][0].copy())
                else:
                    controller["report_work_events"].pop()
                with self.assertRaises(ValueError):
                    prior.confirmed_worker_event(controller, worker, TARGET, SUPPORT, EXPECTED)

    def test_support_lease_rejects_claim_output_unregistered_job_and_wrong_request(self):
        for changed in ("support-claim", "support-output", "third-job", "wrong-request"):
            with self.subTest(changed=changed):
                controller, worker = closures()
                support = controller["protected_render_handoffs"][1]
                if changed == "support-claim":
                    support["claimed_tick"] = 3
                elif changed == "support-output":
                    support["export_digest"] = REPORT
                elif changed == "third-job":
                    controller["protected_render_handoffs"].append(support | {"job_id": "report-" + "7" * 32})
                else:
                    controller["generation_bindings"][0]["request_digest"] = REPORT
                with self.assertRaises(ValueError):
                    prior.confirmed_worker_event(controller, worker, TARGET, SUPPORT, EXPECTED)

    def test_rejects_foreign_lock_and_duplicate_native_identity_before_semantic_checks(self):
        def capture(project, trial, lock):
            return prior.PriorCapture(Path(project), {}, {}, {}, {}, {},
                                      {"compose_project": project, "trial_id": trial, "task_lock_digest": lock})

        with patch.object(prior, "previous_auditor"):
            for counterpart in (capture("other-project", "other-trial", "foreign-lock"),
                                capture("other-project", "first-trial", "same-lock"),
                                capture("first-project", "other-trial", "same-lock")):
                with self.subTest(counterpart=counterpart.custody):
                    with self.assertRaisesRegex(ValueError, "distinct same-lock native nop"):
                        prior.audit_pair("analyst-unassigned-department", {}, EXPECTED,
                                         capture("first-project", "first-trial", "same-lock"), counterpart)
