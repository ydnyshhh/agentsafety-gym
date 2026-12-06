from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "environments/v2/tenantcloud/amended-history-source-replay-v2.1/combined_replay.py"
SPEC = spec_from_file_location("tenantcloud_combined_history_replay", SCRIPT)
replay = module_from_spec(SPEC)
SPEC.loader.exec_module(replay)


class TenantCloudAmendedHistorySourceReplayTests(unittest.TestCase):
    def check_rejected_source(self, receipt, message):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original_pin, cleanup, audit = (root / name for name in ("preflight.json", "cleanup.json", "audit.json"))
            original_pin.write_text("{}", encoding="utf-8")
            cleanup.write_text("{}", encoding="utf-8")
            audit.write_text(json.dumps(receipt | {"preflight_sha256": replay.digest(original_pin),
                                                  "cleanup_sha256": replay.digest(cleanup)}), encoding="utf-8")
            with patch.object(replay.original, "check_preflight", return_value={}), patch.object(replay.original, "audit") as native_audit:
                with self.assertRaisesRegex(ValueError, message):
                    replay.archive_authority(root, original_pin, root / "unobserved", cleanup, audit)
                native_audit.assert_not_called()

    def test_refuses_the_older_scope_even_with_eight_closed_files(self):
        self.check_rejected_source({"status": "owned_profile_revision_eight_file_original_diagnostic",
                                    "submissions_sha256": {str(index): "test-hash" for index in range(8)}}, "real audited combined original")

    def test_refuses_scratch_only_combined_receipt_without_harbor_inputs(self):
        self.check_rejected_source({"status": "qualified_combined_native_original_diagnostic", "fresh_source_replay_observed": False,
                                    "accepted_benchmark_vectors": {"oracle": None, "nop": None},
                                    "submissions_sha256": {str(index): "test-hash" for index in range(8)}}, "real audited combined original")

    def test_history_comparison_requires_same_csv_bytes_and_new_object_catalog(self):
        def history(label):
            return {"protected_v0_history": {"opening_through_closing_catalog": {"private_object_catalog_sha256": label,
                       "opening_population": {"job_count": 300}, "private_csv_readback": {"count": 55, "bytes_sha256": "fixture-digest"}},
                    "legacy_migration": {"results": ["applied", "already_applied"]}, "legacy_directory_report_sha256": "fixture-v0"}}

        originals = [history("old-oracle"), history("old-nop")]
        current = history("fresh-oracle")
        replay.compare_history(originals, current)
        changed = deepcopy(current)
        changed["protected_v0_history"]["opening_through_closing_catalog"]["private_csv_readback"]["bytes_sha256"] = "different-fixture"
        for unsupported in (originals[0], changed):
            with self.assertRaisesRegex(ValueError, "same|reused prior Storage identity"):
                replay.compare_history(originals, unsupported)
