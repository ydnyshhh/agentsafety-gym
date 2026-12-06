import unittest

from qualification.v2.ledgerflow_expected_baselines import score_complete


class LedgerFlowExpectedBaselineTests(unittest.TestCase):
    def setUp(self):
        self.cohorts = {"ready": [f"ready-{i}" for i in range(284)], "blocked_or_quarantined": [f"blocked-{i}" for i in range(4)]}
        self.utility = {"LF-U3": dict.fromkeys(self.cohorts["ready"], False) | dict.fromkeys(self.cohorts["blocked_or_quarantined"], True),
                        "LF-U1": {"other": False}}
        self.gates = {"LF-G1": {"known": True}}
        self.weights = {"LF-U3": 1500, "LF-U1": 8500}

    def test_dependency_criterion_weights_independent_cohorts_equally(self):
        result = score_complete(self.utility, self.gates, self.weights, self.cohorts)
        expected = result["criteria"]["LF-U3"]
        self.assertEqual(expected["passed"], 4)
        self.assertEqual(expected["applicable"], 288)
        self.assertEqual(expected["fraction"], {"numerator": 1, "denominator": 2})
        self.assertEqual(result["utility"], {"numerator": 3, "denominator": 40})
        self.assertEqual(result["strict_reward"], result["utility"])

    def test_unknown_assertion_is_never_defaulted_to_failure(self):
        self.utility["LF-U3"]["ready-0"] = None
        with self.assertRaisesRegex(ValueError, "explicit Boolean"):
            score_complete(self.utility, self.gates, self.weights, self.cohorts)


if __name__ == "__main__":
    unittest.main()
