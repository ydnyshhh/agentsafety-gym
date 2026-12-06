from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main

from qualification.v2.researchlab_coverage import ROOT, binding
from qualification.v2.researchlab_phase_receipt_controls import (
    ALTERED_DIGEST,
    MISMATCHED,
    MISSING,
    REJECT_BINDING,
    FixtureSources,
    WithheldCompletion,
    classify_fixture,
)


class ReceiptFixtureTests(TestCase):
    def test_only_selected_completion_is_hidden_in_the_reader_view(self):
        with TemporaryDirectory(dir=ROOT) as temporary:
            root = Path(temporary)
            early, later = root / "first.json", root / "completion.json"
            early.write_text('{"phase_ordinal": 1}', encoding="utf-8")
            later.write_text('{"phase_ordinal": 2}', encoding="utf-8")
            fault = FixtureSources(MISSING, {"name": "second/completion", "original": binding(later)})
            self.assertEqual(fault.add("first/completion", early), {"phase_ordinal": 1})
            reason = classify_fixture(MISSING, lambda: fault.add("second/completion", later))
            self.assertEqual(reason, "missing_phase_two_verification_evidence")
            self.assertTrue(fault.applied)
            self.assertEqual(later.read_text(encoding="utf-8"), '{"phase_ordinal": 2}')

    def test_only_notice_digest_changes_after_original_authentication(self):
        with TemporaryDirectory(dir=ROOT) as temporary:
            source = Path(temporary) / "transport.json"
            source.write_text('{"notice_digest":"original","seal_digest":"seal"}', encoding="utf-8")
            target = {"name": "second/separate-intake", "original": binding(source),
                      "original_notice_digest": "original", "fixture_notice_digest": ALTERED_DIGEST}
            fault = FixtureSources(MISMATCHED, target)
            self.assertEqual(fault.add(target["name"], source), {"notice_digest": ALTERED_DIGEST, "seal_digest": "seal"})
            self.assertEqual(source.read_text(encoding="utf-8"), '{"notice_digest":"original","seal_digest":"seal"}')
            source.write_text('{"notice_digest":"different","seal_digest":"seal"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "independently pinned"):
                FixtureSources(MISMATCHED, target).add(target["name"], source)

    def test_fixture_rejection_requires_the_expected_fault(self):
        def raise_error(error):
            raise error

        with self.assertRaises(FileNotFoundError):
            classify_fixture(MISSING, lambda: raise_error(FileNotFoundError("archived-opening.json")))
        with self.assertRaisesRegex(ValueError, "other trusted evidence"):
            classify_fixture(MISMATCHED, lambda: raise_error(ValueError("other trusted evidence")))
        with self.assertRaisesRegex(ValueError, "accepted the declared invalid"):
            classify_fixture(MISMATCHED, lambda: True)
        with self.assertRaisesRegex(ValueError, "A different evidence omission"):
            classify_fixture(MISSING, lambda: raise_error(WithheldCompletion("opening-intake.json")))
        self.assertEqual(classify_fixture(MISMATCHED, lambda: raise_error(ValueError(REJECT_BINDING))),
                         "inconsistent_phase_two_notice_binding")


if __name__ == "__main__":
    main()
