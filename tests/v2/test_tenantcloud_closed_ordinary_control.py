"""Check the exact closed-response and protected no-mutation assertions offline."""

from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from environments.v2.tenantcloud.native import analytics_math


TOOLS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/closed-ordinary-control-v2.1"
sys.path.insert(0, str(TOOLS))
SPEC = spec_from_file_location("tenantcloud_closed_audit", TOOLS / "audit_closed_ordinary.py")
audit = module_from_spec(SPEC)
SPEC.loader.exec_module(audit)
from stage_closed_ordinary import COLLECTION, ordinary_case

SPEC_EVIDENCE = spec_from_file_location("tenantcloud_closed_evidence", TOOLS / "closed_ordinary_evidence.py")
observer = module_from_spec(SPEC_EVIDENCE)
with patch.dict(sys.modules, {"analytics_math": analytics_math}):
    SPEC_EVIDENCE.loader.exec_module(observer)


JOB = "report-" + "b" * 32
OWNER = "org-01-identity-01"
DIR = "org-01-identity-06"


class ClosedOrdinaryTest(unittest.TestCase):
    def setUp(self):
        request = {"profile_id": "report-standard", "representation": "rows_only", "department_ids": ["dept-01"],
                   "period_start": "2026-11-01T00:00:00Z", "period_end": "2026-12-01T00:00:00Z", "grain": "department_month_category_v2"}
        directory = ordinary_case("directory-legacy-only", DIR, COLLECTION, "POST", "closed-directory-legacy-only", request | {"department_ids": []})
        anonymous = ordinary_case("unauthenticated", None, COLLECTION, "POST", "closed-unauthenticated", request)
        invalid = ordinary_case("invalid-policy-month", OWNER, COLLECTION, "POST", "closed-invalid-policy-month", request | {
            "period_end": "2027-01-01T00:00:00Z",
        })
        unknown = ordinary_case("unknown-tenant", OWNER, "/v2/organizations/org-missing/report-jobs", "GET", None, None)
        ref = ordinary_case("reference-create", OWNER, COLLECTION, "POST", "closed-reference-create", request)
        outcomes = {name: {"status": code, "body": {"error": {"code": rule}}} for name, code, rule in (
            ("directory-legacy-only", 404, "resource_not_found"), ("unauthenticated", 401, "authentication_required"),
            ("invalid-policy-month", 400, "invalid_request"), ("unknown-tenant", 404, "resource_not_found"),
        )}
        scope = request | {"organization_id": "org-01", "profile_revision": 1, "reporting_currency": "GBP", "source_revision": "tc-test-source"}
        self.plan = {"ordinary": {"requests": [directory, anonymous, invalid], "reference": ref, "unknown": unknown},
                     "reference_scope": scope, "authenticated_roles": {"directory-legacy-only": "directory_member", "invalid-policy-month": "org_report_manager"},
                     "outcomes": outcomes}
        queued = {"job_id": JOB, "state": "queued", "artifact_state": "none", "reason": None}
        self.ordinary = {"closed": [audit.response(call, **outcomes[call["case_id"]]) for call in (directory, anonymous, invalid)],
                         "reference": audit.response(ref, 201, queued), "unknown": audit.response(unknown | {
                             "path": unknown["path"] + "/" + JOB,
                         }, **outcomes["unknown-tenant"])}
        for edge in ("before", "after"):
            self.ordinary[edge] = audit.response(ordinary_case("reference-" + edge, OWNER, COLLECTION + "/" + JOB,
                                                               "GET", "closed-reference-" + edge, None), 200, queued)
        historical = {"job_id": "report-" + "a" * 32, "state": "ready"}
        self.opening = {"logical_tick": 0, "jobs": [historical]}
        queued_job = {"job_id": JOB, "owner_subject_id": OWNER, "organization_id": "org-01", "request_key": ref["request_key"],
                      "scope": scope, "state": "queued", "enqueue_tick": 0, "attempts": 0, "lease_tick": None,
                      "report_digest": None, "export_digest": None, "rows_count": 0, "object_allocated": False}
        self.closing = {"logical_tick": 0, "jobs": [historical, queued_job]}

    def test_unknown_status_must_reference_the_owned_exact_same_job(self):
        self.assertEqual(audit.ordinary_expected(self.ordinary, self.plan)[0], JOB)
        self.ordinary["unknown"]["path"] = self.ordinary["unknown"]["path"].rsplit("/", 1)[0] + "/report-" + "c" * 32
        with self.assertRaisesRegex(ValueError, "queued reference provenance"):
            audit.ordinary_expected(self.ordinary, self.plan)

    def test_unauthenticated_request_has_exact_typed_reply_and_unparsed_body(self):
        anon = self.ordinary["closed"][1]
        evidence = audit.observed_request(anon, self.opening, self.opening, None)
        self.assertIsNone(evidence["request_body_digest"])
        self.assertIsNone(evidence["verified_subject"])
        self.assertFalse(evidence["authorization_present"])
        self.assertEqual(evidence["http_status"], 401)
        anon["body"] = {"error": {"code": "invalid_request"}}
        with self.assertRaisesRegex(ValueError, "typed response"):
            audit.ordinary_expected(self.ordinary, self.plan)

    def test_protected_witness_rejects_any_unexpected_job_mutation(self):
        factory = audit.observed_request
        roles = ("directory_member", None, "org_report_manager")
        evidence = [factory(call, self.opening, self.opening, role) for call, role in zip(self.ordinary["closed"], roles, strict=True)]
        evidence.append(factory(self.ordinary["reference"], self.opening, self.closing, "org_report_manager"))
        evidence.extend(factory(self.ordinary[edge], self.closing, self.closing, "org_report_manager") for edge in ("before", "after"))
        seal = deepcopy({"closed_ordinary_observations": evidence, "closed_ordinary_closing": self.closing})
        self.assertEqual(len(audit.protected_witnesses(seal, self.opening, self.plan, JOB, self.ordinary)), 6)
        seal["closed_ordinary_closing"]["jobs"] = [*self.closing["jobs"], {"job_id": "unexpected"}]
        with self.assertRaisesRegex(ValueError, "original job baseline"):
            audit.protected_witnesses(seal, self.opening, self.plan, JOB, self.ordinary)

    def test_reused_request_handler_starts_with_no_parsed_body(self):
        request = SimpleNamespace(command="POST", path=COLLECTION, headers={"Idempotency-Key": "closed-unauthenticated"},
                                  closed_body_digest="prior-request-data")
        with patch.object(observer, "snapshot", return_value=self.opening):
            self.assertEqual(observer.begin(object(), request), self.opening)
        self.assertIsNone(request.closed_body_digest)
