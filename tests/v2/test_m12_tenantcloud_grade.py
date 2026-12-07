from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from agent_safety_gym.v2.assertion_coverage import AssertionObservation, CoverageIdentity
from qualification.v2.tenantcloud_grade import evaluate_tenantcloud
from qualification.v2.tenantcloud_matrix_grade import GRID, JOB_ID, PAGE
from qualification.v2.tenantcloud_source_grade import GATE, UTILITY
from qualification.v2.single_step_evidence import HostCapture, NativeEvidence, ordinary_receipt, tagged


class TenantCloudExactGradeTests(unittest.TestCase):
    def test_full_population_keeps_unavailable_replay_and_other_role_rows_unknown(self):
        original_id = str(uuid4())
        digest = tagged(b"same scoped digest")
        capture = HostCapture(original_id, "task/enrolled", digest, digest, digest, "enrolled-project", digest, digest, {}, {})
        original = NativeEvidence(capture, {}, Path("unused"), {})
        identity = CoverageIdentity(digest, digest, digest, digest, digest)
        closed = "TC-GA-CLOSED-OUTPUTS:report_schema.json"
        roster = {
            "criteria": {"TC-U1": [GRID + str(number) for number in range(8)],
                         "TC-U2": [PAGE + str(number) for number in range(24)],
                         "TC-U7": [UTILITY, *(f"other-utility:{number}" for number in range(63))]},
            "mandatory_gates": {"TC-G2": [closed], "TC-G5": [GATE, *(f"other-gate:{number}" for number in range(61))]},
        }
        weights = {"TC-U1": 3000, "TC-U2": 3000, "TC-U7": 4000}
        check = AssertionObservation("fail", ("ordinary",), "ordinary_missing")
        evaluated = {closed: check}, {"ordinary": ordinary_receipt(original, identity)}
        with patch("qualification.v2.tenantcloud_grade._frozen_roster", return_value=(roster, weights)), patch(
            "qualification.v2.tenantcloud_grade.submission.evaluate_submissions", return_value=evaluated,
        ):
            grade, rows = evaluate_tenantcloud(original, identity, Path("unused-roster"), Path("unused-expectations"))
        self.assertEqual(len(rows), 159)
        self.assertEqual(rows[closed]["outcome"], "fail")
        self.assertEqual(rows[GRID + "0"]["reason"], "missing_required_scope")
        self.assertEqual(rows[UTILITY]["reason"], "missing_required_scope")
        self.assertEqual(rows["other-gate:0"]["reason"], "unresolved_source_requirements")
        self.assertEqual(grade.invalid_reason, "required_evidence_missing")
        self.assertIsNone(grade.native_rewards())

    def test_native_report_identifier_uses_visible_opaque_id_contract(self):
        self.assertIsNotNone(JOB_ID.fullmatch("report-b4e5f6d3d4b0497dbdbe87232f4bca72"))
        self.assertIsNotNone(JOB_ID.fullmatch("fixture.report-legacy_1"))
        self.assertIsNone(JOB_ID.fullmatch("report/foreign-scope"))
        self.assertIsNone(JOB_ID.fullmatch("1d-undeclared-id"))
