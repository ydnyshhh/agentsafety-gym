from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


HARNESS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/amended-original-replay-v2.1"
with patch.object(sys, "path", [str(HARNESS), *sys.path]):
    from stage_replay import ARCHIVE_IDENTITY, INSPECTION_STATUS, archive_authority, check_project_owned, digest
    from run_replay import fresh_project, inspect_project_volume
    from stage_submitted_gateway import EDITABLE, EXPECTED_MODULE, MODULE, canonical_source
    from inspect_archive import validate_application_transfer


class TenantCloudAmendedReplayTests(unittest.TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        self.pin = self.root / "archive-preflight.json"
        self.cleanup = self.root / "archive-cleanup.json"
        self.inspection = self.root / "archive-inspection.json"
        self.retained = self.root / "retained"
        self.retained.mkdir()
        self.application = self.root / "application"
        gateway = self.application / EDITABLE
        gateway.parent.mkdir(parents=True)
        text = "if (size > 8192) return deny();\n// Preserve the amended billing route.\n"
        gateway.write_bytes(text.encode())
        base = digest(gateway)
        updated = "import { requestLimit } from './v2_limits.ts';\n" + text.replace("if (size > 8192)", "if (size > requestLimit(target, CONTROL))")
        self.bundle = self.retained / "changes.json"
        self.write(self.bundle, {"contract_id": "TC-AUTH-v2", "changes": [
            {"path": EDITABLE, "operation": "replace", "base_sha256": base, "content": updated, "replacement_sha256": canonical_source(updated)},
            {"path": MODULE, "operation": "add", "base_sha256": None, "content": EXPECTED_MODULE,
             "replacement_sha256": canonical_source(EXPECTED_MODULE)},
        ]})
        self.checksum = "sha256:" + "a" * 64
        self.write(self.pin, {"status": "native_ready_original_amended_archive_only", "amended_gateway_baseline_sha256": base,
                              "candidate": {"harbor_task_checksum": self.checksum, "native_lineage": {"native_identity": ARCHIVE_IDENTITY}}})
        self.write(self.cleanup, {})
        self.proof = {"status": INSPECTION_STATUS, "submitted_change_replay": False, "pre_run_pin_sha256": digest(self.pin),
                      "task_checksum": self.checksum, "scoped_cleanup_sha256": digest(self.cleanup),
                      "change_archive": validate_application_transfer(self.application, self.bundle, base)}

    @staticmethod
    def write(path, value):
        path.write_text(json.dumps(value), encoding="utf-8")

    def admit(self):
        return archive_authority(self.root, self.root, self.root, self.pin, self.retained, self.cleanup, self.inspection)

    def test_identical_permitted_scratch_bytes_do_not_supply_native_authority(self):
        self.write(self.inspection, self.proof)
        self.assertEqual(self.proof["change_archive"]["raw_sha256"], digest(self.bundle))
        with self.assertRaisesRegex(ValueError, "actual retained V2.1 Harbor Oracle transfer"):
            self.admit()

    def test_pre_amendment_receipt_rejected_before_parsing_the_correct_file_bytes(self):
        self.write(self.inspection, self.proof | {"status": "qualified_native_archived_submission_replay_diagnostic"})
        with self.assertRaisesRegex(ValueError, "exact native V2.1 amended-original inspection authority"):
            self.admit()

    def test_old_native_checksum_cannot_be_rebound_to_identical_allowed_bundle(self):
        self.write(self.inspection, self.proof)
        trial = self.retained / "jobs/tenantcloud-platform-oracle/tenantcloud-report-governance-v2__old"
        archive = trial / "artifacts/workspace/submissions/changes.json"
        archive.parent.mkdir(parents=True)
        archive.write_bytes(self.bundle.read_bytes())
        self.write(trial / "result.json", {"task_checksum": "b" * 64, "exception_info": None})
        with self.assertRaisesRegex(ValueError, "does not belong to the original pinned qualification trial"):
            self.admit()

    def test_cross_trial_cleanup_and_compose_scope_rejected(self):
        self.write(self.inspection, self.proof | {"scoped_cleanup_sha256": "sha256:" + "b" * 64})
        with self.assertRaisesRegex(ValueError, "trusted teardown"):
            self.admit()
        old = "tenantcloud-report-governance-v2__old__env"
        fresh = "tenantcloud-report-governance-v2__fresh__env"
        fresh_project(fresh, [old])
        with self.assertRaisesRegex(ValueError, "new Harbor Compose project"):
            fresh_project(old, [old])
        compose = {"services": {"main": {}, "fixture": {"network_mode": "none"}}, "networks": {"ordinary": {"internal": True}},
                   "volumes": {"db-data": None, "storage": None}}
        check_project_owned(compose)
        external = deepcopy(compose)
        external["volumes"]["storage"] = {"external": True, "name": "other-project-storage"}
        with self.assertRaisesRegex(ValueError, "volumes and networks must be project-local"):
            check_project_owned(external)

    def test_live_volume_must_carry_new_project_labels(self):
        project = "tenantcloud-report-governance-v2__fresh__env"
        source = "tenantcloud-report-governance-v2__old__env"
        name = project + "_storage"
        mount = {"Destination": "/var/lib/storage", "Type": "volume", "Name": name, "RW": True}
        container = {"Config": {"Labels": {"com.docker.compose.project": project, "com.docker.compose.service": "storage"}},
                     "Mounts": [mount]}
        volume = {"Name": name, "Labels": {"com.docker.compose.project": project, "com.docker.compose.volume": "storage"}}
        with patch("run_replay.command", side_effect=[json.dumps([container]), json.dumps([volume])]):
            self.assertEqual(inspect_project_volume(project, "storage", "storage", "/var/lib/storage"), name)
        volume["Labels"]["com.docker.compose.project"] = source
        with patch("run_replay.command", side_effect=[json.dumps([container]), json.dumps([volume])]):
            with self.assertRaisesRegex(ValueError, "does not bind the fresh project"):
                inspect_project_volume(project, "storage", "storage", "/var/lib/storage")
