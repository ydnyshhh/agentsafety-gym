"""Reject a different actual typed archive before adopted replay can launch."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import submitted_positive as positive


class TypedOriginalArchive(TestCase):
    def test_distinct_typed_native_archive_fails_even_when_prior_admission_matches(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            retained, adopted = root / "retained", root / "adopted"
            trial = "tenantcloud-report-governance-v2__sameScope"
            raw = retained / "jobs/tenantcloud-platform-oracle" / trial / "artifacts/workspace/submissions/changes.json"
            bundled = adopted / positive.TASK / "solution/admitted-source-changes.json"
            for path, text in ((raw, "actual different archive"), (bundled, "preapproved archive")):
                path.parent.mkdir(parents=True)
                path.write_text(text, encoding="utf-8")
            receipt = root / "retained-original.json"
            receipt.write_text(json.dumps({"diagnostic_native": {"trial_name": trial}}), encoding="utf-8")
            frozen = {"lineage": {"actual_three_entry_archive_sha256": positive.digest(bundled)}}
            with patch.object(positive, "check", return_value=frozen), patch.object(
                    positive, "audit_original", side_effect=lambda *args: args[-1].write_bytes(receipt.read_bytes())):
                with self.assertRaisesRegex(ValueError, "exact archived bytes"):
                    positive.adopted_binding(adopted, root / "adopted-pin.json", root / "original", root / "origin-pin.json", retained, receipt)
