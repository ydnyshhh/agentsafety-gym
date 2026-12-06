from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch


REPO = Path(__file__).resolve().parents[2]
TOOLS = REPO / "environments/v2/tenantcloud/amended-history-original-custody-v2.1/original_custody.py"
SPEC = spec_from_file_location("tenantcloud_amended_history_original_custody", TOOLS)
custody = module_from_spec(SPEC)
SPEC.loader.exec_module(custody)


class TenantCloudAmendedHistoryOriginalCustodyTests(unittest.TestCase):
    def test_backing_readback_restricts_find_and_sha_to_the_v2_bucket_and_job(self):
        job = "report-" + "a" * 32
        path = f"/var/lib/storage/local/tenant/tc-native-private/synthetic-owner/{job}.csv/sealed-version"
        sha = "a" * 64
        with patch.object(custody, "execute", side_effect=[SimpleNamespace(stdout=path + "\n"), SimpleNamespace(stdout=sha + "  " + path)]) as local:
            self.assertEqual(custody.backing_csv("test-scope", job), ["sha256:" + sha])
        self.assertEqual(local.call_args_list[0].args,
                         ("test-scope", "storage", 0, "find", "/var/lib/storage", "-type", "f", "-path", f"*/tc-native-private/*{job}*"))
        self.assertEqual(local.call_args_list[1].args, ("test-scope", "storage", 0, "sha256sum", path))

    def test_readback_fails_before_hashing_any_legacy_object(self):
        job = "report-" + "b" * 32
        path = f"/var/lib/storage/local/tenant/tc-legacy-history/synthetic-owner/{job}.csv/version"
        with patch.object(custody, "execute", return_value=SimpleNamespace(stdout=path + "\n")) as local:
            with self.assertRaisesRegex(ValueError, "Ambiguous V2 private backing"):
                custody.backing_csv("test-scope", job)
        self.assertEqual(local.call_count, 1)

    def test_readback_requires_same_registered_identity(self):
        with patch.object(custody, "execute") as local:
            with self.assertRaisesRegex(ValueError, "exact frozen opening job identity"):
                custody.backing_csv("test-scope", "other-report")
        local.assert_not_called()

    def test_online_launch_stops_before_subprocess_when_preflight_differs(self):
        with patch.object(custody, "check_preflight", side_effect=ValueError("synthetic changed preflight")), \
                patch.object(custody.subprocess, "Popen") as launch:
            with self.assertRaisesRegex(ValueError, "changed preflight"):
                custody.launch(None, None, None, "oracle")
        launch.assert_not_called()
