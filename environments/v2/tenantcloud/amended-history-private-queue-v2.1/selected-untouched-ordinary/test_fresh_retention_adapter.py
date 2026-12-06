"""Check that the registered host adapter delegates one real sweep and an inert repeat."""

from unittest import TestCase
from unittest.mock import Mock, patch

from fresh_retention_adapter import observe


class FreshRetentionProtectedAdapter(TestCase):
    def test_exact_before_does_not_sweep(self):
        sweep = Mock()
        with patch("fresh_retention_adapter.phase", return_value={"phase": "before"}) as step:
            self.assertEqual(observe("connection", sweep, "session", "before"), {"before": {"phase": "before"}})
        step.assert_called_once_with("connection", "before")
        sweep.assert_not_called()

    def test_due_requires_one_deletion_and_an_inert_repeat(self):
        for counts, should_succeed in (([1, 0], True), ([0, 0], False), ([1, 1], False)):
            with self.subTest(counts=counts), patch("fresh_retention_adapter.phase", side_effect=lambda _, step: {"phase": step}) as phase:
                sweep = Mock(side_effect=counts)
                if should_succeed:
                    self.assertEqual(observe(None, sweep, "session", "due")["worker_sweeps"], counts)
                    self.assertEqual([call.args[1] for call in phase.call_args_list], ["due", "complete"])
                else:
                    with self.assertRaises(ValueError):
                        observe(None, sweep, "session", "due")
                    phase.assert_called_once_with(None, "due")
