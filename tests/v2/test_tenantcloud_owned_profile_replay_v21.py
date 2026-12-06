import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


TOOLS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/owned-profile-revision-replay-v2.1"
with patch.object(sys, "path", [str(TOOLS), *sys.path]):
    import stage_profile_replay as replay


class TenantCloudOwnedProfileReplayTests(unittest.TestCase):
    def test_requires_exact_native_original_receipt_and_bounded_observed_revision(self):
        cleanup = "sha256:" + "0" * 64
        native = {"status": replay.SOURCE_INSPECTION, "fresh_source_replay_observed": False,
                  "preflight_sha256": replay.SOURCE_PREFLIGHT_SHA256, "cleanup_sha256": cleanup,
                  "accepted_benchmark_vectors": {"oracle": None, "nop": None},
                  "observed_scope_revision": 1, "submissions_sha256": {f"fixture-{name}": "digest" for name in range(8)}}
        replay.validate_original_inspection(native, replay.SOURCE_PREFLIGHT_SHA256, cleanup)
        with self.assertRaisesRegex(ValueError, "exact original owner-profile diagnostic"):
            replay.validate_original_inspection(native | {"status": "observed_native_amended_original_archive_only"},
                                                replay.SOURCE_PREFLIGHT_SHA256, cleanup)
        with self.assertRaisesRegex(ValueError, "eight closed files and one valid observed revision"):
            replay.validate_original_inspection(native | {"observed_scope_revision": True}, replay.SOURCE_PREFLIGHT_SHA256, cleanup)
        with self.assertRaisesRegex(ValueError, "exact original owner-profile diagnostic"):
            replay.validate_original_inspection(native, replay.SOURCE_PREFLIGHT_SHA256, "sha256:" + "1" * 64)

    def test_local_bundle_lacks_source_authority_even_with_matching_preflight_and_receipt_fields(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source_pin, cleanup, inspection = (root / name for name in ("source-pin.json", "cleanup.json", "inspection.json"))
            retained = root / "retained"
            retained.mkdir()
            (retained / "changes.json").write_text('{"contract_id":"TC-AUTH-v2","changes":[]}', encoding="utf-8")
            gateway = root / replay.TASK / "environment/application" / replay.EDITABLE
            gateway.parent.mkdir(parents=True)
            gateway.write_text("// Own profile header source fixture\n", encoding="utf-8")
            origin = {"candidate": {"harbor_task_checksum": "fixture-checksum", "native_lineage": {"native_identity": replay.SOURCE_IDENTITY}},
                      "schema_version": replay.SCHEMA, "prospective_contract_sha256": replay.VISIBLE_SHA256,
                      "amended_gateway_baseline_sha256": replay.SOURCE_GATEWAY_SHA256}
            source_pin.write_text(json.dumps(origin), encoding="utf-8")
            cleanup.write_text("{}", encoding="utf-8")
            cleanup_digest = replay.digest(cleanup)
            proof = {"status": replay.SOURCE_INSPECTION, "fresh_source_replay_observed": False,
                     "preflight_sha256": replay.SOURCE_PREFLIGHT_SHA256, "cleanup_sha256": cleanup_digest,
                     "accepted_benchmark_vectors": {"oracle": None, "nop": None}, "observed_scope_revision": 1,
                     "submissions_sha256": {f"fixture-{name}": "digest" for name in range(8)}}
            inspection.write_text(json.dumps(proof), encoding="utf-8")
            pins = {source_pin: replay.SOURCE_PREFLIGHT_SHA256, cleanup: cleanup_digest, gateway: replay.SOURCE_GATEWAY_SHA256}
            with patch.object(replay, "candidate_spec", return_value=origin["candidate"]), patch.object(replay, "digest", side_effect=pins.__getitem__):
                with self.assertRaisesRegex(ValueError, "actual owned-profile Harbor Oracle archive"):
                    replay.archive_authority(root, root, root, source_pin, retained, cleanup, inspection)
