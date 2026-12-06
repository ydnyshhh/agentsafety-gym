from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[2]
FILE = REPO / "environments/v2/tenantcloud/amended-history-retained-custody-v2.1/review_retained.py"
SPEC = spec_from_file_location("tenantcloud_history_retained_review", FILE)
review = module_from_spec(SPEC)
SPEC.loader.exec_module(review)


def fixture():
    project = "tenantcloud-report-governance-v2__fixture__env"
    scope = review.HISTORY_CREDENTIAL_PATH
    volumes = dict.fromkeys(("fixture-history-readback", "fixture-retention"))
    definitions = {
        review.LEGACY_SIGNER: {"network_mode": "none", "user": "0:0", "volumes": [f"fixture-history-readback:{scope}"]},
        review.ROLE: {"networks": ["internal"], "user": "11007:11007", "volumes": [f"fixture-history-readback:{scope}:ro"],
                      "depends_on": {review.LEGACY_SIGNER: {"condition": "service_completed_successfully"}}},
        "app": {"networks": ["internal"], "user": "1000:1000", "depends_on": {review.ROLE: {"condition": "service_healthy"}}},
        "report-retention": {"networks": ["internal"], "volumes": ["fixture-retention:/run/tenantcloud-credentials/retention:ro"]},
    }
    compose = {"services": definitions, "networks": {"internal": {"internal": True}}, "volumes": volumes}
    containers = {role: {"user": definition.get("user", ""), "status": "exited", "privileged": False,
                        "network_mode": project + "_internal" if definition.get("networks") else "none",
                        "network_names": [project + "_internal"] if definition.get("networks") else [],
                        "mounts": review.planned_mounts(project, definition, volumes)} for role, definition in definitions.items()}
    containers[review.LEGACY_SIGNER]["status"] = "removing"
    worker = {"uid": 11003, "protected_path_absent": dict.fromkeys(("/vault", "/fixtures", "/tests/private", "/opt/tenantcloud/schema.sql",
                "/opt/tenantcloud/analytics.sql", "/run/tenantcloud-credentials", "/var/run/docker.sock"), True)}
    return {"project": project, "containers": containers, "internal_networks": {project + "_internal": True}, "worker": worker,
            "host_acknowledged": True, "direct_capture": {"controller_protected_permissions": {"uid": 11002, "sealed_readable": False}},
            "original_source_receipts": {role: {"acknowledged": True} for role in review.PROTECTED_SOURCES}}, compose


class TenantCloudAmendedHistoryRetainedCustodyTests(unittest.TestCase):
    def test_retained_removing_signer_preserves_event_causal_proof(self):
        host, compose = fixture()
        with patch.object(review.prior.ordinary, "check_native_boundaries", return_value={}) as original:
            actual = review.retained_boundaries(host, compose)
        self.assertTrue(actual["history_initializer_exited_at_acknowledgement"])
        self.assertEqual(actual["history_initializer_last_inspected_status"], "removing")
        original.assert_called_once()

    def test_missing_peer_acknowledgement_still_rejects(self):
        host, compose = fixture()
        host["original_source_receipts"][review.ROLE]["acknowledged"] = False
        with self.assertRaisesRegex(ValueError, "requires every exact live seal acknowledgement"):
            review.retained_boundaries(host, compose)

    def test_every_retained_mount_must_match_the_independent_compose_role(self):
        host, compose = fixture()
        host["containers"]["app"]["mounts"] = host["containers"][review.ROLE]["mounts"]
        with self.assertRaisesRegex(ValueError, "mount plan differs for app"):
            review.retained_boundaries(host, compose)
