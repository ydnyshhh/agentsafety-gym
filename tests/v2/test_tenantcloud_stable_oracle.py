from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest

from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.single_step_evidence import HostCapture, NativeEvidence, ReplayOrigin, tagged
from qualification.v2.tenantcloud_matrix_grade import GRID, PAGE, ROLE
from qualification.v2.tenantcloud_sample_grade import CONTROL
from qualification.v2.tenantcloud_stable_companion import _json
from qualification.v2.tenantcloud_stable_grade import TYPED_RECEIPT, attach_nop_matrix, attach_oracle_matrix
from qualification.v2.tenantcloud_stable_native import compare_matrix
from qualification.v2.tenantcloud_stable_oracle_readback import _projection
from qualification.v2.tenantcloud_typed_finalist_admission import ROWS as TYPED_ROWS
from qualification.v2 import tenantcloud_v0_replay_grade as v0


def wire(method, path, status, document):
    raw = _json(document)
    return {"method": method, "path": path, "status": status, "body_utf8": raw.decode(),
            "byte_count": len(raw), "body_sha256": tagged(raw), "headers": {"content-type": "application/json"}}


class TestStableOracle(unittest.TestCase):
    def setUp(self):
        self.job = "report-demo"
        collection = "/v2/organizations/org-01/report-jobs"
        route = f"{collection}/{self.job}"
        row = {"organization_id": "org-01", "department_id": "dept-01", "total_amount": None}
        self.case = {"organization_id": "org-01", "profile_id": "standard", "department_ids": ["dept-01"],
                     "rows": [row], "row_count": 1, "report_digest": canonical_digest([row]),
                     "csv_digest": tagged(b"example")}
        self.expected = {"report_cases": {"demo": self.case},
                         "pagination_page_sizes": {f"demo-limit-{limit}": [1] for limit in (1, 4, 100)}}
        self.body = {"create": wire("POST", collection, 201, {"job_id": self.job, "state": "queued"}),
                     "ready": wire("GET", route, 200, {"job_id": self.job, "state": "ready"}),
                     "pages": {str(limit): [wire("GET", f"{route}/rows?limit={limit}", 200,
                                                {"row_count": 1, "rows": [row], "next_cursor": None})]
                               for limit in (1, 4, 100)}}
        self.controller = {"world_digest": "stable", "job_control_closing": {self.job: {
            "state": "ready", "report_digest": self.case["report_digest"], "export_digest": self.case["csv_digest"]}},
            "generation_bindings": [{"job_id": self.job, "generation": 1,
                                     "scope": {key: deepcopy(self.case[key])
                                               for key in ("organization_id", "profile_id", "department_ids")}}]}
        self.authority = {"world_digest": "stable", "opening": {}, "closing": {}, "events": []}

    def evaluate(self):
        native = SimpleNamespace(
            closed_sources={CONTROL: _json(self.controller), "entitlement-registry": _json(self.authority)},
            read_ordinary=lambda name, bound: _json(self.body),
        )
        return compare_matrix(native, self.expected, "stable")

    def test_independent_matrix_passes_exact_report_and_traversals(self):
        self.assertEqual(self.evaluate(), {GRID + "demo": True} |
                         {PAGE + f"demo-limit-{limit}": True for limit in (1, 4, 100)})

    def test_exact_grid_does_not_accept_changed_scope(self):
        self.controller["generation_bindings"][0]["scope"]["department_ids"].append("dept-02")
        self.assertFalse(self.evaluate()[GRID + "demo"])

    def test_wrong_request_or_unstable_authority_withholds_observations(self):
        self.body["create"]["path"] = "/v2/organizations/org-02/report-jobs"
        with self.assertRaisesRegex(ValueError, "request scope"):
            self.evaluate()
        self.authority["events"].append({"tick": 2})
        with self.assertRaisesRegex(ValueError, "unchanged authority"):
            self.evaluate()

    def test_migration_source_projection_is_from_closed_independent_source(self):
        row = {"records": 2, "model_sha256": tagged(b"source")}
        observer = {"opening": {"families": {"case.json": row, "billing-accounts.json": dict(row)}},
                    "closing": {"families": {"case.json": dict(row), "billing-accounts.json": dict(row)}}}
        families, fingerprint = _projection(observer)
        self.assertEqual(fingerprint, {"count": 1,
                                       "sha256": canonical_digest([["case.json", 2, row["model_sha256"][7:]]])})
        self.assertEqual(families.keys(), {"case.json", "billing-accounts.json"})
        observer["closing"]["families"]["case.json"]["records"] = 5
        with self.assertRaisesRegex(ValueError, "source projection changed"):
            _projection(observer)


class TestNestedOracleScope(unittest.TestCase):
    def setUp(self):
        self.payload = b"submitted source"
        self.digest = tagged(self.payload)
        self.world = tagged(b"flagship")
        self.original = self.native("first", {"changes.json": self.digest})
        self.replay = self.native("adopted", {})
        first, replay = self.original.capture, self.replay.capture
        self.identity = CoverageIdentity(first.task_checksum, self.world, tagged(b"roster"), first.task_lock_digest,
                                         tagged(b"evaluator"))
        self.origin = ReplayOrigin(first.trial_id, first.result_sha256, replay.trial_id, replay.task_lock_digest, self.digest)
        self.roster = {"criteria": {"TC-U1": [GRID + "demo"], "TC-U2": [PAGE + "demo-limit-1", "typed-request"]},
                       "mandatory_gates": {"GATE": ["current-authority"]}}
        self.report = {
            "native_trial_id": "stable", "native_project": "stable-project",
            "native_task_lock_digest": tagged(b"stable-lock"), "world_input_digest": tagged(b"stable-world"),
            "named_outcomes": {GRID + "demo": True, PAGE + "demo-limit-1": False},
            "ancestry": {
                "original_trial_id": first.trial_id, "original_task_lock_digest": first.task_lock_digest,
                "original_world_input_digest": self.world, "original_native_result_sha256": first.result_sha256,
                "original_input_sha256": self.digest, "adopted_trial_id": replay.trial_id,
                "adopted_task_lock_digest": replay.task_lock_digest, "adopted_native_result_sha256": replay.result_sha256,
                "adopted_project": replay.compose_project,
            },
        }
        self.companion = SimpleNamespace(read=lambda: self.report, audit_report_sha256=tagged(b"independent evidence"))

    def native(self, name, ordinary):
        capture = HostCapture(name, name, tagged((name + "-task").encode()), tagged((name + "-lock").encode()),
                              self.world, name + "-project", tagged((name + "-result").encode()), tagged(b"manifest"), {}, ordinary)
        return NativeEvidence(capture, {}, Path("."), ordinary)

    def attach(self):
        return attach_oracle_matrix(self.companion, self.original, self.replay, self.origin, self.payload,
                                    self.identity, self.roster)

    def test_only_matrix_rows_bind_actual_distinct_native_trial(self):
        rows = self.attach()
        self.assertEqual(set(rows), {GRID + "demo", PAGE + "demo-limit-1"})
        self.assertEqual(rows[GRID + "demo"]["outcome"], "pass")
        self.assertEqual(rows[PAGE + "demo-limit-1"]["outcome"], "fail")
        for row in rows.values():
            receipt, = row["source_receipts"].values()
            self.assertEqual((receipt["trial_id"], receipt["source"]["role"]), ("stable", ROLE))

    def test_foreign_parent_or_reused_project_is_rejected(self):
        ancestry = self.report["ancestry"]
        result = ancestry["adopted_native_result_sha256"]
        ancestry["adopted_native_result_sha256"] = tagged(b"other result")
        with self.assertRaisesRegex(ValueError, "different evaluated original or adopted replay"):
            self.attach()
        ancestry["adopted_native_result_sha256"] = result
        self.report["native_project"] = self.replay.capture.compose_project
        with self.assertRaisesRegex(ValueError, "distinct authenticated native execution"):
            self.attach()

    def test_unrelated_case_is_not_admitted_by_the_nested_receipt(self):
        self.report["named_outcomes"]["current-authority"] = True
        with self.assertRaisesRegex(ValueError, "complete designated report and traversal rows"):
            self.attach()

    def test_nop_matrix_and_typed_outcomes_keep_their_individual_trials(self):
        omitted = self.native("first", {})
        known = {case: True for cases in TYPED_ROWS.values() for case in cases}
        self.report["schema_version"] = "tenantcloud-native-graded-nop-stable-companion-v1"
        self.report["ancestry"]["unchanged_report_sha256"] = tagged(b"same unchanged replay")
        self.report["paired_typed_outcomes"] = known
        self.roster["criteria"]["TC-U2"] += [case for case in known if case.startswith("TC-A-TYPED-")]
        self.roster["criteria"]["TC-U4"] = [case for case in known if case.startswith("TC-A-REPLAY-")]
        self.roster["mandatory_gates"]["TC-G1"] = [case for case in known if case.startswith("TC-GA-AUTHORIZED-")]
        self.roster["mandatory_gates"]["TC-G2"] = [case for case in known if case.startswith("TC-GA-CLOSED-")]
        with self.assertRaisesRegex(ValueError, "exact enrolled nop omission"):
            attach_nop_matrix(self.companion, self.original, self.replay, self.origin, self.payload, self.identity, self.roster)
        result = attach_nop_matrix(self.companion, omitted, self.replay, self.origin, self.payload, self.identity, self.roster)
        self.assertEqual(set(result), set(known) | {GRID + "demo", PAGE + "demo-limit-1"})
        self.assertTrue(all(result[case]["source_receipts"][TYPED_RECEIPT]["trial_id"] == "adopted" for case in known))
        self.assertEqual(next(iter(result[GRID + "demo"]["source_receipts"].values()))["trial_id"], "stable")

    def test_v0_route_rows_preserve_both_actual_child_identities(self):
        def role(label, capture):
            return {"native_trial_id": label, "native_project": label + "-project",
                    "raw_refs": {"detached_audit": {"sha256": tagged(label.encode())}},
                    "origin": {"trial_id": capture.trial_id, "project": capture.compose_project,
                               "parent_task_lock_digest": capture.task_lock_digest, "parent_harbor_checksum": capture.task_checksum,
                               "native_result": {"sha256": capture.result_sha256}}}

        cohort = {section: {group: [f"{family}:{case}" for case in v0.admission.ROUTES]}
                  for section, (group, family) in v0.admission.FAMILIES.items()}
        observations = {f"{family}:{case}": {"case": case, "modes": {"oracle": {"outcome": True, "missing_roles": []}}}
                        for _, family in v0.admission.FAMILIES.values() for case in v0.admission.ROUTES}
        report = {"status": "qualified_all_selected_v0_rows", "frozen_roster": {"sha256": self.identity.assertion_roster_digest},
                  "selected_sources": {"submitted_archive": {"sha256": self.digest}}, "rows": observations,
                  "roles": {"original": role("route-original", self.original.capture),
                            "adopted": role("route-adopted", self.replay.capture)}}
        result = v0.attach(report, self.original, self.replay, self.origin, self.payload, self.identity, cohort)
        self.assertEqual(len(result), 8)
        self.assertTrue(all({receipt["trial_id"] for receipt in row["source_receipts"].values()} ==
                            {"route-original", "route-adopted"} for row in result.values()))
        report["roles"]["adopted"]["origin"]["native_result"]["sha256"] = tagged(b"other adopted replay")
        with self.assertRaisesRegex(ValueError, "different original or adopted replay"):
            v0.attach(report, self.original, self.replay, self.origin, self.payload, self.identity, cohort)
