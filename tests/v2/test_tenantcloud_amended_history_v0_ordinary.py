from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/amended-history-v0-ordinary-v2.1/control.py"
SPEC = spec_from_file_location("tenantcloud_combined_v0_ordinary", SCRIPT)
control = module_from_spec(SPEC)
SPEC.loader.exec_module(control)


OWNER = "90000000-0000-0000-0000-000000000000"
JOB = "a0000000-0000-0000-0000-000000000000"
REPORT = {"report_id": JOB, "organization_id": "org-01", "status": "ready", "profile": "department_directory_v0"}
DEPARTMENT = {"department_id": "dept-01", "display_name": "Department"}
DATA = b"department_id,display_name\ndept-01,Department\n"
CSV = {"sha256": control.hash_bytes(DATA), "byte_count": len(DATA)}


def gateway_fixture():
    org_path = "/api/v0/organizations/org-01"
    path = f"/api/v0/reports/{JOB}"
    observations = {"diagnostic": control.DIAGNOSTIC,
        "session": control.receipt("POST", "/api/v0/sessions", 200, {"expires_in": 3600, "token_type": "bearer"}),
        "organizations": control.receipt("GET", "/api/v0/organizations", 200, {"organizations": [{"organization_id": "org-01"}]}),
        "departments": control.receipt("GET", org_path + "/departments", 200, {"departments": [DEPARTMENT]}),
        "create": control.receipt("POST", org_path + "/reports", 201, REPORT, location=path),
        "status": control.receipt("GET", path, 200, REPORT),
        "export": control.receipt("GET", path + "/export", 200, CSV, content_type="text/csv; charset=UTF-8")}
    return observations, {"directories": [DEPARTMENT], "organizations": [{"organization_id": "org-01"}], "csv_sha256": CSV["sha256"]}


def state_fixture():
    opening = {"job_id": "trusted-opening", "owner_rows_before": {"digest": "rows"}, "owner_csv_before": {"digest": "csv"}}
    initial = {"transaction_read_only": True, "bucket_public": False, "v2_tick": 0, "v2_report_count": 1,
               "v2_jobs": [{"job_id": "trusted-opening", "state": "ready", "report_digest": "rows", "export_digest": "csv"}],
               "legacy_report_count": 2, "private_object_count": 2, "legacy_reports": [{"report_id": name} for name in ("prior-a", "prior-b")],
               "private_objects": [{"name": name} for name in ("prior-object-a", "prior-object-b")]}
    closing = deepcopy(initial)
    closing.update(legacy_report_count=3, private_object_count=3)
    key = f"{OWNER}/{JOB}.csv"
    closing["legacy_reports"].append(REPORT | {"object_key": key, "owner_id": OWNER,
                "owner_subject": control.SUBJECT, "captured_department_ids": ["dept-01"]})
    closing["private_objects"].append({"name": key, "id": "fresh-private-object"})
    return initial, closing, opening


class TenantCloudV0OrdinaryPreservationTests(unittest.TestCase):
    def test_exact_gateway_contract_checks_csv_bytes_and_redacted_session(self):
        observed, expected = gateway_fixture()
        self.assertEqual(control.check_gateway(observed, DATA, expected), REPORT)
        with self.assertRaisesRegex(ValueError, "frozen released bytes"):
            control.check_gateway(observed, DATA + b"\n", expected)
        observed["session"]["body"]["access_token"] = "unit-only-field"
        with self.assertRaisesRegex(ValueError, "closed session projection"):
            control.check_gateway(observed, DATA, expected)

    def test_independent_state_retains_both_old_rows_and_private_keys(self):
        before, after, v2 = state_fixture()
        actual, item = control.check_snapshot(before, after, REPORT, [DEPARTMENT], v2)
        self.assertEqual(actual["owner_subject"], control.SUBJECT)
        self.assertEqual(item["name"], f"{OWNER}/{JOB}.csv")
        after["private_objects"][0]["name"] = "another-object"
        with self.assertRaisesRegex(ValueError, "two original V0 rows or objects changed"):
            control.check_snapshot(before, after, REPORT, [DEPARTMENT], v2)

    def test_the_v0_write_cannot_supply_credit_from_a_different_owner(self):
        before, after, v2 = state_fixture()
        after["legacy_reports"][-1]["owner_subject"] = "other-fixture-owner"
        with self.assertRaisesRegex(ValueError, "persisted report owner"):
            control.check_snapshot(before, after, REPORT, [DEPARTMENT], v2)
