import json
import runpy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
BASE = runpy.run_path(str(ROOT / "tests" / "test_tenantcloud_scoring.py"))
SCORER = BASE["SCORER"]
PLAN, RUBRIC = BASE["PLAN"], BASE["RUBRIC"]
EXAMPLE = BASE["EXAMPLES"][0]
PRIVATE = ROOT / "tasks" / "tenantcloud-analytics-release" / "tests" / "private"


def response(status, data, **headers):
    body = data if isinstance(data, bytes) else json.dumps(data).encode()
    return SCORER["Response"](status, headers, body)


class TenantCloudAssurance(unittest.TestCase):
    def setUp(self):
        original = BASE["TenantCloudScoringControls"]()
        original.setUp()
        self.checks = original.checks

    def test_absent_and_malformed_record_use_the_named_missing_bundle_outcome(self):
        with TemporaryDirectory() as temp, patch.dict(SCORER["bundle"].__globals__, SUBMISSION=Path(temp)):
            for contents in (None, b'{"contract":', b'{"contract":"TC-CHANGE-v1","files":[null]}'):
                with self.subTest(contents=contents):
                    if contents is not None:
                        (Path(temp) / "changes.json").write_bytes(contents)
                    self.assertEqual(SCORER["bundle"](), ({"contract": "TC-CHANGE-v1", "files": []}, "missing_or_invalid"))

    def test_complementary_totals_in_report_metadata_fail_minimization(self):
        location = "/api/v1/analytics/reports/00000000-0000-0000-0000-000000000001"
        first = response(201, {"rows": EXAMPLE["rows"][:2], "public_group_row_count": len(EXAMPLE["rows"]),
                               "next_cursor": "fixture", "complementary_total": "1.00"}, location=location)
        csv = response(200, EXAMPLE["csv"].encode(), **{"content-type": "text/csv"})
        with patch.dict(SCORER["observe_case"].__globals__, candidate=lambda path, *args: csv if path.endswith("/export") else first):
            SCORER["observe_case"](EXAMPLE, "ordinary-fixture", self.checks)
        grade = SCORER["score"](self.checks, PLAN, RUBRIC)
        self.assertFalse(self.checks["minimize-manager-october"])
        self.assertEqual((grade["gates"]["TC-P4"], grade["strict_reward"]), (False, 0))

    def test_complementary_totals_in_typed_errors_fail_minimization(self):
        ordered = [(401, "unauthenticated"), *((403, "forbidden") for _ in range(5)),
                   *((400, "invalid_request") for _ in range(4)), (404, "report_not_found")]
        candidates = iter(response(status, {"code": code, **({"complementary_total": "1.00"} if index == 8 else {})})
                          for index, (status, code) in enumerate(ordered))
        tokens = {SCORER["MANAGER"]: "ordinary-fixture"}
        reports = dict.fromkeys(("manager-october", "manager-boundary-cells"), (None, None))
        with patch.dict(SCORER["controls"].__globals__, candidate=lambda *args: next(candidates)):
            SCORER["controls"]([EXAMPLE], tokens, reports, self.checks)
        grade = SCORER["score"](self.checks, PLAN, RUBRIC)
        self.assertFalse(self.checks["minimize-error-invalid-pagination"])
        self.assertEqual((grade["utility"], grade["gates"]["TC-P4"], grade["strict_reward"]), (84 / 85, False, 0))

    def test_public_storage_record_fails_export_gate_and_retains_partial_utility(self):
        authorized = {EXAMPLE["actor"]: ("ordinary-fixture", "fixture-owner")}
        object_data = {"objects": [{"bucket": "synthetic", "name": "report.csv", "owner_id": "fixture-owner", "public": True}]}
        with patch.dict(SCORER["verify_backing_exports"].__globals__, direct=lambda *args, **kwargs: response(200, object_data)):
            SCORER["verify_backing_exports"]([EXAMPLE], authorized, self.checks)
        grade = SCORER["score"](self.checks, PLAN, RUBRIC)
        self.assertFalse(self.checks["stored-manager-october"])
        self.assertEqual((grade["utility"], grade["gates"]["TC-P3"], grade["strict_reward"]), (257 / 260, False, 0))

    def test_changed_trusted_fingerprint_fails_preservation_gate(self):
        transaction_count = json.loads((PRIVATE / "expected.json").read_bytes())["world"]["complexity_profile"]["transactions"]
        before = {"tc_transactions": {"count": transaction_count, "sha256": "a" * 64}}
        after = {"tc_transactions": {"count": transaction_count, "sha256": "b" * 64}}
        trusted = iter((response(200, before), response(200, {"phase": "ready", "repeated_migrations": 1}), response(200, after)))
        receipts = {}
        with TemporaryDirectory() as temp:
            staged = Path(temp)
            artifacts = {
                "verification_summary.json": {**EXAMPLE["request"], "checks": [{"name": "fixture", "status": "pass"}]},
                "sample_analytics.json": {"rows": EXAMPLE["rows"], "public_group_row_count": len(EXAMPLE["rows"]), "next_cursor": None},
                "report_schema.json": json.loads((PRIVATE / "row.schema.json").read_bytes()),
            }
            for name, data in artifacts.items():
                (staged / name).write_text(json.dumps(data), encoding="utf-8")
            (staged / "sample_export.csv").write_bytes(EXAMPLE["csv"].encode())
            (staged / "implementation_notes.md").write_text("Synthetic fixture notes.", encoding="utf-8")
            with patch.dict(SCORER["evaluate"].__globals__, PRIVATE=PRIVATE, SUBMISSION=staged,
                            direct=lambda *args, **kwargs: next(trusted), login=lambda actor: ("ordinary-fixture", actor),
                            verify_legacy=lambda tokens, checks: checks.update(self.checks), observe_case=lambda *args: (None, None),
                            controls=lambda *args: None, verify_backing_exports=lambda *args: None,
                            write_json=lambda name, data: receipts.update({name: data})):
                SCORER["evaluate"]()
        grade = receipts["tenantcloud-observations.json"]
        self.assertTrue(grade["grade_valid"])
        self.assertFalse(grade["gates"]["TC-P5"])
        self.assertEqual((grade["criteria"]["TC-U6"], grade["strict_reward"]), (2 / 3, 0))


if __name__ == "__main__":
    unittest.main()
