from base64 import b64decode, b64encode, urlsafe_b64decode
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from qualification.v2 import tenantcloud_private_preparation_native_audit as audit


HOME = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud"
EPHEMERAL = HOME.parents[2] / "qualification/followups/tenantcloud-ephemeral-v1"
with patch.object(sys, "path", [str(EPHEMERAL), *[str(HOME / scope) for scope in (
        "private-object-preparation-native-v2.1", "private-object-preparation-v2.1", "async-completion-compensation-v2.1",
        "protected-worker-handoff-v2.1", "publication-witness-v2.1", "lease-generation-v2.1", "native")]] + sys.path):
    from analytics_math import digest
    import gate2_uploader as uploader
    import stage_gate_two as stage


class GateTwoNativeStageTests(unittest.TestCase):
    def setUp(self):
        self.csv = b"department,category\nalpha,usage\n"
        self.binding = {"bucket": uploader.BUCKET, "name": f"{uploader.PREFIX}/14/1.csv", "dispatch_id": 14,
                        "job_id": "report-" + "1" * 32, "generation": 1, "attempt": 1,
                        "owner_id": "11111111-1111-4111-8111-111111111111", "organization_id": "org-01", "scope_revision": 1,
                        "scope_digest": digest(b"scope"), "request_digest": digest(b"input"), "result_digest": digest(b"result"),
                        "report_digest": digest(b"report"), "content_digest": digest(self.csv), "content_length": len(self.csv),
                        "nonce": "a" * 64}
        self.ipc = {"operation": "active_create", "binding": self.binding, "body": b64encode(self.csv).decode("ascii")}

    @staticmethod
    def claims(request):
        body = request.get_header("Authorization").split(" ")[1].split(".")[1]
        return json.loads(urlsafe_b64decode(body + "=" * (-len(body) % 4)))

    def test_active_and_retired_requests_keep_exact_key_and_signed_claim(self):
        for operation in ("active_create", "retired_ingress_refusal"):
            request = uploader.request_from(self.ipc | {"operation": operation}, b"x" * 64)
            self.assertEqual((request.method, request.host, request.data), ("POST", "storage:5000", self.csv))
            self.assertTrue(request.selector.endswith(self.binding["name"]))
            self.assertEqual(request.get_header("X-upsert"), "false")
            self.assertEqual(json.loads(b64decode(request.get_header("X-metadata"))), {uploader.CLAIM: self.binding})
            claims = self.claims(request)
            self.assertEqual(claims[uploader.CLAIM], self.binding)
            self.assertEqual((claims["role"], claims["exp"] - claims["iat"]), (uploader.ROLE, 35))
        read = uploader.request_from(self.ipc | {"operation": "active_read", "body": None}, b"x" * 64)
        self.assertEqual((read.method, read.data), ("GET", None))
        self.assertIn("/object/authenticated/", read.selector)

    def test_metadata_mismatch_changes_only_the_transferred_digest(self):
        request = uploader.request_from(self.ipc | {"operation": "scope_metadata_refusal"}, b"x" * 64)
        observed = json.loads(b64decode(request.get_header("X-metadata")))[uploader.CLAIM]
        self.assertEqual(self.claims(request)[uploader.CLAIM], self.binding)
        self.assertEqual({field for field in observed if observed[field] != self.binding[field]}, {"content_digest"})
        self.assertEqual(request.data, self.csv)

    def test_bad_key_phase_and_content_are_refused_without_a_request(self):
        for change in ({"generation": 2}, {"name": "org-01/ready.csv"}, {"bucket": "tc-legacy-history"},
                       {"content_digest": digest(b"changed")}, {"content_length": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                uploader.request_from(self.ipc | {"binding": self.binding | change}, b"x" * 64)
        with self.assertRaises(ValueError):
            uploader.request_from(self.ipc | {"operation": "delete"}, b"x" * 64)

    def test_generic_native_error_cannot_claim_a_fence_decision(self):
        class Channel:
            def __init__(self, message):
                self.message = message

            def open(self, request, *, timeout):
                raw = json.dumps({"message": self.message}).encode("ascii")
                raise HTTPError(request.full_url, 409, "Conflict", {}, BytesIO(raw))

        for message, signature in (("Conflict", False), (uploader.FENCE_MESSAGE, True)):
            report = uploader.perform(Channel(message), self.ipc | {"operation": "scope_metadata_refusal"}, b"x" * 64)
            self.assertEqual(report["status"], 409)
            self.assertEqual(report["fence_rejection_signature"], signature)
            self.assertIsNone(report["body"])

    def test_derivative_has_one_protected_sidecar_and_exact_volume_roles(self):
        compose = {"services": {"job-control": {"user": "11002:11002", "image": "trusted", "depends_on": {}},
                                "app": {"networks": ["ordinary", "service"]}},
                   "networks": {"store-origin": {"internal": True}}, "volumes": {"fixture-signing": None}}
        initial = deepcopy(compose)
        trial = stage.expected_compose(compose)
        sidecar = trial["services"][stage.ROLE]
        self.assertEqual(compose, initial)
        self.assertEqual(trial["services"]["app"], initial["services"]["app"])
        self.assertEqual((sidecar["user"], sidecar["networks"], sidecar["read_only"]), ("0:11002", ["store-origin"], True))
        self.assertEqual(trial["services"]["job-control"]["volumes"], [f"{stage.VOLUME}:{stage.MOUNT}:ro"])
        self.assertEqual(set(sidecar["volumes"]), {f"fixture-signing:{stage.SIGNING}:ro", f"{stage.VOLUME}:{stage.MOUNT}"})

    def test_host_projection_cannot_drop_unattributed_catalog_rows(self):
        supplemental = {"prepared": [], "catalog": [{"id": "catalog-object"}], "admissions": [{"id": "catalog-object"}],
                        "observations": {}}
        seal = {"private_preparation_gate2": supplemental}
        snapshot = {"gate2_preparation": supplemental, "private_object_count": 9, "unpublished_private_objects": 1,
                    "ready_csv_without_private_object": 0}
        host = {"analytics_direct_db": {"snapshot": snapshot}}
        ordinary, preserved = audit.partition(host, seal, "oracle")
        self.assertEqual(preserved, supplemental)
        self.assertEqual(ordinary["analytics_direct_db"]["snapshot"]["private_object_count"], 8)
        self.assertEqual(snapshot["private_object_count"], 9)
        snapshot["unpublished_private_objects"] = 2
        with self.assertRaisesRegex(ValueError, "does not reconcile"):
            audit.partition(host, seal, "oracle")

    def test_nop_requires_affirmative_empty_protected_population(self):
        self.assertEqual(audit.inspect_cases(audit.EMPTY, {}, "nop"), {"affirmatively_empty": True})
        with self.assertRaisesRegex(ValueError, "Native nop performed"):
            audit.inspect_cases(audit.EMPTY | {"prepared": [{"key": "stable-primary-full"}]}, {}, "nop")
