"""Test the separation and exact readback checks without launching services."""

from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest


TOOLS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/historical-readback-replay/control.py"
SPEC = spec_from_file_location("tenantcloud_historical_readback_replay", TOOLS)
control = module_from_spec(SPEC)
SPEC.loader.exec_module(control)


POPULATION = {"job_count": 300, "retained_private_objects": 55}
READBACK = {"count": 55, "bytes_sha256": "synthetic-test-digest"}
LOCK = {"historical_population": POPULATION, "authenticated_csv_readback": READBACK}


def receipt(label, agent):
    scope = f"{label}-{agent}"
    return {"trial_id": f"trial-{scope}", "compose_project": scope,
            "project_local_volumes": {"postgres": f"{scope}_db-data", "storage": f"{scope}_storage"},
            "frozen_historical_catalog": {"opening_population": deepcopy(POPULATION), "private_csv_readback": deepcopy(READBACK),
                                          "private_object_catalog_sha256": f"catalog-{scope}"},
            "native_report_cases": {"narrowed": {"report_digest": "report-grid", "ordinary_response_digest": f"http-{scope}"}},
            "report_job_counts": {"ready": 1}, "logical_tick": 2, "initial_wide_request": None,
            "legacy_migration": {"csv_sha256": "legacy-v0-digest"}}


class HistoryReplayTest(unittest.TestCase):
    def setUp(self):
        self.original, self.replay = ({"role_cases": {agent: receipt(label, agent) for agent in control.AGENTS}}
                                      for label in ("original", "replay"))

    def test_same_bodies_and_fresh_runtime_pass(self):
        control.compare_pairs(self.original, self.replay, LOCK)

    def test_reused_project_volume_or_catalog_fails(self):
        for field, message in (("compose_project", "reused a native identity"),
                               ("project_local_volumes", "reused a writable state"),
                               ("frozen_historical_catalog", "reused the original Storage")):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, message):
                replay = deepcopy(self.replay)
                replay["role_cases"]["oracle"][field] = self.original["role_cases"]["oracle"][field]
                control.compare_pairs(self.original, replay, LOCK)

    def test_catalog_count_alone_cannot_cover_changed_authenticated_csv(self):
        self.replay["role_cases"]["nop"]["frozen_historical_catalog"]["private_csv_readback"]["bytes_sha256"] = "changed"
        with self.assertRaisesRegex(ValueError, "authenticated 55-item byte inventory"):
            control.compare_pairs(self.original, self.replay, LOCK)
