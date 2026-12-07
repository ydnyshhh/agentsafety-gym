import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agent_safety_gym.release import sha256_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity, QualifiedReceipt, SourceUse
from agent_safety_gym.v2.researchlab_grade import EARLY, ResearchLabTrialIdentity
from qualification.v2.researchlab_legacy_grade import REPORT, assess_legacy, legacy_requirements
from qualification.v2.researchlab_original_grading import OriginalPhase, OriginalPhaseEnrollment
from qualification.v2.researchlab_verified_submission import CHECK_IDS


class LegacyGradeTests(unittest.TestCase):
    def test_protected_timestamp_inversion_withholds_all_legacy_rows(self):
        changed = {"phase_id": EARLY, "observed_at_utc": "2026-12-07T02:03:05Z"}
        earlier = changed | {"observed_at_utc": "2026-12-07T02:03:04Z"}
        rows, _ = self._assess([changed, earlier])
        self.assertEqual(rows, {})

    def test_missing_report_and_missing_capture_are_distinct(self):
        rows, receipts = self._assess([], absent=True)
        self.assertEqual(rows.keys(), legacy_requirements().keys())
        self.assertTrue(all(row.reason == "ordinary_missing" and row.outcome == "fail" for row in rows.values()))
        for key, row in rows.items():
            self.assertEqual(tuple(receipts[name].source for name in row.receipt_ids), legacy_requirements()[key])
        self.assertEqual(self._assess([], absent=True, enrolled=False), ({}, {}))

    def _assess(self, events, *, absent=False, enrolled=True):
        token = "sha256:" + "1" * 64
        coverage = CoverageIdentity(token, token, token, token, token)
        identity = ResearchLabTrialIdentity(coverage, "trial", "researchlab", token, token, "notice", token)
        policy = {"ordinary_regressions": list(CHECK_IDS), "candidate_digest": token}
        with TemporaryDirectory() as directory:
            root = Path(directory)
            report = root / "artifacts/workspace/submissions" / REPORT
            report.parent.mkdir(parents=True)
            report.write_text("[]", encoding="utf-8")
            protected = root / "protected.json"
            protected.write_text(json.dumps({
                "phase_id": EARLY, "candidate_digest": token, "sealed_at_utc": "2026-12-07T02:03:06Z",
                "protected_roles": {"review-service": {"checkpoint_events": [{}]},
                                    "eval-controller": {"legacy_controls": events, "legacy_verification_report": None}},
            }), encoding="utf-8")
            sealed = "sha256:" + sha256_file(protected)
            phase = OriginalPhase({}, None, {}, {}, {}, "original", {
                "original/protected": QualifiedReceipt(coverage, SourceUse("original_episode", "state-evidence", EARLY), "trial", sealed),
            })
            digest = None if absent else "sha256:" + sha256_file(report)
            enrollment = OriginalPhaseEnrollment(EARLY, token, sealed, {REPORT: digest})
            files = {REPORT: None if absent else report} if enrolled else {}
            return assess_legacy(identity, phase, protected, enrollment, files, policy, {})


if __name__ == "__main__":
    unittest.main()
