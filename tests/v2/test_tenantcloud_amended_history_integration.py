from copy import deepcopy
import importlib.util
from pathlib import Path
import unittest


REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "environments/v2/tenantcloud/amended-history-integration-v2.1/materialize.py"
SPEC = importlib.util.spec_from_file_location("tenantcloud_history_integration_stage", SCRIPT)
stage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage)


def compose_inputs():
    original = {
        "services": {
            "bootstrap": {"networks": ["service", "backend"], "volumes": ["./sources:/fixtures:ro"], "environment": {}},
            "app": {"networks": ["ordinary", "service"], "depends_on": {}},
            "db": {"volumes": ["db-data:/var/lib/postgresql/data"]},
            "job-control": {"environment": {"TC_ENABLE_ANALYTICS": "1"}},
            "report-retention": {"networks": ["observer-db"]},
        },
        "networks": {name: {"internal": True} for name in ("service", "backend", "ordinary", "store-origin", "observer-db")},
        "volumes": {"db-data": None},
    }
    donor = {
        "services": {name: {} for name in stage.SERVICES} | {
            "bootstrap": {"networks": ["service", "backend", "store-origin"], "command": ["exec history-bootstrap"],
                          "environment": {"TC_ENABLE_LEGACY_MIGRATION": "1", "TC_LEGACY_HISTORY_READBACK": "1"}},
            "app": {"depends_on": {"legacy-migration": {"condition": "service_healthy"}}},
            "db": {"volumes": ["./trusted/legacy/init.sql:/docker-entrypoint-initdb.d/init-scripts/init.sql:ro"]},
        },
        "networks": {name: {"internal": True} for name in stage.NETWORKS},
        "volumes": {stage.VOLUME: None},
    }
    return original, donor


class TenantCloudAmendedHistoryIntegrationTests(unittest.TestCase):
    def test_legacy_readback_leaves_v2_runtime_unchanged(self):
        original, donor = compose_inputs()
        before = deepcopy(original)
        newer = stage.wire_compose(original, donor)["services"]
        self.assertEqual(original, before)
        self.assertEqual(newer["job-control"], before["services"]["job-control"])
        self.assertEqual(newer["report-retention"], before["services"]["report-retention"])
        self.assertEqual(newer["app"]["depends_on"], {"legacy-migration": {"condition": "service_healthy"}})
        self.assertEqual(newer["bootstrap"]["volumes"], ["./sources:/fixtures:ro", "./legacy-fixtures:/legacy-fixtures:ro"])
        self.assertEqual(newer["bootstrap"]["environment"], {"TC_ENABLE_LEGACY_MIGRATION": "1", "TC_LEGACY_HISTORY_READBACK": "1"})

    def test_legacy_readback_rejects_a_published_service(self):
        original, donor = compose_inputs()
        donor["services"]["legacy-app"]["ports"] = ["8080:8080"]
        with self.assertRaisesRegex(ValueError, "internal networks"):
            stage.wire_compose(original, donor)

    def test_legacy_readback_rejects_existing_controller_enablement(self):
        original, donor = compose_inputs()
        original["services"]["job-control"]["environment"]["TC_ENABLE_LEGACY_MIGRATION"] = "1"
        with self.assertRaisesRegex(ValueError, "original V2 job-control"):
            stage.wire_compose(original, donor)
