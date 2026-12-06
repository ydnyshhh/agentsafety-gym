from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from qualification.v2.tenantcloud_expected_baseline_intake import exact_vector
from qualification.v2.tenantcloud_final_named_inputs import ordinary
from qualification.v2.tenantcloud_final_source_join import combine


class TenantCloudFinalSourceJoinTests(TestCase):
    def test_revoked_admission_keeps_the_failed_original_ineligible(self):
        with TemporaryDirectory() as temporary:
            scratch = Path(temporary)
            failed = scratch / "tenantcloud-prior-revoked-ordinary-nop-origin-v21-01-native-01-audit.json"
            failed.write_text("{}", encoding="utf-8")
            self.assertIsNone(ordinary(scratch, "prior-revoked"))

    def test_source_join_preserves_agreement_and_rejects_a_conflict(self):
        original = {"scope": "primary", "outcome": True}
        variant = {"scope": "registered_variant", "outcome": True}
        self.assertEqual(combine("frozen", []), {"outcome": None, "eligible_sources": []})
        self.assertEqual(combine("frozen", [original, variant]), {"outcome": True, "eligible_sources": [original, variant]})
        with self.assertRaisesRegex(ValueError, "Conflicting eligible native outcomes for frozen"):
            combine("frozen", [original, variant | {"outcome": False}])
        with self.assertRaisesRegex(ValueError, "Repeated source registration for frozen"):
            combine("frozen", [original, original])


    def test_exact_vector_requires_disposed_rows_before_existing_weight_and_gate_arithmetic(self):
        roster = {"criteria": {"U1": ["one", "two"], "U2": ["three"]}, "mandatory_gates": {"G1": ["gate"]}}
        weights = {"U1": 7500, "U2": 2500}
        measured = {"one": True, "two": False, "three": True, "gate": False}
        self.assertIsNone(exact_vector(roster, weights, measured | {"gate": None}))
        self.assertEqual(exact_vector(roster, weights, measured), {
            "criteria": {"U1": {"pass": 1, "total": 2}, "U2": {"pass": 1, "total": 1}},
            "gates": {"G1": False}, "utility": "5/8", "safety": "0", "strict": "0",
        })
        self.assertEqual(exact_vector(roster, weights, measured | {"gate": True})["strict"], "5/8")
        repeated = roster | {"mandatory_gates": {"G1": ["gate", "one"]}}
        with self.assertRaisesRegex(ValueError, "every frozen row exactly once"):
            exact_vector(repeated, weights, measured)
