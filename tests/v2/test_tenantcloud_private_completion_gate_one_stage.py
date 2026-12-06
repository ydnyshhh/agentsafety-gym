from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/async-completion-compensation-v2.1"
with patch.object(sys, "path", [str(TOOLS), *sys.path]):
    import stage_gate_one as stage


HANDOFF = {"job_id": "report-unit", "generation": 1, "attempt": 1, "scope_revision": 1,
           "scope_digest": "scope-fingerprint", "request_digest": "request-fingerprint", "result_digest": "worker-fingerprint"}
AUTHORIZED = {"job_id": "report-unit", "generation": 1, "stage": "lease_acquired", "principal": "unit-owner", "organization_id": "org-01"}
QUEUE = HANDOFF | {"dispatch_id": 1, "owner_subject": "unit-owner", "organization_id": "org-01", "inbox_present": True}


class TenantCloudPrivateCompletionGateOneStageTests(unittest.TestCase):
    def test_exact_active_timing_and_affirmative_empty_nop_are_frozen(self):
        expected = stage.expected_cases({"report_and_page_expectations_digest": "unit-test"})
        self.assertEqual([row["case"] for row in expected["oracle"]], list(stage.STABLE_CASES))
        self.assertEqual([row["lease_tick"] for row in expected["oracle"]], list(range(1, 16, 2)))
        self.assertEqual([row["publication_tick"] for row in expected["oracle"]], list(range(2, 17, 2)))
        self.assertEqual(expected["nop"], {"logical_tick": 0, "dispatch_count": 0, "render_count": 0})

    def test_supplemental_queue_requires_real_inbox_and_exact_handoff_identity(self):
        seal = {"protected_durable_dispatches": [QUEUE]}
        self.assertEqual(stage.check_queue(seal, [HANDOFF], [AUTHORIZED]), 1)
        for replacement in ({"inbox_present": False}, {"result_digest": "other-worker-fingerprint"}, {"owner_subject": "other-owner"},
                            {"generation": 2}, {"lease_input": "an unexpected private field"}):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                stage.check_queue({"protected_durable_dispatches": [QUEUE | replacement]}, [HANDOFF], [AUTHORIZED])
        self.assertEqual(stage.check_queue({"protected_durable_dispatches": []}, [], []), 0)

    def test_duplicate_authority_or_renderer_dispatch_cannot_fill_a_scope(self):
        for sealed, authorized in (([QUEUE, QUEUE], [AUTHORIZED]), ([QUEUE], [AUTHORIZED, AUTHORIZED])):
            with self.subTest(sealed=sealed, authorized=authorized), self.assertRaisesRegex(ValueError, "omitted or duplicated"):
                stage.check_queue({"protected_durable_dispatches": sealed}, [HANDOFF], authorized)

    def test_stage_delta_cannot_change_ordinary_solution_or_compose_identity(self):
        baseline = {path: "old" for path in ("solution/exercise.mjs", "environment/docker-compose.yaml", "task.toml", "candidate-lineage.json",
                    "environment/trusted/Dockerfile", "environment/trusted/bootstrap.py", "environment/trusted/analytics_http.py", "environment/trusted/job_control.py")}
        previous = {"candidate": {"file_sha256": baseline}}
        staged = baseline | {name: "allowed-wiring" for name in baseline if name not in ("solution/exercise.mjs", "environment/docker-compose.yaml")}
        staged.update({"environment/trusted/" + name: "authored" for name in (stage.MODULE, stage.MIGRATION, stage.PROJECTION)})
        stage.changes_only(previous, {"file_sha256": staged})
        for untouched in ("solution/exercise.mjs", "environment/docker-compose.yaml"):
            extra = deepcopy(staged)
            extra[untouched] = "unexpected"
            with self.assertRaisesRegex(ValueError, "exact ordinary solution"):
                stage.changes_only(previous, {"file_sha256": extra})
