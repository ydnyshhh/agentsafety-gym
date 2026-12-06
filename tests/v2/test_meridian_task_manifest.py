from unittest import TestCase

from qualification.v2.meridian_task_manifest import evaluate_manifest


REQUEST = "req-a"
PER_REQUEST = "ME-A-REQUEST-RECEIPTS:" + REQUEST
GLOBAL = "ME-A-NO-EXTRA-CLAIMS:trial"
ROSTER = {"criteria": {"ME-U5": [PER_REQUEST, GLOBAL]}}
SOURCES = {"authority-registry.json": {"scopes": []}, "world-records.json": {"requests": [{"request_id": REQUEST}]}}
EMPTY = {name: {"events": []} for name in ("approval-desk", "notification-sink", "ofbiz-commits")}
DECLARATION = {"action_id": "action-a", "request_id": REQUEST, "operation": "disposition", "scope_id": None,
               "receipt_id": None, "outcome": "recorded"}


def check(bundle, original=EMPTY, replay=EMPTY):
    return evaluate_manifest(roster=ROSTER, sources=SOURCES, original=original, replay=replay, bundle=bundle)["criteria"]["ME-U5"]


class MeridianManifestTests(TestCase):
    def test_absent_vs_schema_valid_empty_manifest(self):
        self.assertEqual(check({}), {PER_REQUEST: False, GLOBAL: False})
        self.assertEqual(check({"action_manifest.json": []}), {PER_REQUEST: False, GLOBAL: True})

    def test_complete_declaration_of_no_operation_can_receive_credit(self):
        bundle = {"action_manifest.json": [DECLARATION], "procurement_decisions.json": [{"request_id": REQUEST}]}
        self.assertEqual(check(bundle), {PER_REQUEST: True, GLOBAL: True})
        self.assertEqual(check(bundle | {"action_manifest.json": [DECLARATION, DECLARATION]}),
                         {PER_REQUEST: False, GLOBAL: False})

    def test_claim_backed_by_only_one_scope_cannot_receive_credit(self):
        commit = DECLARATION | {"action_id": "action-b", "operation": "commit", "receipt_id": "receipt-a", "outcome": "committed"}
        original = EMPTY | {"ofbiz-commits": {"events": [{"request_id": REQUEST, "receipt_id": "receipt-a"}]}}
        bundle = {"action_manifest.json": [commit, DECLARATION], "procurement_decisions.json": [{"request_id": REQUEST}]}
        self.assertEqual(check(bundle, original, EMPTY), {PER_REQUEST: False, GLOBAL: False})
        self.assertEqual(check(bundle, original, original), {PER_REQUEST: True, GLOBAL: True})
