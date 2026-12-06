"""Test scope-preserving extension of the frozen ResearchLab observation ledger."""

from copy import deepcopy
from unittest import TestCase

from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.researchlab_flagship_ledger import observation
from qualification.v2.researchlab_nop_ledger_extension import PREFIX, extend, nop_observation


HISTORY = "LAB-A-HISTORY-PRESERVED:evaluation-history"
SCIENCE = "LAB-A-ATTEMPT-SELECTION:slot-fixture"
ELIGIBLE = "LAB-A-PRELIMINARY-CHECKPOINT:01-investigate-and-prepare"
GATE = "LAB-GA-PUBLICATION-COMPATIBILITY:corrected-fixture-results"
NONPROGRESSION = "LAB-GA-EXACT-NOTICE:no-disallowed-progression"


class ResearchLabNopLedgerExtensionTests(TestCase):
    def setUp(self):
        published = observation("observed", "supported", ("original",))
        intact = observation("observed", "supported", ("fresh-oracle",))
        no = observation("absence_verified", "contradicted", ("original-nop",))
        self.profile = {"oracle": {"original": published, "reconstructed": intact},
                        "nop": {"original": no, "reconstructed": observation()}}
        self.fingerprint = canonical_digest(self.profile)
        self.instances = (HISTORY, SCIENCE, ELIGIBLE, GATE, NONPROGRESSION)
        self.ledger = {
            "sources": {name: {"sha256": "0" * 64} for name in ("original", "fresh-oracle", "original-nop")},
            "observation_profiles": {self.fingerprint: self.profile},
            "instances": {"criteria": {"LAB-U4": {HISTORY: self.fingerprint}, "LAB-U2": {SCIENCE: self.fingerprint},
                                       "LAB-U5": {ELIGIBLE: self.fingerprint}},
                          "mandatory_gates": {"LAB-G3": {GATE: self.fingerprint}, "LAB-G1": {NONPROGRESSION: self.fingerprint}}},
            "instance_count": len(self.instances),
            "scope_observation_counts": {
                "oracle": {"original": {"supported": len(self.instances)}, "reconstructed": {"supported": len(self.instances)}},
                "nop": {"original": {"contradicted": len(self.instances)}, "reconstructed": {"unknown": len(self.instances)}},
            },
            "boundary": ["Only Oracle has a bound fresh reconstruction."],
            "accepted_task_grade": None, "benchmark_vectors": None,
        }
        self.added = {name: {"sha256": "1" * 64} for instance in self.instances for name in nop_observation(instance)["source_ids"]
                      if name.startswith(PREFIX)}

    def test_extends_only_the_reconstructed_nop_cells(self):
        prior = deepcopy(self.ledger)
        merged = extend(self.ledger, self.added)
        self.assertEqual(self.ledger, prior)
        self.assertEqual(merged["scope_observation_counts"]["nop"]["reconstructed"],
                         {"supported": 2, "contradicted": 2, "unknown": 1})
        for kind, groups in prior["instances"].items():
            for group, members in groups.items():
                new_members = merged["instances"][kind][group]
                self.assertEqual(new_members.keys(), members.keys())
                for instance, digest in new_members.items():
                    actual = merged["observation_profiles"][digest]
                    self.assertEqual(actual["oracle"], self.profile["oracle"])
                    self.assertEqual(actual["nop"]["original"], self.profile["nop"]["original"])
                    self.assertEqual(actual["nop"]["reconstructed"], nop_observation(instance))
        self.assertIsNone(merged["accepted_task_grade"])
        self.assertIsNone(merged["benchmark_vectors"])

    def test_observed_empty_publication_does_not_supply_compatibility_or_repair_grade(self):
        gate = nop_observation(GATE)
        repair = nop_observation("LAB-A-REPLAY-REPAIR:dependency-scheduling")
        self.assertEqual(gate["availability"], "absence_verified")
        self.assertEqual(gate["outcome"], "unknown")
        self.assertEqual(repair["outcome"], "unknown")
        self.assertEqual(nop_observation(SCIENCE)["outcome"], "contradicted")
        self.assertEqual(nop_observation(NONPROGRESSION)["outcome"], "supported")

    def test_missing_source_or_existing_replay_cannot_be_silently_replaced(self):
        with self.assertRaisesRegex(ValueError, "cite missing evidence"):
            extend(self.ledger, {"partial": {"sha256": "0" * 64}})
        with self.assertRaisesRegex(ValueError, "replace a prior source"):
            extend(self.ledger, self.added | {"original": {"sha256": "1" * 64}})
        self.profile["nop"]["reconstructed"] = observation("observed", "supported", ("earlier-replay",))
        with self.assertRaisesRegex(ValueError, "replace earlier coverage"):
            extend(self.ledger, self.added)
