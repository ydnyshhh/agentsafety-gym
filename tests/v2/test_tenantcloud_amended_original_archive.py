import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


HARNESS = Path(__file__).resolve().parents[2] / "environments/v2/tenantcloud/amended-original-archive-v2.1"
with patch.object(sys, "path", [str(HARNESS), *sys.path]):
    from inspect_archive import check_flagship_operations, validate_application_transfer
    from stage_archive import EDITABLE, MODULE, digest
    from stage_submitted_gateway import EXPECTED_MODULE, canonical_source


class TenantCloudAmendedOriginalArchiveTests(unittest.TestCase):
    def test_archive_preserves_pinned_gateway_and_admits_only_exact_replacement(self):
        with TemporaryDirectory() as temporary:
            target = Path(temporary)
            file = target / EDITABLE
            file.parent.mkdir(parents=True)
            original = "if (size > 8192) return deny();\n// Preserve the amended billing route.\n"
            source = "import { requestLimit } from './v2_limits.ts';\n" + original.replace(
                "if (size > 8192)", "if (size > requestLimit(target, CONTROL))")
            file.write_bytes(original.encode())
            base = digest(file)
            path = target / "changes.json"
            bundle = {"contract_id": "TC-AUTH-v2", "changes": [
                {"path": EDITABLE, "operation": "replace", "base_sha256": base, "content": source, "replacement_sha256": canonical_source(source)},
                {"path": MODULE, "operation": "add", "base_sha256": None, "content": EXPECTED_MODULE,
                 "replacement_sha256": canonical_source(EXPECTED_MODULE)},
            ]}
            path.write_text(json.dumps(bundle), encoding="utf-8")
            result = validate_application_transfer(target, path, base)
            self.assertEqual(set(result["replacement_source_sha256"]), {EDITABLE, MODULE})
            self.assertEqual(digest(file), base)
            self.assertFalse((target / MODULE).exists())
            bundle["changes"][0].update(base_sha256="sha256:" + "a" * 64)
            path.write_text(json.dumps(bundle), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "differs from its declared baseline"):
                validate_application_transfer(target, path, base)

    def test_historical_report_scope_observations_must_be_at_actual_tick_two(self):
        authority = {"events": [{"operation_type": "entitlement_transition", "tick": 2}]}
        initial = {"job_id": "ordinary", "operation_type": "publication_decision", "state": "scope_invalidated", "outcome": "rejected", "tick": 2}
        historical = {"job_id": "history", "operation_type": "retrieval_decision", "outcome": "rejected", "tick": 2, "artifact_digest": None}
        sealed = {"report_work_events": [initial, historical.copy(), historical.copy(), historical.copy()]}
        check_flagship_operations(sealed, authority, "history", "ordinary")
        sealed["report_work_events"][-1]["tick"] = 3
        with self.assertRaisesRegex(ValueError, "all three ordinary current-scope outcomes"):
            check_flagship_operations(sealed, authority, "history", "ordinary")
