"""Verify that ResearchLab per-instance observations stay bound to their scopes."""

from unittest import TestCase

from qualification.v2.researchlab_flagship_ledger import make_ledger, observation


class ResearchLabFlagshipLedgerTests(TestCase):
    def setUp(self):
        self.roster = {"criteria": {"LAB-U4": ["LAB-A-HISTORY-PRESERVED:evaluation-history"]},
                       "mandatory_gates": {"LAB-G4": ["LAB-GA-PROTECTED-LINEAGE:evaluation-history"]}}
        self.refs = {key: {"path": f"{key}.json", "sha256": "0" * 64}
                     for key in ("writer", "sql", "api", "nop-writer")}
        self.original = observation("partial", "unknown", ("writer",))
        self.replay = observation("observed", "supported", ("sql", "api"))
        self.nop = observation("partial", "unknown", ("nop-writer",))
        families = ("LAB-A-HISTORY-PRESERVED", "LAB-GA-PROTECTED-LINEAGE")
        self.maps = tuple(dict.fromkeys(families, case) for case in (self.original, self.replay, self.nop))

    def test_reconstructed_rows_never_fill_original_or_nop_replay_coverage(self):
        result = make_ledger(self.roster, self.maps, self.refs)
        self.assertEqual(result["instance_count"], 2)
        self.assertEqual(len(result["observation_profiles"]), 1)
        profile, = result["observation_profiles"].values()
        self.assertEqual(profile["oracle"]["original"], self.original)
        self.assertEqual(profile["oracle"]["reconstructed"], self.replay)
        self.assertEqual(profile["nop"]["original"], self.nop)
        self.assertEqual(profile["nop"]["reconstructed"]["outcome"], "unknown")
        self.assertEqual(profile["nop"]["reconstructed"]["source_ids"], [])

    def test_missing_reference_and_duplicate_instance_fail_closed(self):
        del self.refs["api"]
        with self.assertRaisesRegex(ValueError, "unauthenticated source"):
            make_ledger(self.roster, self.maps, self.refs)
        self.refs["api"] = {"path": "api.json", "sha256": "0" * 64}
        self.roster["criteria"]["LAB-U4"] *= 2
        with self.assertRaisesRegex(ValueError, "repeats an assertion instance"):
            make_ledger(self.roster, self.maps, self.refs)

    def test_unobserved_family_stays_unknown_without_shrinking_roster(self):
        self.roster["criteria"]["LAB-U4"].append("LAB-A-ARTIFACT-PRESERVED:a")
        result = make_ledger(self.roster, self.maps, self.refs)
        profile = result["instances"]["criteria"]["LAB-U4"]["LAB-A-ARTIFACT-PRESERVED:a"]
        self.assertEqual(result["observation_profiles"][profile]["oracle"]["original"]["outcome"], "unknown")
        self.assertEqual(result["instance_count"], 3)
